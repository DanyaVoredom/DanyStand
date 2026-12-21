#!/usr/bin/env python3
"""Manage the local admin account credentials.

The password is never stored in plaintext: server/data/admin.json keeps only
a scrypt hash and salt (server/data/ is gitignored). Login in the game uses
TestAuth token = password (or "<nickname>:<password>").
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FILE = os.path.join(ROOT, "server", "data", "admin.json")
SCRYPT_N, SCRYPT_R, SCRYPT_P = 16384, 8, 1


def load(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except Exception:
        return None


def verify(path, password):
    cfg = load(path)
    if not cfg:
        return False, "admin.json not found"
    try:
        salt = base64.b64decode(cfg["salt"])
        expected = base64.b64decode(cfg["hash"])
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(cfg.get("n", SCRYPT_N)),
            r=int(cfg.get("r", SCRYPT_R)),
            p=int(cfg.get("p", SCRYPT_P)),
            dklen=len(expected),
        )
    except Exception as exc:
        return False, f"invalid admin.json: {exc}"
    return hmac.compare_digest(dk, expected), cfg.get("nickname", "")


def set_password(path, nickname, password):
    if not nickname or not password:
        raise SystemExit("nickname and password must be non-empty")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    cfg = {
        "nickname": nickname,
        "algo": "scrypt",
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
        "salt": base64.b64encode(salt).decode(),
        "hash": base64.b64encode(dk).decode(),
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(cfg, fh, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return cfg


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", default=DEFAULT_FILE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("set-password")
    sp.add_argument("nickname")
    sp.add_argument("password")
    vp = sub.add_parser("verify")
    vp.add_argument("password")
    sub.add_parser("show")
    args = ap.parse_args()

    if args.cmd == "set-password":
        cfg = set_password(args.file, args.nickname, args.password)
        print(f"admin credentials saved: nickname={cfg['nickname']} file={args.file}")
    elif args.cmd == "verify":
        ok, info = verify(args.file, args.password)
        print("OK" if ok else "FAILED", info)
        sys.exit(0 if ok else 1)
    elif args.cmd == "show":
        cfg = load(args.file)
        if not cfg:
            print("admin.json not found")
            sys.exit(1)
        print({k: v for k, v in cfg.items() if k not in ("salt", "hash")})


if __name__ == "__main__":
    main()
