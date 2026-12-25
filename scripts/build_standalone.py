#!/usr/bin/env python3
"""Merge a patched APK delta, final OBB assets and Frida gadget into one APK."""

import argparse
import json
import os
import posixpath
import time
import zipfile


def write_entry(zw, name, data, info=None, stored=False):
    zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
    zi.external_attr = info.external_attr if info else (0o644 << 16)
    zi.create_system = info.create_system if info else 3
    zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    zw.writestr(zi, data)


def write_from_info(zw, name, data, info):
    zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
    zi.external_attr = info.external_attr
    zi.create_system = info.create_system
    zi.compress_type = info.compress_type
    zw.writestr(zi, data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orig", required=True)
    ap.add_argument("--delta", required=True)
    ap.add_argument("--obb", required=True)
    ap.add_argument("--gadget", required=True)
    ap.add_argument("--gadget-name", required=True)
    ap.add_argument("--script", default="")
    ap.add_argument("--script-name", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    t0 = time.time()

    def log(*items):
        print(f"[{time.time() - t0:.1f}s]", *items, flush=True)

    script_name = args.script_name
    if args.script and not script_name:
        script_name = posixpath.join(
            posixpath.dirname(args.gadget_name), "libfrida-gadget.script.so"
        )
    script_data = open(args.script, "rb").read() if args.script else None

    tmp = args.out + ".tmp"
    with (
        zipfile.ZipFile(args.orig) as zo,
        zipfile.ZipFile(args.delta) as zd,
        zipfile.ZipFile(args.obb) as zb,
        zipfile.ZipFile(tmp, "w") as zw,
    ):
        meta = json.loads(zd.read("delta_meta.json"))
        removed = set(meta["removed"])
        delta_names = {n for n in zd.namelist() if n != "delta_meta.json"}
        orig_names = {i.filename for i in zo.infolist()}
        counts = {"orig": 0, "delta": 0, "obb": 0, "script": 0}
        for info in zo.infolist():
            name = info.filename
            if name.startswith("META-INF/") or name in removed:
                continue
            if name in delta_names:
                if name == script_name and script_data is not None:
                    write_from_info(zw, name, script_data, zd.getinfo(name))
                    counts["script"] += 1
                else:
                    write_from_info(zw, name, zd.read(name), zd.getinfo(name))
                    counts["delta"] += 1
                continue
            data = zo.read(name)
            stored = name == "resources.arsc"
            write_entry(zw, name, data, info, stored=stored)
            counts["orig"] += 1
        for name in sorted(delta_names - orig_names):
            if name == script_name and script_data is not None:
                write_entry(zw, name, script_data, zd.getinfo(name), stored=True)
                counts["script"] += 1
            else:
                write_from_info(zw, name, zd.read(name), zd.getinfo(name))
                counts["delta"] += 1
        if script_name and script_name not in orig_names | delta_names:
            if script_data is None:
                raise SystemExit("missing script entry in delta: " + script_name)
            write_entry(zw, script_name, script_data, None, stored=True)
            counts["script"] += 1
        write_entry(
            zw,
            args.gadget_name,
            open(args.gadget, "rb").read(),
            None,
            stored=True,
        )
        log("base written", counts)
        n = 0
        obb_bytes = 0
        for info in zb.infolist():
            if info.is_dir():
                continue
            if info.filename in orig_names or info.filename in delta_names:
                raise SystemExit("duplicate path " + info.filename)
            write_from_info(zw, info.filename, zb.read(info), info)
            n += 1
            obb_bytes += info.file_size
            if n % 500 == 0:
                log("obb", n)
        counts["obb"] = n
        log("obb written", n, "bytes", obb_bytes)
    os.replace(tmp, args.out)
    log("done", counts, "size", os.path.getsize(args.out))


if __name__ == "__main__":
    main()
