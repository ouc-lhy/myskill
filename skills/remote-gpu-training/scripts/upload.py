"""Upload a local directory to a remote GPU server via SFTP.

Usage:
    python upload.py <local_dir> <remote_dir> [host] [port] [user] [password]

If credentials are not given on the command line, set the environment
variables RGT_HOST, RGT_PORT, RGT_USER, RGT_PASSWORD.
"""

from __future__ import annotations

import os
import sys

# Allow importing the Server class from the sibling ssh_helper module.
sys.path.insert(0, os.path.dirname(__file__))
from ssh_helper import Server


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: upload.py <local_dir> <remote_dir> [host] [port] [user] [password]")
        sys.exit(1)

    local_dir, remote_dir = sys.argv[1], sys.argv[2]

    if len(sys.argv) >= 7:
        host, port, user, password = sys.argv[3], int(sys.argv[4]), sys.argv[5], sys.argv[6]
    else:
        host = os.environ.get("RGT_HOST")
        port = int(os.environ.get("RGT_PORT", "22"))
        user = os.environ.get("RGT_USER")
        password = os.environ.get("RGT_PASSWORD")

    if not host or not user or not password:
        raise SystemExit("Server credentials not provided. Use CLI args or RGT_* env vars.")

    s = Server(host, port, user, password)
    s.upload_dir(local_dir, remote_dir)
    print(f"Uploaded {local_dir} -> {remote_dir}")


if __name__ == "__main__":
    main()
