#!/usr/bin/env python3
"""Back up DanyStand server data on the VPS and prune old archives."""

import os
import sys
import time
import tarfile

SRC_DIR = os.environ.get("DS_DATA_DIR", "/opt/danystand/server/data")
DEST_DIR = os.environ.get("DS_BACKUP_DIR", "/root/danystand-backups")
KEEP = int(os.environ.get("DS_BACKUP_KEEP", "14"))
REQUIRED = ("players.json", "admin.json", "accounts.sqlite3")


def main():
    if not os.path.isdir(SRC_DIR):
        print("missing data dir: %s" % SRC_DIR, flush=True)
        return 1
    os.makedirs(DEST_DIR, mode=0o700, exist_ok=True)
    os.chmod(DEST_DIR, 0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    final_path = os.path.join(DEST_DIR, "danystand-data-%s.tar.gz" % stamp)
    tmp_path = final_path + ".tmp"
    with tarfile.open(tmp_path, "w:gz") as tar:
        tar.add(SRC_DIR, arcname="data")
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, final_path)
    with tarfile.open(final_path, "r:gz") as tar:
        names = set(tar.getnames())
    missing = [name for name in REQUIRED if "data/" + name not in names]
    if missing:
        print(
            "backup verification failed, missing: %s" % ", ".join(missing), flush=True
        )
        return 1
    archives = sorted(
        name
        for name in os.listdir(DEST_DIR)
        if name.startswith("danystand-data-") and name.endswith(".tar.gz")
    )
    removed = 0
    for name in archives[:-KEEP] if len(archives) > KEEP else []:
        os.remove(os.path.join(DEST_DIR, name))
        removed += 1
    print(
        "backup ok: %s (%d bytes), archives=%d, removed=%d"
        % (final_path, os.path.getsize(final_path), min(len(archives), KEEP), removed),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
