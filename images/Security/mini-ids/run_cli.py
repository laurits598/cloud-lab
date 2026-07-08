#!/usr/bin/env python3
"""Standalone CLI launcher for the mini-IDS (no Docker required).

Runs the exact same entry point the container uses (app.main), but from a plain
Python process. Just:

    sudo python3 run_cli.py

Packet sniffing needs raw-socket access, so run with sudo (or grant the Python
binary CAP_NET_RAW). Everything else is reused unchanged from the app/ package
and config.yaml.
"""

import os
import sys

# Run from the project root so the relative paths in config.yaml
# (models/..., logs/alerts.csv) resolve no matter where this is launched from.
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from app.main import main

if __name__ == "__main__":
    try:
        main()
    except PermissionError:
        sys.exit(
            "[!] Permission denied opening a raw socket. "
            "Run with sudo, e.g.: sudo python3 run_cli.py"
        )
