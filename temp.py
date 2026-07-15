from src.deploy import deploy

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

print(result.ip_address)
print(result.ssh_command)
