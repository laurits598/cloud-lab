from src.deploy import deploy

#NAME = "ubuntu_gpu"
NAME = "ids_ports_canner"

#IMAGE = "cloudlab-ubuntu-ssh:24.04"
IMAGE = "mini-ids:latest"

CPU = 1
RAM = "512m"
DISK = "10g"
GPU = 0

SSH_PORT = 2201

# mini-ids


deploy(
    name=NAME,
    image=IMAGE,
    cpu=CPU,
    memory=RAM,
    disk=DISK,
    ssh_port=SSH_PORT,
    gpu=GPU,
)