#!/usr/bin/env python3
"""Generate the per-version VERSION_CFG block for client/frida/so2_gadget.js.

Reads an Il2CppDumper output directory (script.json + dump.cs) and resolves the
symbols/offsets the login hook needs. Bots are only enabled for 0.11.0 because
that module's class/field offsets are specific to it.
"""

import argparse
import json
import os
import re

SYMBOLS = {
    "tokenCtor": "Axlebolt.Bolt.Auth.TokenCredential$$.ctor",
    "resultSuccess": "Axlebolt.Standoff.Main.Account.CredentialResult$$Success",
    "providerBaseSignIn": "Axlebolt.Standoff.Main.Account.CredentialProvider$$SignIn",
    "providerCallback": "Axlebolt.Standoff.Main.Account.CredentialProvider$$Callback",
    "boltManagerInstance": "Axlebolt.Standoff.Main.BoltManager$$get_Instance",
    "boltPlayerApiInstance": "Axlebolt.Bolt.BoltPlayerApi$$get_Instance",
    "unityFrameAddr": "Axlebolt.Bolt.Unity.BoltUnityBridge$$Update",
    "boltUnityInit": "Axlebolt.Bolt.Unity.BoltUnityApi$$Init",
    "googleSignIn": "Axlebolt.Standoff.Main.Account.GoogleCredentialProvider$$SignIn",
    "getLastSignInAccount": "Axlebolt.Standoff.Main.Account.AccountManager$$GetLastSignInAccount",
}

BOTS_VERSIONS = {"0.11.0"}

# Versions whose symbols/offsets were resolved manually and whose readable
# class names were removed by obfuscation (0.26.0). Values are documented in
# analysis/0.26-client.md; RVAs come from analysis/dump-0.26.0/script.json.
FULL_CFGS = {
    "0.26.0": {
        "ptrSize": 8,
        "bots": False,
        "tokenCtor": 0x257E510,
        "tokenNamespace": "",
        "tokenClassName": "GHBFAFFBBBGFCAF",
        "resultSuccess": 0x231DB8C,
        "providerBaseSignIn": 0x231D7C8,
        "providerCallback": 0x231D850,
        "boltManagerInstance": 0x1E91408,
        "boltPlayerApiInstance": 0x314BA50,
        "unityFrameAddr": 0x13D9FF0,
        "boltUnityInit": 0x2E06128,
        "googleSignIn": 0x231E970,
        "accountClick": 0x231CFCC,
        "getLastSignInAccount": 0x231C3E4,
        "accountClickSymbol": "Axlebolt.Standoff.Main.Account.AccountManager$$<Init>b__14_4",
        "accountManagerOffset": 0x20,
        "ticketOffset": 0xB0,
        "endpointConfigOffset": 0x20,
        "dnsOffset": 0x10,
        "ipOffset": 0x18,
        "portSelectOffset": 0x28,
        "portBOffset": 0x24,
        "boltSetIp": 0x2E064A0,
        "obbReadyCheck": 0x251DEDC,
        "obbReadyPathOffset": 0x50,
        "obbReadyNameOffset": 0x58,
    },
}

# Some builds obfuscate property accessor names. Values below were resolved by
# disassembling the candidate methods (they read the class static field at
# offset 8, i.e. the Instance backing field) - see analysis/03-requirements...
OVERRIDES = {
    "0.15.6": {"boltManagerInstance": 0x1F9F604},
    # 0.10.11 has no BoltPlayerApi; BoltApi owns Instance, Dns, Ip and _ticket.
    "0.10.11": {
        "boltPlayerApiInstance": 0x1698690,
        "unityFrameAddr": 0x149D878,
        "staticDummyThis": True,
    },
}


def parse_class_fields(dump, class_name):
    """Return {field_name: offset} for the first block of class_name."""
    lines = open(dump, encoding="utf-8", errors="ignore").read().splitlines()
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        m = re.match(
            r"^(?:public|internal|private|protected)?\s*(?:sealed |abstract |static )*(?:class|struct)\s+"
            + re.escape(class_name)
            + r"\b",
            line,
        )
        if m and i + 1 < n and lines[i + 1].strip() == "{":
            fields = {}
            depth = 0
            k = i + 1
            while k < n:
                depth += lines[k].count("{") - lines[k].count("}")
                fm = re.match(
                    r"^\tprivate (.+?) (\S+); // 0x([0-9A-Fa-f]+)$",
                    lines[k],
                )
                if fm and not fm.group(1).startswith("static "):
                    fields[fm.group(2)] = int(fm.group(3), 16)
                k += 1
                if depth == 0:
                    return fields
        i += 1
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-dir", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--ptr-size", type=int, default=8, help="4 for 32-bit IL2CPP")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    script = json.load(open(os.path.join(args.dump_dir, "script.json")))
    by_name = {}
    for x in script["ScriptMethod"]:
        by_name.setdefault(x["Name"], x["Address"])

    cfg = {
        "version": args.version,
        "ptrSize": args.ptr_size,
        "bots": args.version in BOTS_VERSIONS,
    }
    if args.version in FULL_CFGS:
        cfg.update(FULL_CFGS[args.version])
        text = json.dumps(cfg, indent=2)
        if args.out:
            open(args.out, "w").write(text + "\n")
        print(text)
        return
    overrides = OVERRIDES.get(args.version, {})
    for key, name in SYMBOLS.items():
        if key in overrides:
            cfg[key] = overrides[key]
        elif name not in by_name:
            raise SystemExit(f"missing symbol {name}")
        else:
            cfg[key] = by_name[name]

    # AccountManager click lambda: <Init>b__N_M, signature (self, int, method).
    candidates = sorted(
        (n, a)
        for n, a in by_name.items()
        if re.match(
            r"Axlebolt\.Standoff\.Main\.Account\.AccountManager\$\$<Init>b__\d+_\d+$", n
        )
    )
    if not candidates:
        raise SystemExit("no AccountManager.<Init>b__ lambda found")
    cfg["accountClick"] = candidates[0][1]
    cfg["accountClickSymbol"] = candidates[0][0]
    if len(candidates) > 1:
        print("warning: multiple AccountManager lambdas:", candidates)

    api = parse_class_fields(os.path.join(args.dump_dir, "dump.cs"), "BoltApi")
    mgr = parse_class_fields(os.path.join(args.dump_dir, "dump.cs"), "BoltManager")
    player = parse_class_fields(
        os.path.join(args.dump_dir, "dump.cs"), "BoltPlayerApi"
    ) or parse_class_fields(os.path.join(args.dump_dir, "dump.cs"), "BoltApi")
    cfg["ipOffset"] = api.get("<Ip>k__BackingField")
    cfg["dnsOffset"] = api.get("<Dns>k__BackingField")
    cfg["accountManagerOffset"] = mgr.get("_accountManager")
    cfg["ticketOffset"] = player.get("_ticket")
    for k in ("ipOffset", "dnsOffset", "accountManagerOffset", "ticketOffset"):
        if cfg[k] is None:
            raise SystemExit(f"missing field for {k}")

    text = json.dumps(cfg, indent=2)
    if args.out:
        open(args.out, "w").write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
