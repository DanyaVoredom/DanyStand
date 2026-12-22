#!/usr/bin/env python3
"""Deploy the DanyStand RPC+Photon server to the VPS over SSH.

Copies server code (and optionally runtime data) to /opt/danystand, writes the
systemd unit and restarts the service. Requires an ssh alias with root access
and the Python venv already prepared on the remote host (see README.md).
"""

import argparse
import os
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REMOTE_DIR = "/opt/danystand"


def run(cmd, **kw):
    print("+", " ".join(cmd))
    return subprocess.run(cmd, check=True, **kw)


def make_tar(path, include_data):
    files = [
        "server/run.py",
        "server/so2",
        "server/proto_gen",
        "server/proto",
        "server/data/admin.json",
    ]
    if include_data:
        files.append("server/data/players.json")
    with tarfile.open(path, "w:gz") as tar:
        for rel in files:
            src = os.path.join(ROOT, rel)
            if not os.path.exists(src):
                continue
            tar.add(src, arcname=rel, filter=_filter)


def _filter(info):
    if "__pycache__" in info.name or info.name.endswith((".pyc", ".pyo")):
        return None
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="vpsru")
    ap.add_argument("--public-ip", default="185.105.117.230")
    ap.add_argument("--port", type=int, default=2222)
    ap.add_argument("--photon-port", type=int, default=5055)
    ap.add_argument("--with-data", action="store_true")
    args = ap.parse_args()

    with tempfile.NamedTemporaryFile(suffix=".tgz", delete=False) as fh:
        local_tar = fh.name
    try:
        make_tar(local_tar, args.with_data)
        remote_tar = "/tmp/danystand-deploy.tgz"
        run(["scp", "-q", local_tar, f"{args.host}:{remote_tar}"])
        unit = f"""[Unit]
Description=DanyStand Standoff 2 multiversion private server (RPC+Photon)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={REMOTE_DIR}/server
ExecStart=/opt/danystand/venv/bin/python3 -u run.py --host {args.public_ip} --port {args.port} --photon-bind 0.0.0.0 --photon-port {args.photon_port} --photon-host {args.public_ip} --photon-advertise {args.public_ip} --data {REMOTE_DIR}/server/data/players.json
Restart=always
RestartSec=3
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
"""
        remote_script = (
            "set -e; "
            "systemctl stop danystand 2>/dev/null || true; "
            f"mkdir -p {REMOTE_DIR}; "
            f"tar xzf {remote_tar} -C {REMOTE_DIR}; "
            f"chmod 600 {REMOTE_DIR}/server/data/admin.json; "
            f"mkdir -p {REMOTE_DIR}/server/data/versions; "
            f"cat > /etc/systemd/system/danystand.service <<'EOF'\n{unit}EOF\n"
            "systemctl daemon-reload; "
            "systemctl enable --now danystand; "
            "sleep 1; systemctl is-active danystand; "
            "ss -ltnup | grep -E ':("
            f"{args.port}|{args.photon_port})' || true"
        )
        run(["ssh", args.host, remote_script])
    finally:
        try:
            os.unlink(local_tar)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
