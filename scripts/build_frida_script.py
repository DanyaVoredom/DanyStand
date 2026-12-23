#!/usr/bin/env python3
"""Build the per-version Frida gadget script bundle.

Substitutes the target package name and VERSION_CFG values into
client/frida/so2_gadget.js, prepends the frida-java-bridge import and bundles
with esbuild from the local frida-build directory.
"""

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "client", "frida", "so2_gadget.js")
OLD_PACKAGE = "com.danystand.standoff2"


def render_cfg(cfg):
    keys = [
        "version",
        "ptrSize",
        "bots",
        "tokenCtor",
        "resultSuccess",
        "providerBaseSignIn",
        "providerCallback",
        "boltManagerInstance",
        "boltPlayerApiInstance",
        "accountClick",
        "getLastSignInAccount",
        "unityFrameAddr",
        "boltUnityInit",
        "googleSignIn",
        "accountManagerOffset",
        "ticketOffset",
        "ipOffset",
        "dnsOffset",
        "tokenNamespace",
        "tokenClassName",
        "endpointConfigOffset",
        "portSelectOffset",
        "portBOffset",
        "boltSetIp",
        "staticDummyThis",
        "obbReadyCheck",
        "obbReadyPathOffset",
        "obbReadyNameOffset",
    ]
    lines = ["const VERSION_CFG = {"]
    for k in keys:
        v = cfg.get(k)
        if k == "version":
            v = json.dumps(v)
        elif k == "tokenNamespace":
            v = json.dumps(cfg.get(k, "Axlebolt.Bolt.Auth"))
        elif k == "tokenClassName":
            v = json.dumps(cfg.get(k, "TokenCredential"))
        elif isinstance(v, bool):
            v = "true" if v else "false"
        elif k == "bots":
            v = "true" if v else "false"
        elif k == "ptrSize":
            v = int(v)
        elif v is None:
            v = "null"
        else:
            v = hex(int(v))
        lines.append(f"  {k}: {v},")
    lines.append("};")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--config", required=True, help="VERSION_CFG JSON")
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--build-dir", default="/tmp/opencode/frida-build2", help="dir with esbuild"
    )
    args = ap.parse_args()

    cfg = json.load(open(args.config))
    src = open(SRC, encoding="utf-8").read()
    src = src.replace(OLD_PACKAGE, args.package)
    block = re.compile(r"// BEGIN VERSION_CFG.*?// END VERSION_CFG", re.S)
    if not block.search(src):
        raise SystemExit("VERSION_CFG markers not found")
    src = block.sub(
        "// BEGIN VERSION_CFG\n" + render_cfg(cfg) + "\n// END VERSION_CFG", src
    )
    src = 'import Java from "frida-java-bridge";\n' + src

    build_dir = os.path.abspath(args.build_dir)
    src_path = os.path.join(build_dir, "so2_gadget_src.js")
    open(src_path, "w", encoding="utf-8").write(src)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    cmd = [
        os.path.join(build_dir, "node_modules", ".bin", "esbuild"),
        src_path,
        "--bundle",
        "--platform=neutral",
        "--format=iife",
        "--outfile=" + out,
    ]
    subprocess.run(cmd, check=True)
    print(f"built {out} ({os.path.getsize(out)} bytes)")


if __name__ == "__main__":
    main()
