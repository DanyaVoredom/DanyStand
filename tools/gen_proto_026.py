#!/usr/bin/env python3
"""Generate .proto and RPC catalog for Standoff 2 0.26.0 from Il2CppDumper dump.cs.

0.26.0 is heavily obfuscated: class/member names are random, but protobuf layout
is intact. Service and method wire names are readable in the
[CFFEEDECFEEDDAC("...")] / [AHHCEDCHHDBBBFD("...")] attributes, message field
numbers are declared as `public const int <name> = <n>;` before each field.
The generated proto therefore keeps obfuscated type names as identifiers and
names fields f_<number>; the catalog records the original C# types for mapping.
"""

import json
import os
import re
from collections import OrderedDict

DUMP = os.environ["DUMP"]
OUTDIR = os.environ.get("OUTDIR", "/tmp/proto026")
PROTO_NAME = os.environ.get("PROTO_NAME", "bolt_0_26_0.proto")
CATALOG = os.environ.get("CATALOG", os.path.join(OUTDIR, "catalog.json"))
PKG = os.environ.get("PKG", "v0_26_0")

SCALARS = {
    "string": "string",
    "bool": "bool",
    "int": "int32",
    "uint": "uint32",
    "long": "int64",
    "ulong": "uint64",
    "float": "float",
    "double": "double",
    "byte": "int32",
    "sbyte": "int32",
    "short": "int32",
    "ushort": "int32",
    "ByteString": "bytes",
}


def brace_delta(line):
    """Count { and } outside string literals and // comments."""
    delta = 0
    in_str = False
    esc = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "/" and line[i : i + 2] == "//":
                break
            elif ch == "{":
                delta += 1
            elif ch == "}":
                delta -= 1
        i += 1
    return delta


def parse_classes(path):
    lines = open(path, encoding="utf-8", errors="ignore").read().splitlines()
    ns = ""
    classes = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        m = re.match(r"^// Namespace: ?(.*)$", line)
        if m:
            ns = m.group(1).strip()
            i += 1
            continue
        m = re.match(
            r"^(?:public|internal|private|protected)?\s*(?:sealed |abstract |static )*"
            r"(class|enum|struct|interface)\s+([^\s:]+)",
            line,
        )
        if m and i + 1 < n and lines[i + 1].strip() == "{":
            attrs = []
            j = i - 1
            while j >= 0 and lines[j].startswith("["):
                attrs.insert(0, lines[j])
                j -= 1
            depth = 0
            k = i + 1
            while k < n:
                depth += brace_delta(lines[k])
                k += 1
                if depth == 0:
                    break
            classes.append(
                {
                    "kind": m.group(1),
                    "name": m.group(2),
                    "ns": ns,
                    "attrs": attrs,
                    "block": lines[i:k],
                }
            )
            i = k
            continue
        i += 1
    return classes


CONST_RE = re.compile(r"^\tpublic const int \w+ = (\d+);$")
FIELD_RE = re.compile(
    r"^\tprivate (static )?(readonly )?(.+?) (\w+); // 0x[0-9A-Fa-f]+$"
)
PROP_RE = re.compile(r"^\tpublic (.+?) (\S+) \{ get; set; \}$")


def parse_message(block):
    """Field numbers from consts, member types from settable properties.

    Properties are emitted in field declaration order and cover regular fields
    as well as oneof members (whose storage is a shared `object` field), so the
    n-th const pairs with the n-th `{ get; set; }` property.
    """
    numbers = [int(m.group(1)) for m in map(CONST_RE.match, block) if m]
    prop_types = [m.group(1).strip() for m in map(PROP_RE.match, block) if m]
    if numbers and len(numbers) == len(prop_types):
        return [
            {"number": n, "type": t, "name": f"p_{n}"}
            for n, t in zip(numbers, prop_types)
        ]
    fields = []
    cur = None
    for ln in block:
        m = CONST_RE.match(ln)
        if m:
            cur = int(m.group(1))
            continue
        m = FIELD_RE.match(ln)
        if not m:
            continue
        if m.group(1):  # static codec/parser
            continue
        if cur is None:
            continue
        fields.append({"number": cur, "type": m.group(3).strip(), "name": m.group(4)})
        cur = None
    return fields


METHOD_RE = re.compile(r"^\tpublic (.+?) (\w+)\((.*)\) \{ \}$")


def parse_services(classes):
    services = OrderedDict()
    for cls in classes:
        svc = None
        for a in cls["attrs"]:
            m = re.search(r'\[CFFEEDECFEEDDAC\("([^"]+)"\)\]', a)
            if m:
                svc = m.group(1)
        if not svc:
            continue
        methods = []
        wire = None
        for ln in cls["block"]:
            m = re.search(r'\[AHHCEDCHHDBBBFD\("([^"]+)"(?:,[^\]]*)?\)\]', ln)
            if m:
                wire = m.group(1)
                continue
            m = METHOD_RE.match(ln)
            if m and wire is not None:
                ret, _name, params = m.group(1).strip(), m.group(2), m.group(3)
                ret = re.sub(r"^Task<(.+)>$", r"\1", ret)
                pt = [p.strip() for p in split_args(params) if p.strip()]
                req = None
                for p in pt:
                    t = p.rsplit(" ", 1)[0].strip()
                    if t != "CancellationToken":
                        req = t
                        break
                methods.append({"name": wire, "request": req, "response": ret})
                wire = None
            elif METHOD_RE.match(ln):
                wire = None
        entry = services.setdefault(svc, {"name": svc, "classes": [], "methods": []})
        entry["classes"].append(cls["name"])
        known = {(x["name"], x["request"], x["response"]) for x in entry["methods"]}
        for x in methods:
            if (x["name"], x["request"], x["response"]) not in known:
                entry["methods"].append(x)
    return services


def split_args(s):
    depth = 0
    out = []
    cur = ""
    for ch in s:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def strip_prefix(t):
    """Drop C# namespace/alias prefix before the first generic bracket."""
    lt = t.find("<")
    head = t[:lt] if lt >= 0 else t
    head = head.split("::")[-1].split(".")[-1]
    return head + (t[lt:] if lt >= 0 else "")


def parse_type(t):
    t = strip_prefix(t.strip())
    m = re.match(r"(RepeatedField|MapField)<(.*)>$", t)
    if m:
        args = [parse_type(x) for x in split_args(m.group(2))]
        if m.group(1) == "RepeatedField":
            return {"kind": "repeated", "of": args[0]}
        return {"kind": "map", "key": args[0], "value": args[1]}
    return {"kind": "single", "name": t}


def main():
    classes = parse_classes(DUMP)
    by_name = {}
    for c in classes:
        by_name.setdefault(c["name"], []).append(c)

    def resolve(name):
        if name in by_name:
            return by_name[name][0]
        parts = name.split(".")
        for i in range(1, len(parts)):
            cand = ".".join(parts[i:])
            if cand in by_name:
                return by_name[cand][0]
        return None

    messages = OrderedDict()
    enums = OrderedDict()
    opaque = set()
    for c in classes:
        flat = c["name"].replace(".", "_")
        if c["kind"] == "enum":
            enums[flat] = c
            continue
        # Only concrete, non-generic protobuf message classes: the header's
        # base list must implement IMessage<T>.
        if c["kind"] not in ("class", "struct") or "<" in c["name"]:
            continue
        header = c["block"][0] if c["block"] else ""
        if not re.search(r":.*\bIMessage<", header):
            continue
        fields = parse_message(c["block"])
        if not fields and re.search(
            r"\{ get; set; \}", "\n".join(c["block"])
        ):
            # Codegen whose field numbers are not consts (well-known types):
            # keep the payload opaque rather than silently dropping fields.
            opaque.add(flat)
            continue
        messages[flat] = {"class": c["name"], "ns": c["ns"], "fields": fields}

    services = parse_services(classes)

    os.makedirs(OUTDIR, exist_ok=True)
    current_refs = set()

    def proto_type(t):
        if t["kind"] == "repeated":
            return "repeated " + proto_type(t["of"])
        if t["kind"] == "map":
            return "map<%s, %s>" % (proto_type(t["key"]), proto_type(t["value"]))
        name = t["name"]
        if name in SCALARS:
            return SCALARS[name]
        cls = resolve(name)
        if cls is not None:
            flat = cls["name"].replace(".", "_")
            if cls["kind"] == "enum":
                return "int32"
            if cls["kind"] in ("class", "struct") and flat not in opaque:
                current_refs.add(flat)
                return flat
        return "bytes"

    field_info = OrderedDict()
    refs = {}
    for flat, msg in messages.items():
        current_refs = set()
        infos = []
        used = {}
        for f in msg["fields"]:
            num = f["number"]
            used[num] = used.get(num, 0) + 1
            fname = f"f_{num}" if used[num] == 1 else f"f_{num}_{used[num]}"
            infos.append(
                {
                    "number": num,
                    "name": f["name"],
                    "type": f["type"],
                    "proto_name": fname,
                    "proto_type": proto_type(parse_type(f["type"])),
                }
            )
        field_info[flat] = infos
        refs[flat] = current_refs

    # Keep only messages reachable from a service method signature.
    roots = set()
    for svc in services.values():
        for m in svc["methods"]:
            for t in (m["request"], m["response"]):
                if not t:
                    continue
                cls = resolve(strip_prefix(t).split("<")[0])
                if cls is not None and cls["kind"] in ("class", "struct"):
                    roots.add(cls["name"].replace(".", "_"))
    reachable = set()
    stack = [r for r in roots if r in field_info]
    while stack:
        x = stack.pop()
        if x in reachable:
            continue
        reachable.add(x)
        stack.extend(refs.get(x, ()) - reachable)

    proto_lines = [f'syntax = "proto3";', "", f"package {PKG};", ""]
    for flat in field_info:
        if flat not in reachable:
            continue
        proto_lines.append(f"message {flat} {{")
        for f in field_info[flat]:
            proto_lines.append(
                f"  {f['proto_type']} {f['proto_name']} = {f['number']};"
            )
        proto_lines.append("}")
        proto_lines.append("")

    with open(os.path.join(OUTDIR, PROTO_NAME), "w", encoding="utf-8") as fh:
        fh.write("\n".join(proto_lines))

    catalog = {
        "version": PKG,
        "services": list(services.values()),
        "messages": {
            k: {"class": messages[k]["class"], "fields": field_info[k]}
            for k in field_info
            if k in reachable
        },
        "enums": {
            k: [
                re.match(r"^\tpublic const \S+ (\w+) = (-?\d+);", ln).groups()
                for ln in v["block"]
                if re.match(r"^\tpublic const \S+ (\w+) = (-?\d+);", ln)
            ]
            for k, v in enums.items()
        },
    }
    with open(CATALOG, "w", encoding="utf-8") as fh:
        json.dump(catalog, fh, indent=1, ensure_ascii=False)
    print(
        "classes=%d messages=%d reachable=%d opaque=%d enums=%d services=%d methods=%d"
        % (
            len(classes),
            len(messages),
            len(reachable),
            len(opaque),
            len(enums),
            len(services),
            sum(len(s["methods"]) for s in services.values()),
        )
    )


if __name__ == "__main__":
    main()
