from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DeploymentRequest:
    deployment_type: str
    name: str
    image: str | None
    cpu: int | float
    memory: str | int
    disk: str
    ssh_port: int | None
    gpu: int = 0
    vm_user: str = "ubuntu"
    ssh_public_key: str | None = None
    ssh_public_key_path: str | None = None
    vm_image: str | None = None
    libvirt_network: str | None = None
    service_port: int | None = 22
    volume_mount_path: str = "/data"


@dataclass(frozen=True)
class DeploymentResult:
    deployment_type: str
    name: str
    image: str | None
    cpu: int | float
    memory: str | int
    disk: str
    ip_address: str
    ssh_command: str
    ssh_port: int | None = None
    service_port: int | None = None
    remote_host: str | None = None
    username: str | None = None


class Deployer(Protocol):
    def deploy(self, request: DeploymentRequest) -> DeploymentResult:
        ...
