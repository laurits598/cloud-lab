from __future__ import annotations

import json
import os
import posixpath
import re
import shlex
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from src.config import VM_DEFAULTS
from src.deployments.base import DeploymentRequest, DeploymentResult
from src.deployments.ssh import SSHSession


DOMAIN_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
LINUX_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]*[$]?$")


class LibvirtVMDeployer:
    def __init__(self, compute_node: dict[str, str], vm_defaults: dict[str, object] | None = None):
        self.compute_node = compute_node
        self.vm_defaults = vm_defaults or VM_DEFAULTS

    def deploy(self, request: DeploymentRequest) -> DeploymentResult:
        self._validate_request(request)

        remote = f"{self.compute_node['user']}@{self.compute_node['host']}"
        remote_host = self.compute_node["host"]
        remote_path = self.compute_node["remote_path"]
        ssh = SSHSession(remote)
        ssh_user = request.vm_user or str(self.vm_defaults["ssh_user"])
        public_key = self._resolve_public_key(request)
        memory_mib = _memory_to_mib(request.memory)
        vcpus = _cpu_to_cores(request.cpu)
        network = request.libvirt_network or str(self.vm_defaults["network"])
        libvirt_uri = str(self.vm_defaults["libvirt_uri"])
        use_sudo = bool(self.vm_defaults.get("use_sudo", True))

        image_dir = str(self.vm_defaults["image_dir"]).rstrip("/")
        base_image = request.vm_image or str(self.vm_defaults["base_image"])
        base_image_url = str(self.vm_defaults.get("base_image_url", ""))
        staging_dir = posixpath.join(remote_path, "vms", request.name)
        disk_path = posixpath.join(image_dir, f"{request.name}.qcow2")
        seed_path = posixpath.join(image_dir, f"{request.name}-seed.iso")
        domain_xml_path = posixpath.join(image_dir, f"{request.name}.xml")

        with tempfile.TemporaryDirectory(prefix="cloudlab-vm-") as tmp:
            tmp_path = Path(tmp)
            user_data = tmp_path / "user-data"
            meta_data = tmp_path / "meta-data"
            domain_xml = tmp_path / f"{request.name}.xml"

            user_data.write_text(_cloud_init_user_data(request.name, ssh_user, public_key))
            meta_data.write_text(_cloud_init_meta_data(request.name))
            _write_domain_xml(
                domain_xml,
                name=request.name,
                memory_mib=memory_mib,
                vcpus=vcpus,
                disk_path=disk_path,
                seed_path=seed_path,
                network=network,
            )

            ssh.run(f"mkdir -p {shlex.quote(staging_dir)}")
            ssh.copy_to_remote(
                [str(user_data), str(meta_data), str(domain_xml)],
                f"{staging_dir}/",
            )

        self._prepare_and_start_vm(
            remote=remote,
            request=request,
            staging_dir=staging_dir,
            image_dir=image_dir,
            base_image=base_image,
            base_image_url=base_image_url,
            disk_path=disk_path,
            seed_path=seed_path,
            domain_xml_path=domain_xml_path,
            libvirt_uri=libvirt_uri,
            use_sudo=use_sudo,
            ssh=ssh,
        )

        ip_address = self._wait_for_ip(
            ssh=ssh,
            name=request.name,
            libvirt_uri=libvirt_uri,
            use_sudo=use_sudo,
        )

        ssh_command = f"ssh -J {remote} {ssh_user}@{ip_address}"

        return DeploymentResult(
            deployment_type="vm",
            name=request.name,
            image=base_image,
            cpu=vcpus,
            memory=request.memory,
            disk=request.disk,
            ip_address=ip_address,
            ssh_command=ssh_command,
            remote_host=remote_host,
            username=ssh_user,
        )

    def _validate_request(self, request: DeploymentRequest) -> None:
        if not DOMAIN_NAME_RE.match(request.name):
            raise ValueError("VM names may contain only letters, numbers, dots, underscores, and hyphens")
        _cpu_to_cores(request.cpu)
        _memory_to_mib(request.memory)
        if not str(request.disk).strip():
            raise ValueError("VM deployments require a disk size, for example '20g'")
        vm_user = request.vm_user or str(self.vm_defaults["ssh_user"])
        if not LINUX_USER_RE.match(vm_user):
            raise ValueError("VM user must be a valid Linux username")

    def _resolve_public_key(self, request: DeploymentRequest) -> str:
        if request.ssh_public_key:
            return request.ssh_public_key.strip()

        candidate_paths: list[Path] = []
        if request.ssh_public_key_path:
            candidate_paths.append(_expand_local_user_path(request.ssh_public_key_path))
        else:
            configured_path = self.vm_defaults.get("ssh_public_key_path")
            if configured_path:
                candidate_paths.append(_expand_local_user_path(str(configured_path)))
            candidate_paths.extend(
                [
                    _expand_local_user_path("~/.ssh/id_ed25519.pub"),
                    _expand_local_user_path("~/.ssh/id_rsa.pub"),
                ]
            )

        for path in candidate_paths:
            if path.exists():
                key = path.read_text().strip()
                if key:
                    return key

        searched = ", ".join(str(path) for path in candidate_paths)
        raise ValueError(
            "VM deployments require an SSH public key. "
            "Pass ssh_public_key, pass ssh_public_key_path, or create one of: "
            f"{searched}"
        )

    def _prepare_and_start_vm(
        self,
        *,
        remote: str,
        request: DeploymentRequest,
        staging_dir: str,
        image_dir: str,
        base_image: str,
        base_image_url: str,
        disk_path: str,
        seed_path: str,
        domain_xml_path: str,
        libvirt_uri: str,
        use_sudo: bool,
        ssh: SSHSession,
    ) -> None:
        sudo = "sudo -n " if use_sudo else ""
        virsh = f"{sudo}virsh --connect {shlex.quote(libvirt_uri)}"
        base_dir = posixpath.dirname(base_image)
        staging_xml = posixpath.join(staging_dir, f"{request.name}.xml")

        script = f"""
set -eu
for command in qemu-img cloud-localds virsh; do
  if ! command -v "$command" >/dev/null; then
    echo "Missing required command on compute node: $command" >&2
    if [ "$command" = "cloud-localds" ]; then
      echo "Install it with: sudo apt install cloud-image-utils" >&2
    fi
    exit 1
  fi
done
if [ {str(use_sudo).lower()} = true ] && ! sudo -n true >/dev/null 2>&1; then
  echo "Passwordless sudo is required on the compute node for VM deployment." >&2
  echo "Either allow NOPASSWD sudo for the compute user or set VM_DEFAULTS['use_sudo'] = False after granting direct libvirt/image-dir access." >&2
  exit 1
fi
{sudo}mkdir -p {shlex.quote(image_dir)} {shlex.quote(base_dir)}

make_path_traversable() {{
  path=$1
  case "$path" in
    /*)
      current=/
      remaining=${{path#/}}
      ;;
    *)
      current=.
      remaining=$path
      ;;
  esac

  while [ -n "$remaining" ]; do
    part=${{remaining%%/*}}
    if [ "$remaining" = "$part" ]; then
      remaining=
    else
      remaining=${{remaining#*/}}
    fi
    [ -n "$part" ] || continue

    if [ "$current" = "/" ]; then
      current="/$part"
    else
      current="$current/$part"
    fi

    if [ -d "$current" ]; then
      {sudo}chmod o+x "$current" 2>/dev/null || true
    fi
  done
}}

make_path_traversable {shlex.quote(image_dir)}
make_path_traversable {shlex.quote(base_dir)}
if [ ! -f {shlex.quote(base_image)} ]; then
  if [ -n {shlex.quote(base_image_url)} ]; then
    tmp={shlex.quote(base_image)}.tmp
    {sudo}curl -L -o "$tmp" {shlex.quote(base_image_url)}
    {sudo}mv "$tmp" {shlex.quote(base_image)}
  else
    echo "Missing Ubuntu cloud image: {base_image}" >&2
    exit 1
  fi
fi
{sudo}chmod a+r {shlex.quote(base_image)}
if [ ! -e {shlex.quote(disk_path)} ]; then
  {sudo}qemu-img create -f qcow2 -F qcow2 -b {shlex.quote(base_image)} {shlex.quote(disk_path)} {shlex.quote(str(request.disk))}
fi
{sudo}chmod a+rw {shlex.quote(disk_path)}
{sudo}rm -f {shlex.quote(seed_path)}
{sudo}rm -f {shlex.quote(domain_xml_path)}
{sudo}cloud-localds {shlex.quote(seed_path)} {shlex.quote(posixpath.join(staging_dir, "user-data"))} {shlex.quote(posixpath.join(staging_dir, "meta-data"))}
{sudo}cp {shlex.quote(staging_xml)} {shlex.quote(domain_xml_path)}
{sudo}chmod a+r {shlex.quote(seed_path)} {shlex.quote(domain_xml_path)}
if {virsh} dominfo {shlex.quote(request.name)} >/dev/null 2>&1; then
  state=$({virsh} domstate {shlex.quote(request.name)} 2>/dev/null || true)
  case "$state" in
    running|idle|paused)
      :
      ;;
    *)
      {virsh} start {shlex.quote(request.name)}
      ;;
  esac
else
  {virsh} define {shlex.quote(domain_xml_path)}
  {virsh} start {shlex.quote(request.name)}
fi
"""
        _run_remote_script(ssh, script, "prepare and start VM")

    def _wait_for_ip(self, *, ssh: SSHSession, name: str, libvirt_uri: str, use_sudo: bool) -> str:
        sudo = "sudo -n " if use_sudo else ""
        virsh = f"{sudo}virsh --connect {shlex.quote(libvirt_uri)}"
        quoted_name = shlex.quote(name)
        awk = r"""awk '/ipv4/ { split($4,a,"/"); if (a[1] != "127.0.0.1") { print a[1]; exit } }'"""
        script = f"""
set -eu
for _ in $(seq 1 60); do
  ip=$({virsh} domifaddr {quoted_name} --source lease 2>/dev/null | {awk} || true)
  if [ -z "$ip" ]; then
    ip=$({virsh} domifaddr {quoted_name} --source agent 2>/dev/null | {awk} || true)
  fi
  if [ -n "$ip" ]; then
    echo "$ip"
    exit 0
  fi
  sleep 2
done
echo "Timed out waiting for VM IP address from libvirt" >&2
exit 1
"""
        result = ssh.run(script, capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(_format_remote_error("wait for VM IP address", result))
        return result.stdout.strip().splitlines()[-1]


def _memory_to_mib(memory: str | int) -> int:
    if isinstance(memory, int):
        if memory < 1:
            raise ValueError("VM memory must be at least 1 MiB")
        return memory

    value = memory.strip().lower()
    match = re.fullmatch(r"(\d+)([kmgt]?)i?b?", value)
    if not match:
        raise ValueError("VM memory must be an integer MiB value or a size like '512m' or '2g'")

    amount = int(match.group(1))
    unit = match.group(2)
    if amount < 1:
        raise ValueError("VM memory must be at least 1 MiB")

    if unit in ("", "m"):
        return amount
    if unit == "k":
        return max(1, amount // 1024)
    if unit == "g":
        return amount * 1024
    if unit == "t":
        return amount * 1024 * 1024
    raise ValueError(f"Unsupported VM memory unit: {unit}")


def _cpu_to_cores(cpu: int | float) -> int:
    if isinstance(cpu, float) and not cpu.is_integer():
        raise ValueError("VM CPU must be a whole number of cores")

    cores = int(cpu)
    if cores < 1:
        raise ValueError("VM deployments require at least one CPU core")
    return cores


def _expand_local_user_path(path: str) -> Path:
    if not path.startswith("~/"):
        return Path(path).expanduser()

    sudo_user = os.environ.get("SUDO_USER")
    if sudo_user and sudo_user != "root":
        sudo_home = Path("/home") / sudo_user
        if sudo_home.exists():
            return sudo_home / path[2:]

    return Path(path).expanduser()


def _run_remote_script(ssh: SSHSession, script: str, action: str) -> None:
    result = ssh.run(script, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(_format_remote_error(action, result))


def _format_remote_error(action: str, result: subprocess.CompletedProcess[str]) -> str:
    output = "\n".join(
        part.strip()
        for part in (result.stdout, result.stderr)
        if part and part.strip()
    )
    if not output:
        output = "<no remote output captured>"
    return f"Failed to {action} on compute node:\n{output}"


def _cloud_init_user_data(hostname: str, user: str, public_key: str) -> str:
    return (
        "#cloud-config\n"
        f"hostname: {hostname}\n"
        "manage_etc_hosts: true\n"
        "ssh_pwauth: false\n"
        "disable_root: true\n"
        "users:\n"
        "  - default\n"
        f"  - name: {user}\n"
        "    groups: adm,sudo\n"
        "    shell: /bin/bash\n"
        "    sudo: \"ALL=(ALL) NOPASSWD:ALL\"\n"
        "    lock_passwd: true\n"
        "    ssh_authorized_keys:\n"
        f"      - {json.dumps(public_key)}\n"
        "runcmd:\n"
        "  - [ systemctl, enable, --now, ssh ]\n"
    )


def _cloud_init_meta_data(hostname: str) -> str:
    return f"instance-id: cloudlab-{hostname}\nlocal-hostname: {hostname}\n"


def _write_domain_xml(
    path: Path,
    *,
    name: str,
    memory_mib: int,
    vcpus: int,
    disk_path: str,
    seed_path: str,
    network: str,
) -> None:
    domain = ET.Element("domain", {"type": "kvm"})
    ET.SubElement(domain, "name").text = name
    ET.SubElement(domain, "memory", {"unit": "MiB"}).text = str(memory_mib)
    ET.SubElement(domain, "currentMemory", {"unit": "MiB"}).text = str(memory_mib)
    ET.SubElement(domain, "vcpu", {"placement": "static"}).text = str(vcpus)

    os_node = ET.SubElement(domain, "os")
    ET.SubElement(os_node, "type", {"arch": "x86_64", "machine": "pc"}).text = "hvm"
    ET.SubElement(os_node, "boot", {"dev": "hd"})

    features = ET.SubElement(domain, "features")
    ET.SubElement(features, "acpi")
    ET.SubElement(features, "apic")
    ET.SubElement(domain, "cpu", {"mode": "host-passthrough", "check": "none"})

    devices = ET.SubElement(domain, "devices")
    ET.SubElement(devices, "emulator").text = "/usr/bin/qemu-system-x86_64"

    disk = ET.SubElement(devices, "disk", {"type": "file", "device": "disk"})
    ET.SubElement(disk, "driver", {"name": "qemu", "type": "qcow2"})
    ET.SubElement(disk, "source", {"file": disk_path})
    ET.SubElement(disk, "target", {"dev": "vda", "bus": "virtio"})

    seed = ET.SubElement(devices, "disk", {"type": "file", "device": "cdrom"})
    ET.SubElement(seed, "driver", {"name": "qemu", "type": "raw"})
    ET.SubElement(seed, "source", {"file": seed_path})
    ET.SubElement(seed, "target", {"dev": "sda", "bus": "sata"})
    ET.SubElement(seed, "readonly")

    interface = ET.SubElement(devices, "interface", {"type": "network"})
    ET.SubElement(interface, "source", {"network": network})
    ET.SubElement(interface, "model", {"type": "virtio"})

    serial = ET.SubElement(devices, "serial", {"type": "pty"})
    ET.SubElement(serial, "target", {"port": "0"})

    console = ET.SubElement(devices, "console", {"type": "pty"})
    ET.SubElement(console, "target", {"type": "serial", "port": "0"})

    graphics = ET.SubElement(devices, "graphics", {"type": "vnc", "port": "-1", "autoport": "yes"})
    ET.SubElement(graphics, "listen", {"type": "address", "address": "127.0.0.1"})

    tree = ET.ElementTree(domain)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)
