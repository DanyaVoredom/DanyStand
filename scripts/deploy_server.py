#!/usr/bin/env python3
"""Deploy the DanyStand server to fold through the reverse SSH tunnel."""

import argparse
import io
import os
import subprocess
import sys
import tarfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REMOTE_DIR = "/data/data/com.termux/files/home/danystand-server"
SERVICE_DIR = "/data/data/com.termux/files/usr/var/service/danystand-server"


def make_tar():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in ("server/run.py", "server/so2", "server/proto_gen", "server/proto"):
            src = os.path.join(ROOT, rel)
            if not os.path.exists(src):
                continue
            tar.add(src, arcname=rel, filter=_filter)
        backup_script = os.path.join(ROOT, "scripts", "backup_server_data.py")
        tar.add(backup_script, arcname="backup_server_data.py", filter=_filter)
    return buf.getvalue()


def _filter(info):
    if "__pycache__" in info.name or info.name.endswith((".pyc", ".pyo")):
        return None
    return info


def run_script(public_ip, rpc_host, rpc_port, photon_port):
    run_file = f"""#!/data/data/com.termux/files/usr/bin/sh
export HOME=/data/data/com.termux/files/home
export PATH=/data/data/com.termux/files/usr/bin:$PATH
export PYTHONPATH=$HOME/danystand-pylib
cd $HOME/danystand-server/server
exec python3 -u run.py --host {rpc_host} --port {rpc_port} --photon-bind 0.0.0.0 --photon-port {photon_port} --photon-host {public_ip} --photon-advertise {public_ip} --data $HOME/danystand-server/server/data/players.json >> $HOME/danystand-server/server.log 2>&1
"""
    return run_file


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="fold")
    ap.add_argument("--public-ip", default="185.105.117.230")
    ap.add_argument("--rpc-host", default="0.0.0.0")
    ap.add_argument("--rpc-port", type=int, default=2222)
    ap.add_argument("--photon-port", type=int, default=5055)
    args = ap.parse_args()

    archive = make_tar()
    run_file = run_script(
        args.public_ip, args.rpc_host, args.rpc_port, args.photon_port
    )
    remote_script = f"""set -e
cd {REMOTE_DIR}
test -d server/data
rm -rf server/so2 server/proto_gen server/proto
tar -xzf - -C {REMOTE_DIR}
chmod 600 server/data/admin.json server/data/accounts.sqlite3 server/data/players.json 2>/dev/null || true
mkdir -p {SERVICE_DIR}
cat > {SERVICE_DIR}/run <<'RUNEOF'
{run_file}RUNEOF
chmod 755 {SERVICE_DIR}/run
rm -f {SERVICE_DIR}/down
sv restart {SERVICE_DIR}
sleep 2
sv status {SERVICE_DIR}
tail -n 5 {REMOTE_DIR}/server.log
"""
    cmd = ["ssh", args.host, remote_script]
    proc = subprocess.run(cmd, input=archive)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
