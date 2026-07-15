from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import asdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import COMPUTE_NODE, VM_DEFAULTS  # noqa: E402
from src.deploy import deploy  # noqa: E402

try:
    from tools.build_image import IMAGES as BUILD_IMAGES, build as build_catalog_image  # noqa: E402
except Exception:
    BUILD_IMAGES: dict[str, dict[str, str]] = {}
    build_catalog_image: Callable[[str], None] | None = None


NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
LINUX_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]*[$]?$")
SIZE_RE = re.compile(r"^[1-9][0-9]*([kmgt]i?b?)?$", re.IGNORECASE)
FROM_RE = re.compile(r"^FROM\s+([^\s]+)", re.MULTILINE)
EXPOSE_RE = re.compile(r"^EXPOSE\s+([0-9]+)", re.MULTILINE)

CATEGORY_ORDER = {
    "Virtual Machines": 0,
    "Operating Systems": 1,
    "Databases": 2,
    "Security": 3,
}

PRODUCT_NAMES = {
    "alpine": "Alpine Linux",
    "debian": "Debian",
    "fedora": "Fedora",
    "mongodb": "MongoDB",
    "mysql": "MySQL",
    "postgres": "PostgreSQL",
    "rocky": "Rocky Linux",
    "ubuntu": "Ubuntu",
    "mini-ids": "Mini IDS",
}

SERVICE_PORTS = {
    "mongodb": 27017,
    "mysql": 3306,
    "postgres": 5432,
}

DEFAULT_HOST_PORTS = {
    "alpine": 2205,
    "debian": 2202,
    "fedora": 2206,
    "mini-ids": None,
    "mongodb": 27017,
    "mysql": 3306,
    "postgres": 5432,
    "rocky": 2204,
    "ubuntu": 2201,
}

VOLUME_MOUNTS = {
    "mongodb": "/data/db",
    "mysql": "/var/lib/mysql",
    "postgres": "/var/lib/postgresql/data",
}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class CloudLabServer(ThreadingHTTPServer):
    allow_reuse_address = True


class CloudLabHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/catalog":
            self._send_json(200, build_catalog())
            return
        if path.startswith("/api/"):
            self._send_json(404, {"error": "API route not found"})
            return
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._read_json_body()
            if path == "/api/generate":
                spec = build_deployment_spec(payload)
                self._send_json(200, plan_response(spec))
                return
            if path == "/api/deploy":
                spec = build_deployment_spec(payload)
                build_status = maybe_build_image(spec)
                result = deploy(**spec["deploy_kwargs"])
                body = plan_response(spec)
                body["build"] = build_status
                body["deployment"] = asdict(result)
                body["access"] = access_response(spec["product"], asdict(result))
                self._send_json(200, body)
                return
            self._send_json(404, {"error": "API route not found"})
        except ApiError as exc:
            self._send_json(exc.status, {"error": exc.message})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def _read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ApiError(400, "Invalid Content-Length header") from exc
        if length > 128 * 1024:
            raise ApiError(413, "Request body is too large")
        raw = self.rfile.read(length).decode("utf-8")
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ApiError(400, "Request body must be valid JSON") from exc
        if not isinstance(data, dict):
            raise ApiError(400, "Request body must be a JSON object")
        return data

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def build_catalog() -> dict[str, Any]:
    products = [vm_product()]
    images_root = PROJECT_ROOT / "images"

    if images_root.exists():
        for category_dir in sorted(path for path in images_root.iterdir() if path.is_dir()):
            if category_dir.name == "__pycache__":
                continue
            for product_dir in sorted(path for path in category_dir.iterdir() if path.is_dir()):
                dockerfile = product_dir / "Dockerfile"
                if dockerfile.exists():
                    products.append(container_product(category_dir.name, product_dir.name, dockerfile))

    products.sort(
        key=lambda product: (
            CATEGORY_ORDER.get(product["category"], 99),
            product["name"].lower(),
        )
    )
    categories = []
    for product in products:
        if product["category"] not in categories:
            categories.append(product["category"])

    return {
        "products": products,
        "categories": categories,
        "defaults": {
            "cpu": 1,
            "memory": "512m",
            "disk": "10g",
            "gpu": 0,
            "hostPort": 2201,
            "vmUser": str(VM_DEFAULTS.get("ssh_user", "ubuntu")),
            "sshPublicKeyPath": str(VM_DEFAULTS.get("ssh_public_key_path", "~/.ssh/id_ed25519.pub")),
            "libvirtNetwork": str(VM_DEFAULTS.get("network", "default")),
        },
        "computeNode": {
            "host": COMPUTE_NODE.get("host"),
            "user": COMPUTE_NODE.get("user"),
            "remotePath": COMPUTE_NODE.get("remote_path"),
        },
    }


def vm_product() -> dict[str, Any]:
    return {
        "id": "vm-ubuntu-2404",
        "slug": "ubuntu-vm",
        "name": "Ubuntu 24.04 VM",
        "category": "Virtual Machines",
        "deploymentType": "vm",
        "image": str(VM_DEFAULTS.get("base_image", "")),
        "sourceImage": str(VM_DEFAULTS.get("base_image_url", "")),
        "dockerfile": None,
        "description": "KVM/libvirt virtual machine provisioned with cloud-init and SSH jump access.",
        "accessType": "ssh-jump",
        "servicePort": None,
        "requiresHostPort": False,
        "defaultHostPort": None,
        "volumeMountPath": None,
        "gpuSupported": False,
        "requiresBuild": False,
        "buildable": False,
        "buildCommand": None,
        "accent": "amber",
    }


def container_product(category_name: str, slug: str, dockerfile: Path) -> dict[str, Any]:
    category = humanize_category(category_name)
    from_image, exposed_port = docker_metadata(dockerfile)
    service_port = SERVICE_PORTS.get(slug, exposed_port)
    image = image_tag(slug, from_image)
    access_type = access_type_for(category, service_port)
    buildable = slug in BUILD_IMAGES
    requires_build = buildable or image.startswith("cloudlab-") or image == "mini-ids:latest"

    return {
        "id": f"{slugify(category)}-{slugify(slug)}",
        "slug": slug,
        "name": PRODUCT_NAMES.get(slug, humanize_slug(slug)),
        "category": category,
        "deploymentType": "container",
        "image": image,
        "sourceImage": from_image,
        "dockerfile": str(dockerfile.relative_to(PROJECT_ROOT)),
        "description": description_for(category, slug, service_port),
        "accessType": access_type,
        "servicePort": service_port,
        "requiresHostPort": service_port is not None,
        "defaultHostPort": DEFAULT_HOST_PORTS.get(slug, service_port),
        "volumeMountPath": VOLUME_MOUNTS.get(slug, "/data"),
        "gpuSupported": category == "Operating Systems",
        "requiresBuild": requires_build,
        "buildable": buildable,
        "buildCommand": f"python3 -m tools.build_image {slug}" if buildable else None,
        "accent": accent_for(category),
    }


def docker_metadata(dockerfile: Path) -> tuple[str | None, int | None]:
    content = dockerfile.read_text()
    from_match = FROM_RE.search(content)
    expose_match = EXPOSE_RE.search(content)
    return (
        from_match.group(1) if from_match else None,
        int(expose_match.group(1)) if expose_match else None,
    )


def image_tag(slug: str, from_image: str | None) -> str:
    if slug in BUILD_IMAGES:
        return BUILD_IMAGES[slug]["tag"]
    if from_image and ":" in from_image:
        return f"cloudlab-{slug}:{from_image.rsplit(':', 1)[1]}"
    return f"cloudlab-{slug}:latest"


def access_type_for(category: str, service_port: int | None) -> str:
    if category == "Operating Systems" and service_port == 22:
        return "ssh"
    if service_port is not None:
        return "tcp"
    return "logs"


def description_for(category: str, slug: str, service_port: int | None) -> str:
    if category == "Operating Systems":
        return "SSH-ready Linux container with persistent /data storage."
    if category == "Databases":
        port = f" on port {service_port}" if service_port else ""
        return f"Preconfigured database container{port} with service data persisted."
    if slug == "mini-ids":
        return "Lightweight IDS workload for traffic analysis and alerting experiments."
    return "Container workload from the local images catalog."


def accent_for(category: str) -> str:
    return {
        "Operating Systems": "cyan",
        "Databases": "green",
        "Security": "red",
        "Virtual Machines": "amber",
    }.get(category, "slate")


def humanize_category(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", " ", name)


def humanize_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_]+", slug))


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def build_deployment_spec(payload: dict[str, Any]) -> dict[str, Any]:
    product_id = str(payload.get("productId", "")).strip()
    products = {product["id"]: product for product in build_catalog()["products"]}
    product = products.get(product_id)
    if not product:
        raise ApiError(400, "Select a valid product from the catalog")

    deployment_type = product["deploymentType"]
    name = parse_name(payload.get("name"))
    cpu = parse_cpu(payload.get("cpu", 1), vm=deployment_type == "vm")
    memory = parse_size(payload.get("memory", "512m"), "memory")
    disk = parse_size(payload.get("disk", "10g"), "disk")
    gpu = parse_gpu(payload.get("gpu", 0))
    build_image = parse_bool(
        payload.get("buildImage"),
        default=bool(product["requiresBuild"] and product["buildable"]),
    )

    if gpu and not product["gpuSupported"]:
        raise ApiError(400, f"{product['name']} does not support GPU allocation in CloudLab yet")

    host_port = None
    if product["requiresHostPort"]:
        host_port = parse_port(payload.get("hostPort", 2201), "host port")

    warnings = []
    if deployment_type == "container" and product["requiresBuild"] and build_image and product["buildable"]:
        warnings.append(f"Deploy will build {product['image']} before starting the container.")
    elif product["requiresBuild"]:
        warnings.append(
            f"Image {product['image']} must exist on the compute node. "
            f"Build it with: {product['buildCommand'] or 'a Docker build on the compute node'}"
        )
    if product["accessType"] == "logs":
        warnings.append("This product does not expose a network port; use container logs for inspection.")
    if deployment_type == "vm":
        warnings.append("VM GPU passthrough is not implemented; GPU is forced to 0 for VM deployments.")

    if deployment_type == "vm":
        vm_user = parse_vm_user(payload.get("vmUser") or VM_DEFAULTS.get("ssh_user", "ubuntu"))
        deploy_kwargs = {
            "deployment_type": "vm",
            "name": name,
            "image": None,
            "cpu": cpu,
            "memory": memory,
            "disk": disk,
            "ssh_port": None,
            "gpu": 0,
            "vm_user": vm_user,
            "ssh_public_key": optional_string(payload.get("sshPublicKey")),
            "ssh_public_key_path": optional_string(payload.get("sshPublicKeyPath")),
            "libvirt_network": optional_string(payload.get("libvirtNetwork")),
        }
    else:
        deploy_kwargs = {
            "deployment_type": "container",
            "name": name,
            "image": product["image"],
            "cpu": cpu,
            "memory": memory,
            "disk": disk,
            "ssh_port": host_port,
            "gpu": gpu,
            "service_port": product["servicePort"],
            "volume_mount_path": product["volumeMountPath"],
        }

    public_request = {
        "productId": product["id"],
        "name": name,
        "deploymentType": deployment_type,
        "cpu": cpu,
        "memory": memory,
        "disk": disk,
        "gpu": deploy_kwargs["gpu"],
        "hostPort": host_port,
        "buildImage": build_image if deployment_type == "container" else False,
    }

    return {
        "product": product,
        "request": public_request,
        "deploy_kwargs": deploy_kwargs,
        "build_image": build_image if deployment_type == "container" else False,
        "warnings": warnings,
    }


def parse_name(value: Any) -> str:
    name = str(value or "").strip()
    if not NAME_RE.match(name):
        raise ApiError(400, "Name must be 1-63 chars and use only letters, numbers, dots, underscores, or hyphens")
    return name


def parse_cpu(value: Any, *, vm: bool) -> int | float:
    try:
        cpu = float(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "CPU must be a number") from exc
    if cpu < 0.1 or cpu > 128:
        raise ApiError(400, "CPU must be between 0.1 and 128")
    if vm and not cpu.is_integer():
        raise ApiError(400, "VM CPU must be a whole number of cores")
    return int(cpu) if cpu.is_integer() else cpu


def parse_size(value: Any, field_name: str) -> str:
    size = str(value or "").strip().lower()
    if not SIZE_RE.match(size):
        raise ApiError(400, f"{field_name.capitalize()} must be a size like 512m, 2g, or 20g")
    return size


def parse_gpu(value: Any) -> int:
    try:
        gpu = int(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "GPU must be a whole number") from exc
    if gpu < 0 or gpu > 16:
        raise ApiError(400, "GPU must be between 0 and 16")
    return gpu


def parse_port(value: Any, field_name: str) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, f"{field_name.capitalize()} must be a number") from exc
    if port < 1 or port > 65535:
        raise ApiError(400, f"{field_name.capitalize()} must be between 1 and 65535")
    return port


def parse_bool(value: Any, *, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value

    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise ApiError(400, "buildImage must be true or false")


def parse_vm_user(value: Any) -> str:
    user = str(value or "").strip()
    if not LINUX_USER_RE.match(user):
        raise ApiError(400, "VM user must be a valid Linux username")
    return user


def optional_string(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def plan_response(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "product": spec["product"],
        "request": spec["request"],
        "deployKwargs": spec["deploy_kwargs"],
        "python": python_snippet(spec["deploy_kwargs"]),
        "buildCommand": spec["product"].get("buildCommand") if spec["build_image"] else None,
        "warnings": spec["warnings"],
    }


def maybe_build_image(spec: dict[str, Any]) -> dict[str, Any]:
    if not spec["build_image"]:
        return {"status": "skipped"}

    product = spec["product"]
    if not product["buildable"] or build_catalog_image is None:
        raise ApiError(400, f"{product['name']} cannot be built through the web console")

    build_catalog_image(product["slug"])
    return {
        "status": "built",
        "image": product["image"],
        "command": product["buildCommand"],
    }


def python_snippet(kwargs: dict[str, Any]) -> str:
    ordered_keys = [
        "deployment_type",
        "name",
        "image",
        "cpu",
        "memory",
        "disk",
        "ssh_port",
        "gpu",
        "service_port",
        "volume_mount_path",
        "vm_user",
        "ssh_public_key_path",
        "libvirt_network",
    ]
    lines = ["from src.deploy import deploy", "", "result = deploy("]
    for key in ordered_keys:
        if key in kwargs and kwargs[key] is not None:
            lines.append(f"    {key}={kwargs[key]!r},")
    lines.append(")")
    return "\n".join(lines)


def access_response(product: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    if product["deploymentType"] == "vm":
        return {
            "kind": "ssh",
            "label": "SSH via compute node",
            "command": result["ssh_command"],
        }
    if result.get("service_port") == 22 and result.get("ssh_port"):
        return {
            "kind": "ssh",
            "label": "SSH",
            "command": result["ssh_command"],
        }
    if result.get("service_port") and result.get("ssh_port"):
        return {
            "kind": "tcp",
            "label": f"TCP service on port {result['service_port']}",
            "command": result["ssh_command"],
        }
    return {
        "kind": "logs",
        "label": "Container logs",
        "command": result["ssh_command"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the CloudLab web console")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    server = CloudLabServer((args.host, args.port), CloudLabHandler)
    print(f"CloudLab web console listening on http://{args.host}:{args.port}")
    print("Deploy actions run against the compute node configured in src/config.py.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping CloudLab web console")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
