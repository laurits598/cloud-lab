from src.config import COMPUTE_NODE, VM_DEFAULTS
from src.deployments import DeploymentRequest, DeploymentResult, DockerDeployer, LibvirtVMDeployer


def deploy(
    name: str,
    image: str | None,
    cpu: int | float,
    memory: str | int,
    disk: str,
    ssh_port: int | None,
    gpu: int = 0,
    deployment_type: str = "container",
    vm_user: str = "ubuntu",
    ssh_public_key: str | None = None,
    ssh_public_key_path: str | None = None,
    vm_image: str | None = None,
    libvirt_network: str | None = None,
    service_port: int | None = 22,
    volume_mount_path: str = "/data",
) -> DeploymentResult:
    request = DeploymentRequest(
        deployment_type=deployment_type,
        name=name,
        image=image,
        cpu=cpu,
        memory=memory,
        disk=disk,
        ssh_port=ssh_port,
        gpu=gpu,
        vm_user=vm_user,
        ssh_public_key=ssh_public_key,
        ssh_public_key_path=ssh_public_key_path,
        vm_image=vm_image,
        libvirt_network=libvirt_network,
        service_port=service_port,
        volume_mount_path=volume_mount_path,
    )

    normalized_type = deployment_type.lower()
    if normalized_type in ("container", "docker"):
        result = DockerDeployer(COMPUTE_NODE).deploy(request)
    elif normalized_type == "vm":
        result = LibvirtVMDeployer(COMPUTE_NODE, VM_DEFAULTS).deploy(request)
    else:
        raise ValueError("deployment_type must be 'container' or 'vm'")

    _print_result(result)
    return result


def _print_result(result: DeploymentResult) -> None:
    print("\nDeployment complete")
    print(f"Name       : {result.name}")
    print(f"Image      : {result.image}")
    print(f"CPU        : {result.cpu}")
    print(f"RAM        : {result.memory}")
    print(f"Disk       : {result.disk}")

    if result.deployment_type == "container":
        print(f"Internal IP: {result.ip_address}")
        if result.service_port == 22 and result.ssh_port:
            print(f"SSH port   : {result.ssh_port}")
            print("\nSSH from laptop:")
            print(result.ssh_command)
            print("Password: root")
        elif result.service_port and result.ssh_port:
            print(f"Host port  : {result.ssh_port}")
            print(f"Service port: {result.service_port}")
            print("\nService endpoint:")
            print(result.ssh_command)
        else:
            print("\nNo host port exposed.")
            print(f"Inspect logs with: {result.ssh_command}")
        return

    print(f"Type       : {result.deployment_type}")
    print(f"IP address : {result.ip_address}")
    print(f"SSH user   : {result.username}")
    print("\nSSH from laptop:")
    print(result.ssh_command)
