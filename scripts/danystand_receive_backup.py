#!/usr/bin/env python3
"""Receive a DanyStand backup pushed through a restricted SSH command."""

import os
import re
import sys
import tarfile

REQUIRED = ("players.json", "admin.json", "accounts.sqlite3")
KEEP = int(os.environ.get("DS_BACKUP_KEEP", "14"))


def main():
    command = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    match = re.fullmatch(r"backup (\d{8}-\d{6})", command.strip())
    if not match:
        print("invalid backup command", file=sys.stderr, flush=True)
        return 1
    dest_dir = os.environ.get("DS_BACKUP_DIR", "/root/danystand-backups")
    os.makedirs(dest_dir, mode=0o700, exist_ok=True)
    os.chmod(dest_dir, 0o700)
    name = "danystand-data-%s.tar.gz" % match.group(1)
    final_path = os.path.join(dest_dir, name)
    tmp_path = final_path + ".tmp"
    try:
        with open(tmp_path, "wb") as out:
            while True:
                chunk = sys.stdin.buffer.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        os.chmod(tmp_path, 0o600)
        with tarfile.open(tmp_path, "r:gz") as tar:
            names = set(tar.getnames())
        missing = [item for item in REQUIRED if "data/" + item not in names]
        if missing:
            print(
                "backup verification failed, missing: %s" % ", ".join(missing),
                file=sys.stderr,
                flush=True,
            )
            return 1
        os.replace(tmp_path, final_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    archives = sorted(
        item
        for item in os.listdir(dest_dir)
        if item.startswith("danystand-data-") and item.endswith(".tar.gz")
    )
    for item in archives[:-KEEP] if len(archives) > KEEP else []:
        os.remove(os.path.join(dest_dir, item))
    print("received %s (%d bytes)" % (final_path, os.path.getsize(final_path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
