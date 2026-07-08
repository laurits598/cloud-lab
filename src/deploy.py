from pathlib import Path
import subprocess

from src.config import COMPUTE_NODE


def deploy(
    name: str,
    image: str,
    cpu: int | float,
    memory: str,
    disk: str,
    ssh_port: int,
    gpu: int = 0,
):
    volume_name = f"{name}_disk0"
    compose_file = f"{name}.yaml"

    template = Path("compose/template.yaml").read_text()

    compose = template.format(
        name=name,
        image=image,
        cpu=cpu,
        memory=memory,
        disk=disk,
        ssh_port=ssh_port,
        volume_name=volume_name,
    )

    generated = Path("compose") / compose_file
    generated.write_text(compose)

    remote = f"{COMPUTE_NODE['user']}@{COMPUTE_NODE['host']}"
    remote_host = COMPUTE_NODE["host"]
    remote_path = COMPUTE_NODE["remote_path"]

    # Ensure deployment directory exists
    subprocess.run(
        ["ssh", remote, f"mkdir -p {remote_path}"],
        check=True,
    )

    # Copy generated compose file
    subprocess.run(
        [
            "scp",
            str(generated),
            f"{remote}:{remote_path}/{compose_file}",
        ],
        check=True,
    )

    # Deploy
    subprocess.run(
        [
            "ssh",
            remote,
            f"cd {remote_path} && docker compose -f {compose_file} up -d",
        ],
        check=True,
    )

    # Get container IP
    result = subprocess.run(
        [
            "ssh",
            remote,
            f"docker inspect -f '{{{{range.NetworkSettings.Networks}}}}{{{{.IPAddress}}}}{{{{end}}}}' {name}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    internal_ip = result.stdout.strip()

    print("\nDeployment complete")
    print(f"Name       : {name}")
    print(f"Image      : {image}")
    print(f"CPU        : {cpu}")
    print(f"RAM        : {memory}")
    print(f"Disk       : {disk}")
    print(f"Internal IP: {internal_ip}")
    print(f"SSH port   : {ssh_port}")

    print("\nSSH from laptop:")
    print(f"ssh root@{remote_host} -p {ssh_port}")
    print("Password: root")