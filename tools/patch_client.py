#!/usr/bin/env python3
"""Patch Standoff 2 0.11.0 APK: redirect RPC hosts in IL2CPP string literals.

Patches global-metadata.dat string literal table/data in place (host must fit
into the 18-byte slots of ams01..ams10.boltgaming.io) and repacks the APK.
Signing is done separately with zipalign + apksigner.
"""

import argparse
import os
import struct
import sys
import zipfile

METADATA_PATH = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
DOMAINS = [f"ams{i:02d}.boltgaming.io" for i in range(1, 11)]
MAX_HOST_LEN = 18


def patch_metadata(data: bytes, host: str, domains=None) -> bytes:
    if len(host.encode("utf-8")) > MAX_HOST_LEN:
        raise SystemExit(f"host too long ({len(host)} > {MAX_HOST_LEN}): {host!r}")
    if len(data) < 0x100 or struct.unpack_from("<I", data, 0)[0] != 0xFAB11BAF:
        raise SystemExit("not an IL2CPP global-metadata.dat")
    lit_off, lit_size, lit_data_off, lit_data_size = struct.unpack_from(
        "<IIII", data, 8
    )
    count = lit_size // 8
    b = bytearray(data)
    domains = list(domains or DOMAINS)
    new_host = host.encode("utf-8")
    patched = {}
    for i in range(count):
        length, data_index = struct.unpack_from("<Ii", b, lit_off + i * 8)
        if length <= 0 or length > 256:
            continue
        start = lit_data_off + data_index
        if start + length > len(b):
            continue
        try:
            s = bytes(b[start : start + length]).decode("utf-8")
        except UnicodeDecodeError:
            continue
        if s in domains:
            b[start : start + length] = new_host + b"\x00" * (length - len(new_host))
            struct.pack_into("<I", b, lit_off + i * 8, len(new_host))
            patched[s] = new_host
    missing = [d for d in domains if d not in patched]
    if missing:
        raise SystemExit(f"domain literals not found in metadata: {missing}")
    return bytes(b)


def patch_metadata_replace(data: bytes, old: str, new: str) -> bytes:
    """Rewrite exact string literals in global-metadata.dat in place.

    The replacement must not be longer than the original literal because the
    literal data area is fixed-size; remaining bytes are NUL padded.
    """
    old_b = old.encode("utf-8")
    new_b = new.encode("utf-8")
    if len(new_b) > len(old_b):
        raise SystemExit(f"replacement too long ({len(new_b)} > {len(old_b)}): {new!r}")
    if len(data) < 0x100 or struct.unpack_from("<I", data, 0)[0] != 0xFAB11BAF:
        raise SystemExit("not an IL2CPP global-metadata.dat")
    lit_off, lit_size, lit_data_off, lit_data_size = struct.unpack_from(
        "<IIII", data, 8
    )
    count = lit_size // 8
    b = bytearray(data)
    patched = 0
    for i in range(count):
        length, data_index = struct.unpack_from("<Ii", b, lit_off + i * 8)
        if length != len(old_b):
            continue
        start = lit_data_off + data_index
        if start + length > len(b):
            continue
        if bytes(b[start : start + length]) != old_b:
            continue
        b[start : start + length] = new_b + b"\x00" * (length - len(new_b))
        struct.pack_into("<I", b, lit_off + i * 8, len(new_b))
        patched += 1
    if not patched:
        raise SystemExit(f"literal not found in metadata: {old!r}")
    return bytes(b)


def repack(apk_in: str, apk_out: str, metadata: bytes):
    tmp = apk_out + ".tmp"
    with zipfile.ZipFile(apk_in, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            if info.filename == METADATA_PATH:
                zi = zipfile.ZipInfo(METADATA_PATH, date_time=info.date_time)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, metadata)
            else:
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zout.writestr(zi, zin.read(info.filename))
    os.replace(tmp, apk_out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--domains",
        default=",".join(DOMAINS),
        help="comma-separated host literals to replace",
    )
    ap.add_argument(
        "--host",
        required=True,
        help="RPC host (<=18 bytes, e.g. 127.0.0.1 or 192.168.0.105)",
    )
    args = ap.parse_args()
    with zipfile.ZipFile(args.apk) as z:
        meta = z.read(METADATA_PATH)
    new_meta = patch_metadata(meta, args.host)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    repack(args.apk, args.out, new_meta)
    print(f"patched {args.apk} -> {args.out}: RPC host {args.host!r}")


if __name__ == "__main__":
    main()
