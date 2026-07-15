from src.deploy import deploy

NAME = "ubuntu_gpu"
#NAME = "ids_ports_canner"

IMAGE = "cloudlab-ubuntu-ssh:24.04"
#IMAGE = "mini-ids:latest"

CPU = 1
RAM = "512m"
DISK = "10g"
GPU = 1
SSH_PORT = 2202

# mini-ids

# Container
def deploy_con():
    deploy(
        name=NAME,
        image=IMAGE,
        cpu=CPU,
        memory=RAM,
        disk=DISK,
        ssh_port=SSH_PORT,
        gpu=GPU,
    )


# VM
def deploy_vm():
    result = deploy(
        deployment_type="vm",
        name="ubuntu-lab-01",
        image=None,
        cpu=2,
        memory="2g",
        disk="20g",
        ssh_port=None,
        vm_user="ubuntu",
        ssh_public_key_path="~/.ssh/id_ed25519.pub",
)