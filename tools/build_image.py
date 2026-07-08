from pathlib import Path
import subprocess
import sys

from src.config import COMPUTE_NODE


IMAGES = {
    "ubuntu": {
        "tag": "cloudlab-ubuntu-ssh:24.04",
        "dockerfile": "ubuntu/Dockerfile",
    },
    "debian": {
        "tag": "cloudlab-debian-ssh:12",
        "dockerfile": "debian/Dockerfile",
    },
    "rocky": {
        "tag": "cloudlab-rocky-ssh:9",
        "dockerfile": "rocky/Dockerfile",
    },
    "alpine": {
        "tag": "cloudlab-alpine-ssh:3.20",
        "dockerfile": "alpine/Dockerfile",
    },
    "fedora": {
        "tag": "cloudlab-fedora-ssh:40",
        "dockerfile": "fedora/Dockerfile",
    },
}


def build(image: str):
    if image not in IMAGES:
        raise ValueError(f"Unknown image '{image}'")

    config = IMAGES[image]

    remote = f"{COMPUTE_NODE['user']}@{COMPUTE_NODE['host']}"
    remote_path = COMPUTE_NODE["remote_path"] + "/images"

    dockerfile = Path("images") / config["dockerfile"]

    subprocess.run(
        ["ssh", remote, f"mkdir -p {remote_path}/{image}"],
        check=True,
    )

    subprocess.run(
        [
            "scp",
            str(dockerfile),
            f"{remote}:{remote_path}/{image}/Dockerfile",
        ],
        check=True,
    )

    subprocess.run(
        [
            "ssh",
            remote,
            f"cd {remote_path}/{image} && "
            f"docker build -t {config['tag']} .",
        ],
        check=True,
    )

    print(f"Built {config['tag']}")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "ubuntu"
    build(target)
