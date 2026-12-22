#!/usr/bin/env python3
"""Launch Standoff 2 0.11.0 on the phone, load the Frida auth hook, tap Google sign-in."""

import argparse
import subprocess
import sys
import time

import frida

SCRIPT = "/root/projects/DanyStand/client/frida/so2_auth.js"
ACTIVITY = "com.axlebolt.standoff2/com.google.firebase.MessagingUnityPlayerActivity"


def sh(cmd, timeout=25):
    return subprocess.run(
        cmd, shell=True, capture_output=True, text=True, timeout=timeout
    )


def tap(x, y):
    cmd = f"ssh -o BatchMode=yes termux \"su -c 'input tap {int(x)} {int(y)}'\""
    r = sh(cmd, 20)
    print(
        "tap:", r.returncode, r.stdout.strip()[:120], r.stderr.strip()[:120], flush=True
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--addr", default="192.168.0.101:27042")
    ap.add_argument("--token", default="", help="TestAuth token: password or nickname:password")
    ap.add_argument("--package", default="com.axlebolt.standoff2")
    ap.add_argument("--tap", default="975,568", help="x,y of the Google sign-in button")
    ap.add_argument(
        "--wait", type=float, default=13.0, help="seconds between app launch and tap"
    )
    ap.add_argument(
        "--duration", type=float, default=40.0, help="seconds to keep the hook alive"
    )
    args = ap.parse_args()
    if not args.token:
        ap.error("--token is required")

    dev = frida.get_device_manager().add_remote_device(args.addr)
    with open(SCRIPT) as fh:
        js = fh.read()
    js = f"globalThis.SO2_TOKEN = {args.token!r};\n" + js

    def on_message(message, data):
        if message.get("type") == "send":
            print("FRIDA:", message.get("payload"), flush=True)
        elif message.get("type") == "error":
            print(
                "FRIDA ERROR:",
                (message.get("stack") or message.get("description") or "")[:400],
                flush=True,
            )

    sh(f"ssh -o BatchMode=yes termux \"su -c 'am force-stop {args.package}'\"")
    time.sleep(0.5)
    sh(f"ssh -o BatchMode=yes termux \"su -c 'am start -n {ACTIVITY}'\"")
    pid = None
    for _ in range(40):
        time.sleep(0.25)
        for p in dev.enumerate_processes():
            if p.name == args.package or p.name.lower().startswith("standoff"):
                pid = p.pid
                break
        if pid:
            break
    if not pid:
        raise SystemExit("app process not found")
    print("attaching pid", pid, flush=True)
    session = dev.attach(pid)
    script = session.create_script(js)
    script.on("message", on_message)
    script.load()
    print("script loaded, waiting for login screen...", flush=True)
    time.sleep(args.wait)
    for i in range(3):
        tap(*[int(v) for v in args.tap.split(",")])
        time.sleep(2.5)
    end = time.monotonic() + max(0.0, args.duration - args.wait - 7.5)
    print("hook active; keeping session alive...", flush=True)
    try:
        while time.monotonic() < end:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
