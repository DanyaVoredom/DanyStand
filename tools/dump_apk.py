#!/usr/bin/env python3
"""Dump IL2CPP metadata from a Standoff 2 APK with the bundled Il2CppDumper."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUMPER = os.path.join(ROOT, "tools", "il2cppdumper-net7", "Il2CppDumper.dll")
METADATA_NAMES = (
    "assets/bin/Data/Managed/Metadata/global-metadata.dat",
    "assets/bin/Data/Managed/Metadata/global-metadata.dat".replace("/", "\\"),
)


def find_entry(zf, suffix):
    for info in zf.infolist():
        if info.filename.endswith(suffix):
            return info.filename
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("apk")
    ap.add_argument("--label", required=True, help="version label, e.g. 0.12.0")
    ap.add_argument("--abi", default="arm64-v8a")
    ap.add_argument("--out", default="")
    ap.add_argument("--dotnet", default=os.environ.get("DOTNET", "dotnet"))
    args = ap.parse_args()

    out = args.out or os.path.join(ROOT, "analysis", f"dump-{args.label}")
    os.makedirs(out, exist_ok=True)
    with zipfile.ZipFile(args.apk) as zf:
        so_name = find_entry(zf, f"lib/{args.abi}/libil2cpp.so")
        md_name = find_entry(zf, "global-metadata.dat")
        if so_name is None or md_name is None:
            raise SystemExit(
                f"missing libil2cpp.so ({args.abi}) or global-metadata.dat in {args.apk}"
            )
        tmp = tempfile.mkdtemp(prefix="dump_apk_")
        try:
            so = os.path.join(tmp, "libil2cpp.so")
            md = os.path.join(tmp, "global-metadata.dat")
            with open(so, "wb") as fh:
                fh.write(zf.read(so_name))
            with open(md, "wb") as fh:
                fh.write(zf.read(md_name))
            cmd = [args.dotnet, DUMPER, so, md, out]
            print("+", " ".join(cmd))
            env = dict(os.environ, DOTNET_ROLL_FORWARD="LatestMajor")
            subprocess.run(cmd, check=True, env=env)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    files = sorted(os.listdir(out))
    print(f"dump written to {out}: {', '.join(files)}")


if __name__ == "__main__":
    main()
