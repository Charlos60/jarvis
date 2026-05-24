#!/usr/bin/env python3
"""Envía un comando al daemon de J.A.R.V.I.S."""

import socket
import sys
import subprocess

SOCKET_PATH = "/tmp/jarvis.sock"

cmd = sys.argv[1] if len(sys.argv) > 1 else "activate"

try:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(2)
    sock.connect(SOCKET_PATH)
    sock.sendall(cmd.encode())
    sock.close()
except (FileNotFoundError, ConnectionRefusedError):
    subprocess.run([
        "notify-send", "-u", "critical", "-t", "4000",
        "J.A.R.V.I.S.", "Daemon no activo. Reinicia sesión o ejecuta: python ~/jarvis/daemon.py"
    ], capture_output=True)
