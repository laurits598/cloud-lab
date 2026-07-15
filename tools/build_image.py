from pathlib import Path
import subprocess
import sys

from src.config import COMPUTE_NODE


PROJECT_ROOT = Path(__file__).resolve().parents[1]

IMAGES = {
    "ubuntu": {
        "tag": "cloudlab-ubuntu-ssh:24.04",
        "context": "OperatingSystems/ubuntu",
    },
    "debian": {
        "tag": "cloudlab-debian-ssh:12",
        "context": "OperatingSystems/debian",
    },
    "rocky": {
        "tag": "cloudlab-rocky-ssh:9",
        "context": "OperatingSystems/rocky",
    },
    "alpine": {
        "tag": "cloudlab-alpine-ssh:3.20",
        "context": "OperatingSystems/alpine",
    },
    "fedora": {
        "tag": "cloudlab-fedora-ssh:40",
        "context": "OperatingSystems/fedora",
    },
    "postgres": {
        "tag": "cloudlab-postgres:16",
        "context": "Databases/postgres",
    },
    "mysql": {
        "tag": "cloudlab-mysql:8.4",
        "context": "Databases/mysql",
    },
    "mongodb": {
        "tag": "cloudlab-mongodb:8.0",
        "context": "Databases/mongodb",
    },
    "mini-ids": {
        "tag": "mini-ids:latest",
        "context": "Security/mini-ids",
    },
}


def build(image: str):
    if image not in IMAGES:
        raise ValueError(f"Unknown image '{image}'")

    config = IMAGES[image]

    remote = f"{COMPUTE_NODE['user']}@{COMPUTE_NODE['host']}"
    remote_path = COMPUTE_NODE["remote_path"] + "/images"
    local_context = PROJECT_ROOT / "images" / config["context"]
    remote_context = f"{remote_path}/{image}"

    subprocess.run(
        ["ssh", remote, f"mkdir -p {remote_context}"],
        check=True,
    )

    subprocess.run(
        [
            "scp",
            "-r",
            f"{local_context}/.",
            f"{remote}:{remote_context}/",
        ],
        check=True,
    )

    subprocess.run(
        [
            "ssh",
            remote,
            f"cd {remote_context} && "
            f"docker build -t {config['tag']} .",
        ],
        check=True,
    )

    print(f"Built {config['tag']}")


def build_all() -> None:
    for image in IMAGES:
        build(image)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "ubuntu"
    if target == "all":
        build_all()
    else:
        build(target)
