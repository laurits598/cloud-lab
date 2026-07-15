from __future__ import annotations

from pathlib import Path
import re
import shlex
import time

from src.deployments.base import DeploymentRequest, DeploymentResult
from src.deployments.ssh import SSHSession


PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_DIR = PROJECT_ROOT / "compose"
CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,255}$")
SIZE_RE = re.compile(r"^[1-9][0-9]*([kmgt]i?b?)?$", re.IGNORECASE)
VOLUME_PATH_RE = re.compile(r"^/[A-Za-z0-9._/\-]+$")


class DockerDeployer:
    def __init__(self, compute_node: dict[str, str]):
        self.compute_node = compute_node

    def deploy(self, request: DeploymentRequest) -> DeploymentResult:
        self._validate_request(request)

        volume_name = f"{request.name}_disk0"
        compose_file = f"{request.name}.yaml"
        host_port = request.ssh_port
        service_port = request.service_port

        template = (COMPOSE_DIR / "template.yaml").read_text()

        compose = template.format(
            name=request.name,
            image=request.image,
            cpu=_format_cpu(request.cpu),
            memory=_format_size(request.memory, "memory"),
            disk=_format_size(request.disk, "disk"),
            host_port=host_port or "",
            service_port=service_port or "",
            ports_block=_ports_block(host_port, service_port),
            reservations_block=_gpu_reservations_block(request.gpu),
            volume_name=volume_name,
            volume_mount_path=request.volume_mount_path,
        )

        generated = COMPOSE_DIR / compose_file
        generated.write_text(compose)

        remote = f"{self.compute_node['user']}@{self.compute_node['host']}"
        remote_host = self.compute_node["host"]
        remote_path = self.compute_node["remote_path"]
        ssh = SSHSession(remote)

        result = ssh.run(f"mkdir -p {shlex.quote(remote_path)}", capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(_format_remote_error("create remote deployment directory", result))

        _check_host_port_available(ssh, remote_host, request.name, host_port)
        ssh.copy_to_remote([str(generated)], f"{remote_path}/{compose_file}")

        result = ssh.run(
            f"cd {shlex.quote(remote_path)} && "
            f"docker compose -f {shlex.quote(compose_file)} up -d",
            capture_output=True,
        )
        if result.returncode != 0:
            raise RuntimeError(_format_remote_error("start container with Docker Compose", result))

        internal_ip = _inspect_container_ip(ssh, request.name)
        access_command, username = _access_details(remote_host, request.name, host_port, service_port)

        return DeploymentResult(
            deployment_type="container",
            name=request.name,
            image=request.image,
            cpu=request.cpu,
            memory=request.memory,
            disk=request.disk,
            ip_address=internal_ip,
            ssh_command=access_command,
            ssh_port=host_port,
            service_port=service_port,
            remote_host=remote_host,
            username=username,
        )

    def _validate_request(self, request: DeploymentRequest) -> None:
        if not request.image:
            raise ValueError("Container deployments require an image")
        if not CONTAINER_NAME_RE.match(request.name):
            raise ValueError("Container names may contain only letters, numbers, dots, underscores, and hyphens")
        if not IMAGE_RE.match(request.image):
            raise ValueError("Container image contains unsupported characters")
        _format_cpu(request.cpu)
        _format_size(request.memory, "memory")
        _format_size(request.disk, "disk")
        _format_gpu(request.gpu)

        if request.service_port is not None:
            _format_port(request.service_port, "service port")
        if request.ssh_port is not None:
            _format_port(request.ssh_port, "host port")
        if (request.service_port is None) != (request.ssh_port is None):
            raise ValueError("Container deployments must provide both host port and service port, or neither")
        if not VOLUME_PATH_RE.match(request.volume_mount_path):
            raise ValueError("Container volume mount path must be an absolute Linux path")


def _format_cpu(cpu: int | float) -> str:
    value = float(cpu)
    if value <= 0:
        raise ValueError("Container CPU must be greater than zero")
    return str(int(value)) if value.is_integer() else str(value)


def _format_size(size: str | int, field_name: str) -> str:
    if isinstance(size, int):
        if size < 1:
            raise ValueError(f"Container {field_name} must be at least 1")
        return str(size)

    value = str(size).strip().lower()
    if not SIZE_RE.match(value):
        raise ValueError(f"Container {field_name} must be a size like '512m', '2g', or '20g'")
    return value


def _format_gpu(gpu: int) -> int:
    if isinstance(gpu, float) and not gpu.is_integer():
        raise ValueError("Container GPU count must be a whole number")
    count = int(gpu)
    if count < 0:
        raise ValueError("Container GPU count cannot be negative")
    return count


def _format_port(port: int, field_name: str) -> int:
    value = int(port)
    if value < 1 or value > 65535:
        raise ValueError(f"Container {field_name} must be between 1 and 65535")
    return value


def _ports_block(host_port: int | None, service_port: int | None) -> str:
    if host_port is None or service_port is None:
        return ""
    return f'\n    ports:\n      - "{host_port}:{service_port}"\n'


def _gpu_reservations_block(gpu: int) -> str:
    count = _format_gpu(gpu)
    if count == 0:
        return ""
    return (
        "\n        reservations:\n"
        "          devices:\n"
        "            - driver: nvidia\n"
        f"              count: {count}\n"
        "              capabilities: [gpu]"
    )


def _access_details(
    remote_host: str,
    name: str,
    host_port: int | None,
    service_port: int | None,
) -> tuple[str, str | None]:
    if host_port and service_port == 22:
        return f"ssh root@{remote_host} -p {host_port}", "root"
    if host_port and service_port:
        return f"{remote_host}:{host_port}", None
    return f"docker logs {name}", None


def _check_host_port_available(
    ssh: SSHSession,
    remote_host: str,
    name: str,
    host_port: int | None,
) -> None:
    if host_port is None:
        return

    result = ssh.run(
        "docker ps "
        f"--filter publish={shlex.quote(str(host_port))} "
        "--format '{{.Names}} {{.Ports}}'",
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(_format_remote_error("check host port availability", result))

    conflicts = [
        line
        for line in result.stdout.splitlines()
        if line.strip() and not line.startswith(f"{name} ")
    ]
    if conflicts:
        details = "\n".join(conflicts)
        raise RuntimeError(
            f"Host port {host_port} is already in use on {remote_host}:\n"
            f"{details}\n"
            "Choose another host port and deploy again."
        )


def _inspect_container_ip(ssh: SSHSession, name: str) -> str:
    command = (
        "docker inspect -f "
        "'{{range.NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "
        f"{shlex.quote(name)}"
    )
    result = None
    for _ in range(5):
        result = ssh.run(command, capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(_format_remote_error("inspect container IP", result))

        ip_address = result.stdout.strip()
        if ip_address:
            return ip_address
        time.sleep(1)

    return "unavailable"


def _format_remote_error(action: str, result) -> str:
    output = "\n".join(
        part.strip()
        for part in (result.stdout, result.stderr)
        if part and part.strip()
    )
    if not output:
        output = "<no remote output captured>"
    return f"Failed to {action} on compute node:\n{output}"
