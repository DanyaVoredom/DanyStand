#!/usr/bin/env python3
"""Patch level7 counter fix into the 0.11.0 OBB."""

import binascii
import hashlib
import os
import struct
import sys
import zlib

SRC_SHA256 = "c2bbb0da9301f5bc620638b884220f57d66f278e0ff3a660b0fb9b169733a1ad"
OUT_SHA256 = "d264436dcb896fa12f0f13dc1c5fcb92f4abc8799d37abe9b4ef671880cd822c"
OUT_MD5 = "3e453372f1a227633776466f2a8391b8"

LOCAL_HEADER_OFFSET = 366287607
PAYLOAD_OFFSET = 366287659
PAYLOAD_SIZE = 60136
LOCAL_CRC_OFFSET = LOCAL_HEADER_OFFSET + 14
CENTRAL_CRC_OFFSET = 505473200
UNCOMPRESSED_PATCH_OFFSET = 284480
UNCOMPRESSED_PATCH = b"\xf1\x09"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) != 3:
        print("usage: patch_obb_011.py <original.obb> <patched.obb>")
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    digest = sha256_file(src)
    if digest != SRC_SHA256:
        print("unexpected source sha256: %s" % digest)
        return 1
    with open(src, "rb") as f:
        f.seek(PAYLOAD_OFFSET)
        compressed = f.read(PAYLOAD_SIZE)
    raw = bytearray(zlib.decompress(compressed, -15))
    if raw[UNCOMPRESSED_PATCH_OFFSET : UNCOMPRESSED_PATCH_OFFSET + 2] != b"\x00\x00":
        print("unexpected level7 bytes at patch offset")
        return 1
    raw[UNCOMPRESSED_PATCH_OFFSET : UNCOMPRESSED_PATCH_OFFSET + 2] = UNCOMPRESSED_PATCH
    crc = binascii.crc32(raw) & 0xFFFFFFFF
    if crc != 0x7B438D8C:
        print("unexpected crc: %08x" % crc)
        return 1
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15, 6)
    repacked = compressor.compress(bytes(raw)) + compressor.flush()
    if len(repacked) > PAYLOAD_SIZE:
        print("repacked payload is too large: %d" % len(repacked))
        return 1
    repacked = repacked + b"\x00" * (PAYLOAD_SIZE - len(repacked))
    with open(src, "rb") as f, open(dst, "wb") as out:
        remaining = PAYLOAD_OFFSET
        while remaining:
            chunk = f.read(min(4 * 1024 * 1024, remaining))
            if not chunk:
                raise RuntimeError("unexpected eof")
            out.write(chunk)
            remaining -= len(chunk)
        out.write(repacked)
        f.seek(PAYLOAD_OFFSET + PAYLOAD_SIZE)
        remaining = os.path.getsize(src) - PAYLOAD_OFFSET - PAYLOAD_SIZE
        while remaining:
            chunk = f.read(min(4 * 1024 * 1024, remaining))
            if not chunk:
                raise RuntimeError("unexpected eof")
            out.write(chunk)
            remaining -= len(chunk)
    with open(dst, "r+b") as out:
        crc_bytes = struct.pack("<I", crc)
        out.seek(LOCAL_CRC_OFFSET)
        out.write(crc_bytes)
        out.seek(CENTRAL_CRC_OFFSET)
        out.write(crc_bytes)
    out_sha = sha256_file(dst)
    out_md5 = md5_file(dst)
    print("sha256", out_sha)
    print("md5", out_md5)
    if out_sha != OUT_SHA256 or out_md5 != OUT_MD5:
        print("patched obb hash mismatch")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
