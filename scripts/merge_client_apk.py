#!/usr/bin/env python3
"""Merge an apktool-built Standoff 2 APK into the original APK.

The original APK keeps its assets (including global-metadata.dat) and native
libraries; manifest, resources, dex files and Frida gadget libraries come from
the built APK. RPC host literals in global-metadata.dat are rewritten in place.
The result is unsigned: run zipalign + apksigner afterwards.
"""

import argparse
import os
import re
import sys
import zipfile

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")
)
from patch_client import patch_metadata, patch_metadata_replace  # noqa: E402

DEX_RE = re.compile(r"^classes\d*\.dex$")
REPLACED_EXACT = {"AndroidManifest.xml", "resources.arsc"}


def is_replaced(name):
    return name in REPLACED_EXACT or name.startswith("res/") or DEX_RE.match(name)


def is_gadget(name):
    return "/libfrida-gadget" in name


def write_entry(zout, name, data, src_info=None, stored=False):
    zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
    zi.external_attr = src_info.external_attr if src_info else 0o644 << 16
    zi.create_system = src_info.create_system if src_info else 3
    zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    zout.writestr(zi, data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orig", required=True, help="original APK from the store")
    ap.add_argument("--built", required=True, help="APK produced by apktool b")
    ap.add_argument("--out", required=True)
    ap.add_argument("--host", required=True, help="RPC host to patch into metadata")
    ap.add_argument(
        "--domains",
        default="",
        help="comma-separated host literals to replace (default: 0.11 ams list)",
    )
    ap.add_argument(
        "--replace",
        action="append",
        default=[],
        metavar="OLD=NEW",
        help="additional exact metadata string literal replacement (repeatable)",
    )
    args = ap.parse_args()

    tmp = args.out + ".tmp"
    counts = {"orig": 0, "built": 0, "gadget": 0}
    with (
        zipfile.ZipFile(args.orig) as zo,
        zipfile.ZipFile(args.built) as zb,
        zipfile.ZipFile(tmp, "w") as zw,
    ):
        built = {i.filename: i for i in zb.infolist()}
        for info in zo.infolist():
            name = info.filename
            if name.startswith("META-INF/"):
                continue
            if is_replaced(name) or is_gadget(name):
                continue
            data = zo.read(name)
            if name.endswith("global-metadata.dat"):
                before = len(data)
                domains = [d for d in args.domains.split(",") if d] or None
                data = patch_metadata(data, args.host, domains)
                for spec in args.replace:
                    if "=" not in spec:
                        raise SystemExit(
                            f"bad --replace value (expected OLD=NEW): {spec!r}"
                        )
                    old, new = spec.split("=", 1)
                    data = patch_metadata_replace(data, old, new)
                    print(f"replaced metadata literal {old!r} -> {new!r}")
                print(f"patched metadata host -> {args.host} ({before} bytes)")
            write_entry(zw, name, data, info)
            counts["orig"] += 1
        for name, info in built.items():
            if not (is_replaced(name) or is_gadget(name)):
                continue
            stored = name == "resources.arsc" or (
                name.startswith("lib/") and name.endswith(".so")
            )
            write_entry(zw, name, zb.read(name), info, stored=stored)
            counts["built" if not is_gadget(name) else "gadget"] += 1
    os.replace(tmp, args.out)
    print(f"merged {args.out}: {counts}")


if __name__ == "__main__":
    main()
