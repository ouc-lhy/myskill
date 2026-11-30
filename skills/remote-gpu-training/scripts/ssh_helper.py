"""Generic paramiko helper for password-based SSH/SFTP access to a GPU rental server.

Usage:
    from ssh_helper import Server
    s = Server(host, port, user, password)
    code, out, err = s.run("nvidia-smi | head -20")
    s.upload_dir("local/path", "/remote/path")
    s.download_file("/remote/file", "local/file")
"""

from __future__ import annotations

import os
from pathlib import Path

import paramiko


class Server:
    def __init__(self, host: str, port: int, user: str, password: str):
        self.host = host
        self.port = port
        self.user = user
        self.password = password

    def _client(self) -> paramiko.SSHClient:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            self.host,
            port=self.port,
            username=self.user,
            password=self.password,
            timeout=30,
            allow_agent=False,
            look_for_keys=False,
        )
        return client

    def run(self, cmd: str, timeout: int = 300) -> tuple[int, str, str]:
        """Execute a remote command and return (exit_code, stdout, stderr)."""
        client = self._client()
        try:
            stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout, get_pty=True)
            out = stdout.read().decode(errors="replace")
            err = stderr.read().decode(errors="replace")
            code = stdout.channel.recv_exit_status()
            return code, out, err
        finally:
            client.close()

    def _mkdir_p(self, sftp: paramiko.SFTPClient, remote_dir: str) -> None:
        remote_dir = remote_dir.replace("\\", "/").rstrip("/")
        parts = remote_dir.strip("/").split("/")
        cur = ""
        for part in parts:
            cur = cur + "/" + part
            try:
                sftp.stat(cur)
            except IOError:
                try:
                    sftp.mkdir(cur)
                except IOError:
                    pass

    def upload_dir(self, local_dir: str, remote_dir: str) -> None:
        """Recursively upload a local directory to a remote path."""
        local = Path(local_dir)
        remote = remote_dir.replace("\\", "/").rstrip("/")
        client = self._client()
        try:
            sftp = client.open_sftp()
            self._mkdir_p(sftp, remote)
            for p in local.rglob("*"):
                if p.is_dir():
                    rel = p.relative_to(local).as_posix()
                    rdir = f"{remote}/{rel}"
                    try:
                        sftp.stat(rdir)
                    except IOError:
                        sftp.mkdir(rdir)
                else:
                    rel = p.relative_to(local).as_posix()
                    rfile = f"{remote}/{rel}"
                    self._mkdir_p(sftp, os.path.dirname(rfile))
                    sftp.put(str(p), rfile)
            sftp.close()
        finally:
            client.close()

    def upload_files(self, file_map: dict[str, str]) -> None:
        """Upload {local_path: remote_path}."""
        client = self._client()
        try:
            sftp = client.open_sftp()
            for local, remote in file_map.items():
                remote = remote.replace("\\", "/")
                self._mkdir_p(sftp, os.path.dirname(remote))
                sftp.put(local, remote)
            sftp.close()
        finally:
            client.close()

    def download_file(self, remote_path: str, local_path: str) -> None:
        """Download a single file from the server."""
        client = self._client()
        try:
            sftp = client.open_sftp()
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            sftp.get(remote_path, local_path)
            sftp.close()
        finally:
            client.close()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 6:
        print("Usage: ssh_helper.py HOST PORT USER PASSWORD 'command'")
        sys.exit(1)
    host, port, user, password, cmd = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
    s = Server(host, port, user, password)
    code, out, err = s.run(cmd)
    print(out)
    if err:
        print(err, file=sys.stderr)
    sys.exit(code)
