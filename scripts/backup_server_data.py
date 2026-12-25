#!/usr/bin/env python3
"""Back up DanyStand server data and optionally push the archive over SSH."""

import argparse
import calendar
import os
import subprocess
import sys
import tarfile
import time

REQUIRED = ("players.json", "admin.json", "accounts.sqlite3")


def verify_archive(path):
    with tarfile.open(path, "r:gz") as tar:
        names = set(tar.getnames())
    missing = [name for name in REQUIRED if "data/" + name not in names]
    return missing


def prune_backups(dest_dir, keep):
    archives = sorted(
        name
        for name in os.listdir(dest_dir)
        if name.startswith("danystand-data-") and name.endswith(".tar.gz")
    )
    removed = 0
    for name in archives[:-keep] if len(archives) > keep else []:
        os.remove(os.path.join(dest_dir, name))
        removed += 1
    return len(archives), removed


def make_backup(src_dir, dest_dir, keep):
    if not os.path.isdir(src_dir):
        print("missing data dir: %s" % src_dir, flush=True)
        return None
    os.makedirs(dest_dir, mode=0o700, exist_ok=True)
    os.chmod(dest_dir, 0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    final_path = os.path.join(dest_dir, "danystand-data-%s.tar.gz" % stamp)
    tmp_path = final_path + ".tmp"
    try:
        with tarfile.open(tmp_path, "w:gz") as tar:
            tar.add(src_dir, arcname="data")
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, final_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    missing = verify_archive(final_path)
    if missing:
        print(
            "backup verification failed, missing: %s" % ", ".join(missing),
            flush=True,
        )
        os.remove(final_path)
        return None
    total, removed = prune_backups(dest_dir, keep)
    print(
        "backup ok: %s (%d bytes), archives=%d, removed=%d"
        % (final_path, os.path.getsize(final_path), min(total, keep), removed),
        flush=True,
    )
    return final_path


def push_backup(path, host, key=None, port=None):
    name = os.path.basename(path)
    stamp = name[len("danystand-data-") : -len(".tar.gz")]
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
    ]
    if key:
        cmd += ["-i", key]
    if port:
        cmd += ["-p", str(port)]
    cmd += [host, "backup %s" % stamp]
    with open(path, "rb") as stream:
        proc = subprocess.run(cmd, stdin=stream, capture_output=True, text=True)
    if proc.returncode != 0:
        print(
            "remote backup failed: %s" % (proc.stderr.strip() or proc.returncode),
            file=sys.stderr,
            flush=True,
        )
        return False
    print("remote backup ok: %s" % proc.stdout.strip(), flush=True)
    return True


def next_run_delay(hour, minute):
    now = time.time()
    tm = time.gmtime(now)
    target = calendar.timegm(
        (tm.tm_year, tm.tm_mon, tm.tm_mday, hour, minute, 0, 0, 0, 0)
    )
    if target <= now:
        target += 86400
    return max(1, int(target - now))


def run_once(args, src_dir, dest_dir, keep):
    path = make_backup(src_dir, dest_dir, keep)
    if not path:
        return 1
    if args.remote_host:
        if not push_backup(path, args.remote_host, args.remote_key, args.remote_port):
            return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data-dir",
        default=os.environ.get("DS_DATA_DIR", "/opt/danystand/server/data"),
    )
    ap.add_argument(
        "--backup-dir",
        default=os.environ.get("DS_BACKUP_DIR", "/root/danystand-backups"),
    )
    ap.add_argument(
        "--keep", type=int, default=int(os.environ.get("DS_BACKUP_KEEP", "14"))
    )
    ap.add_argument("--remote-host", default=os.environ.get("DS_REMOTE_HOST", ""))
    ap.add_argument("--remote-key", default=os.environ.get("DS_REMOTE_KEY", ""))
    ap.add_argument(
        "--remote-port", type=int, default=int(os.environ.get("DS_REMOTE_PORT", "0"))
    )
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--hour", type=int, default=4)
    ap.add_argument("--minute", type=int, default=30)
    args = ap.parse_args()
    if args.loop:
        while True:
            rc = run_once(args, args.data_dir, args.backup_dir, args.keep)
            if rc != 0:
                delay = 600
            else:
                delay = next_run_delay(args.hour, args.minute)
            print("next backup in %d seconds" % delay, flush=True)
            time.sleep(delay)
    return run_once(args, args.data_dir, args.backup_dir, args.keep)


if __name__ == "__main__":
    sys.exit(main())
