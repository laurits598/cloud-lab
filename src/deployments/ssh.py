from __future__ import annotations

import hashlib
import os
import pwd
import subprocess
from pathlib import Path


class SSHSession:
    def __init__(self, remote: str, control_dir: str | None = None):
        self.remote = remote
        self.control_dir = Path(control_dir or "/tmp")
        self.control_path = self.control_dir / f"cloudlab-ssh-{self._token(remote)}.sock"
        self.identity_file = self._resolve_identity_file()

    def ensure_connection(self) -> None:
        if self._control_is_alive():
            return

        if self.control_path.exists():
            try:
                self.control_path.unlink()
            except FileNotFoundError:
                pass

        self.control_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ssh",
                "-MNf",
                "-i",
                str(self.identity_file),
                "-o",
                "ControlMaster=auto",
                "-o",
                "ControlPersist=10m",
                "-o",
                f"ControlPath={self.control_path}",
                "-o",
                "IdentitiesOnly=yes",
                self.remote,
            ],
            check=True,
        )

    def run(self, command: str, *, capture_output: bool = False) -> subprocess.CompletedProcess[str]:
        self.ensure_connection()
        return subprocess.run(
            self._ssh_base_args() + [self.remote, command],
            capture_output=capture_output,
            text=True,
            check=not capture_output,
        )

    def copy_to_remote(self, local_paths: list[str], remote_path: str) -> None:
        self.ensure_connection()
        subprocess.run(
            self._scp_base_args() + [*local_paths, f"{self.remote}:{remote_path}"],
            check=True,
        )

    def _ssh_base_args(self) -> list[str]:
        return [
            "ssh",
            "-i",
            str(self.identity_file),
            "-o",
            "ControlMaster=auto",
            "-o",
            "ControlPersist=10m",
            "-o",
            f"ControlPath={self.control_path}",
            "-o",
            "BatchMode=yes",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "StrictHostKeyChecking=accept-new",
        ]

    def _scp_base_args(self) -> list[str]:
        return [
            "scp",
            "-i",
            str(self.identity_file),
            "-o",
            "ControlMaster=auto",
            "-o",
            "ControlPersist=10m",
            "-o",
            f"ControlPath={self.control_path}",
            "-o",
            "BatchMode=yes",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "StrictHostKeyChecking=accept-new",
        ]

    @staticmethod
    def _token(remote: str) -> str:
        return hashlib.sha1(remote.encode("utf-8")).hexdigest()[:16]

    def _control_is_alive(self) -> bool:
        if not self.control_path.exists():
            return False

        result = subprocess.run(
            [
                "ssh",
                "-O",
                "check",
                "-o",
                f"ControlPath={self.control_path}",
                self.remote,
            ],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def _resolve_identity_file(self) -> Path:
        candidates = self._candidate_identity_files()
        for path in candidates:
            if path.exists():
                return path

        searched = ", ".join(str(path) for path in candidates)
        raise FileNotFoundError(
            "Could not find an SSH private key for the compute node. "
            f"Looked in: {searched}"
        )

    def _candidate_identity_files(self) -> list[Path]:
        user_home = self._invoking_user_home()
        paths = [
            user_home / ".ssh" / "id_ed25519",
            user_home / ".ssh" / "id_rsa",
            Path.home() / ".ssh" / "id_ed25519",
            Path.home() / ".ssh" / "id_rsa",
        ]
        return list(dict.fromkeys(paths))

    @staticmethod
    def _invoking_user_home() -> Path:
        sudo_user = os.environ.get("SUDO_USER")
        if sudo_user and sudo_user != "root":
            try:
                return Path(pwd.getpwnam(sudo_user).pw_dir)
            except KeyError:
                pass
        return Path.home()
