# CloudLab


## File Tree
---
```
CloudLab/
├── README.md
│
├── compose/
│   └── template.yaml
│
├── images/
│   ├── ubuntu/
│   │   └── Dockerfile
│   ├── debian/
│   │   └── Dockerfile
│   ├── rocky/
│   │   └── Dockerfile
│   ├── alpine/
│   │   └── Dockerfile
│   └── fedora/
│       └── Dockerfile
│
├── tools/
│   ├── __init__.py
│   └── build_image.py
│
├── src/
│   ├── config.py
│   ├── deploy.py
│   └── deployments/
│       ├── base.py
│       ├── docker.py
│       └── vm.py
│
└── main.py
```
---

## Deploy Workloads

CloudLab supports two deployment types behind `src.deploy.deploy`:

- `container` uses the existing Docker Compose workflow.
- `vm` uses KVM/libvirt on the compute node and provisions an Ubuntu cloud image with cloud-init.

### Docker containers

The default deployment type is still `container`, so existing calls continue to work:

```python
from src.deploy import deploy

deploy(
    name="ids_ports_canner",
    image="mini-ids:latest",
    cpu=1,
    memory="512m",
    disk="10g",
    ssh_port=2201,
    gpu=0,
)
```

### KVM/libvirt virtual machines

VM deployments expect the compute node to have KVM/libvirt, `virsh`, `qemu-img`, `cloud-localds`, and access to `qemu:///session`. On Ubuntu/Debian, `cloud-localds` is provided by `cloud-image-utils`. By default CloudLab stores VM disks under `/home/lau/Docker/Deployments/vm-images`, uses the libvirt `default` network, and does not require remote sudo.
The network is set in `src/config.py` as `VM_DEFAULTS["network"]`, and you can override it per deployment with the `libvirt_network` argument.

```python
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
```

The VM path generates cloud-init `user-data` and `meta-data`, copies them to the compute node over SSH, creates a qcow2 overlay from the reusable Ubuntu cloud image, defines the VM with `virsh`, starts it, waits for an IP address, and returns an SSH command that jumps through the compute node.

VM defaults are configured in `src/config.py`:

```python
VM_DEFAULTS = {
    "libvirt_uri": "qemu:///session",
    "network": "default",
    "image_dir": "/home/lau/Docker/Deployments/vm-images",
    "base_image": "/home/lau/Docker/Deployments/vm-images/base/ubuntu-24.04-server-cloudimg-amd64.img",
    "base_image_url": "https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img",
    "ssh_user": "ubuntu",
    "ssh_public_key_path": "~/.ssh/id_ed25519.pub",
    "use_sudo": False,
}
```

## Web Console

Run the local CloudLab web application from the repository root:

```bash
python3 src/frontend/server.py --host 127.0.0.1 --port 8080
```

Then open `http://127.0.0.1:8080`.

The console scans `images/` for Dockerfile-backed container products and adds
the VM profile from `src/config.py`. `Generate Plan` returns the Python deploy
call without creating anything. `Deploy` calls `src.deploy.deploy(...)` and uses
the compute node configured in `src/config.py`. For registered local image
products, leave `Build image before deploy` checked to run the matching
`tools.build_image` build before the container is started.

Container products expect their image tag to exist on the compute node. Build a
single catalog image with:

```bash
python3 -m tools.build_image ubuntu
python3 -m tools.build_image mini-ids
```

Or build every registered image:

```bash
python3 -m tools.build_image all
```

## Build Images

To build a specific registered image on the compute node, run:

```bash
python3 -m tools.build_image ubuntu
python3 -m tools.build_image debian
python3 -m tools.build_image rocky
python3 -m tools.build_image alpine
python3 -m tools.build_image fedora
python3 -m tools.build_image postgres
python3 -m tools.build_image mysql
python3 -m tools.build_image mongodb
python3 -m tools.build_image mini-ids
```

To build every registered image, run:

```bash
python3 -m tools.build_image all
```
