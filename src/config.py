COMPUTE_NODE = {
    "host": "192.168.0.64",
    "user": "lau",
    "remote_path": "/home/lau/Docker/Deployments"
}


VM_DEFAULTS = {
    "libvirt_uri": "qemu:///system",
    "network": "default",
    "image_dir": f"{COMPUTE_NODE['remote_path']}/vm-images",
    "base_image": f"{COMPUTE_NODE['remote_path']}/vm-images/base/ubuntu-24.04-server-cloudimg-amd64.img",
    "base_image_url": "https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img",
    "ssh_user": "ubuntu",
    "ssh_public_key_path": "~/.ssh/id_ed25519.pub",
    "use_sudo": False,
}
