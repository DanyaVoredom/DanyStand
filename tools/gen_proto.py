#!/usr/bin/env python3
"""Generate .proto files and RPC catalog from Il2CppDumper dump.cs of Standoff 2 0.11.0.

Parses:
  - protobuf message classes (IMessage<T>) in Axlebolt.*.Protobuf namespaces
  - enums
  - RPC service classes ([RpcServiceAttribute] : RpcService) and [RpcAttribute] methods

Wire tags are recovered from each message's WriteTo function in libil2cpp.so
(WriteRawTag call sites: mov wN, #tag followed by bl). Falls back to field order
when the tag cannot be decoded.
"""

import argparse, json, os, re, struct, sys
from collections import OrderedDict, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from capstone.arm64 import ARM64_OP_IMM, ARM64_OP_REG, ARM64_OP_MEM

DUMP = "/root/projects/DanyStand/analysis/dump-0.11.0/dump.cs"
ELF = "/root/projects/DanyStand/artifacts/apk-0.11.0/lib/arm64-v8a/libil2cpp.so"
OUTDIR = "/root/projects/DanyStand/server/proto"
CATALOG = "/root/projects/DanyStand/analysis/rpc-catalog.json"

PKG_MAP = {
    "Axlebolt.RpcSupport.Protobuf": "axlebolt.rpc",
    "Axlebolt.Bolt.Protobuf": "axlebolt.bolt",
}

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


def parse_dump(path):
    lines = open(path, encoding="utf-8", errors="ignore").read().splitlines()
    ns = ""
    classes = OrderedDict()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = re.match(r"^// Namespace: ?(.*)$", line)
        if m:
            ns = m.group(1).strip()
            i += 1
            continue
        # class / enum header (non-nested, starts at col 0)
        m = re.match(
            r"^(?:public|internal|private|protected)?\s*(?:sealed |abstract |static )*(class|enum|struct|interface)\s+([^\s:]+)\s*(?::\s*([^{]+))?",
            line,
        )
        if m and i + 1 < n and lines[i + 1].strip() == "{":
            kind, name, bases = m.group(1), m.group(2), (m.group(3) or "").strip()
            attrs = []
            j = i - 1
            while j >= 0 and lines[j].startswith("["):
                attrs.insert(0, lines[j])
                j -= 1
            depth = 0
            k = i + 1
            while k < n:
                depth += lines[k].count("{") - lines[k].count("}")
                if depth == 0:
                    break
                k += 1
            block = lines[i : k + 1]
            classes[(ns, name)] = {
                "kind": kind,
                "name": name,
                "ns": ns,
                "bases": bases,
                "block": block,
                "attrs": attrs,
                "line": i + 1,
            }
            i = k + 1
            continue
        i += 1
    return classes


def parse_enum(cls):
    vals = []
    for ln in cls["block"]:
        m = re.match(r"^\tpublic const \w+ (\w+) = (-?\d+);", ln)
        if m:
            vals.append((m.group(1), int(m.group(2))))
    return vals


def parse_message(cls):
    """Return dict with fields list (offset, cs_type, name), nested map/repeated info, methods {name: rva}."""
    fields = []
    method_rvas = {}
    pending_rva = None
    for ln in cls["block"]:
        m = re.match(r"^\t// RVA: (0x[0-9A-Fa-f]+)", ln)
        if m:
            pending_rva = int(m.group(1), 16)
            continue
        m = re.match(
            r"^\t(?:public|private|internal|protected) (?:static |readonly |const )*(.+?) (\w+)(?: = [^;]+)?; // 0x([0-9A-Fa-f]+)",
            ln,
        )
        if m:
            cstype, name, off = m.group(1).strip(), m.group(2), int(m.group(3), 16)
            if (
                "const int " in ln
                or name.endswith("FieldNumber")
                or name.startswith("_")
            ):
                continue
            fields.append({"type": cstype, "name": name, "offset": off})
            pending_rva = None
            continue
        m = re.match(
            r"^\t(?:public|private|internal|protected) (?:static |virtual |override |sealed )*(.+?) (\w+)\((.*)\) \{ \}",
            ln,
        )
        if m:
            rname = m.group(2)
            if pending_rva is not None:
                method_rvas[rname] = pending_rva
            pending_rva = None
            continue
        if re.match(r"^\t(?:public|private|internal|protected) ", ln):
            # reset for properties etc.
            if "{ get" in ln or "static " in ln:
                pending_rva = None
    return fields, method_rvas


class Elf:
    def __init__(self, path):
        self.data = open(path, "rb").read()
        e_phoff = struct.unpack_from("<Q", self.data, 0x20)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", self.data, 0x36)
        self.segs = []
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type = struct.unpack_from("<I", self.data, off)[0]
            if p_type != 1:
                continue
            p_offset, p_vaddr, p_paddr, p_filesz, p_memsz = struct.unpack_from(
                "<QQQQQ", self.data, off + 8
            )
            self.segs.append((p_vaddr, p_offset, p_filesz))

    def read(self, va, size):
        for vaddr, off, filesz in self.segs:
            if vaddr <= va < vaddr + filesz:
                start = off + (va - vaddr)
                return self.data[start : start + size]
        return None


def attr_string(elf, rva):
    """Resolve the string argument of a custom attribute generator at RVA.

    Generators look like: adrp x0, page; add x0, x0, #off; bl string_new_wrapper(0xc2ca40);
    then tail-call the attribute ctor with the resulting string.
    """
    if not rva:
        return None
    code = elf.read(rva, 0x80)
    if not code:
        return None
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    regs = {}
    candidates = []

    def read_cstr(va):
        b = elf.read(va, 128)
        if not b:
            return None
        s = b.split(b"\0")[0]
        if len(s) >= 1 and all(32 <= c < 127 for c in s):
            return s.decode("ascii", "replace")
        return None

    for ins in md.disasm(code, rva):
        if ins.mnemonic == "adrp" and len(ins.operands) == 2:
            op0, op1 = ins.operands
            if op0.type == ARM64_OP_REG and op1.type == ARM64_OP_IMM:
                regs[ins.reg_name(op0.reg)] = op1.imm
        elif ins.mnemonic == "add" and len(ins.operands) == 3:
            op0, op1, op2 = ins.operands
            if (
                op0.type == ARM64_OP_REG
                and op1.type == ARM64_OP_REG
                and op2.type == ARM64_OP_IMM
            ):
                src = ins.reg_name(op1.reg)
                if src in regs:
                    regs[ins.reg_name(op0.reg)] = regs[src] + op2.imm
        elif ins.mnemonic == "bl" and len(ins.operands) == 1:
            target = ins.operands[0].imm if ins.operands[0].type == ARM64_OP_IMM else 0
            if target == 0xC2CA40:
                s = read_cstr(regs.get("x0", -1))
                if s is not None:
                    return s
            for v in list(regs.values()):
                s = read_cstr(v)
                if s and len(s) < 80:
                    candidates.append(s)
    return candidates[0] if candidates else None


def decode_tags(elf, rva):
    """Decode field tags from a Google.Protobuf WriteTo by scanning for WriteRawTag call pattern.

    Returns list of (tag, field_offset) in write order. tag = field_number << 3 | wire_type.
    """
    code = elf.read(rva, 0x2000)
    if not code:
        return []
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    insns = list(md.disasm(code, rva))
    # WriteTo emits fields in tag order: pattern `mov w1, #tag ; ... ; bl WriteRawTag`.
    tags = []
    cand = None
    for idx, ins in enumerate(insns):
        mn = ins.mnemonic
        if mn in ("mov", "movz", "orr") and len(ins.operands) == 2:
            op0, op1 = ins.operands
            if (
                op0.type == ARM64_OP_REG
                and ins.reg_name(op0.reg) == "w1"
                and op1.type == ARM64_OP_IMM
            ):
                val = op1.imm & 0xFFFFFFFF
                if (
                    val >= 0x08
                    and (val & 7) in (0, 1, 2, 5)
                    and (val >> 3) >= 1
                    and val < 0x4000
                ):
                    cand = val
                    continue
                cand = None
        if mn == "bl" and cand is not None:
            tags.append(cand)
            cand = None
        elif mn == "ret" and cand is None and idx > 8:
            break
    out = []
    for t in tags:
        if not out or out[-1] != t:
            out.append(t)
    return [{"tag": t, "field_no": t >> 3, "wire": t & 7, "off": None} for t in out]


def cs_type_to_proto(t, messages, enums, current_pkg, current_name):
    """Return (proto_type, label, imports:set). label in {'', 'repeated', 'map'}; for map type is 'map<k,v>'."""
    t = t.strip()
    m = re.match(r"^RepeatedField<(.+)>$", t)
    if m:
        pt, _, _ = cs_type_to_proto(
            m.group(1), messages, enums, current_pkg, current_name
        )
        return pt, "repeated", set()
    m = re.match(r"^MapField<(.+),\s*(.+)>$", t)
    if m:
        kt, _, _ = cs_type_to_proto(
            m.group(1), messages, enums, current_pkg, current_name
        )
        vt, _, _ = cs_type_to_proto(
            m.group(2), messages, enums, current_pkg, current_name
        )
        return f"map<{kt}, {vt}>", "map", set()
    if t in SCALARS:
        return SCALARS[t], "", set()
    if t in (
        "int",
        "long",
        "uint",
        "ulong",
        "float",
        "double",
        "bool",
        "string",
        "byte",
    ):
        return SCALARS[t], "", set()
    # message or enum in known namespaces (search all packages)
    for (pkg, nm), kind in TYPE_INDEX.items():
        if nm == t:
            if pkg == current_pkg:
                return t, "", set()
            return f"{pkg}.{t}", "", {pkg}
    return t, "", set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", default=DUMP)
    ap.add_argument("--elf", default=ELF)
    ap.add_argument("--out", default=OUTDIR)
    ap.add_argument("--catalog", default=CATALOG)
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    classes = parse_dump(args.dump)
    elf = Elf(args.elf)

    # build type index for messages/enums in our proto packages -> kind
    global TYPE_INDEX
    TYPE_INDEX = {}
    proto_msgs = OrderedDict()  # (pkg, name) -> cls
    proto_enums = OrderedDict()  # (pkg, name) -> cls
    services = OrderedDict()
    for (ns, name), c in classes.items():
        if ns in PKG_MAP:
            if c["kind"] == "enum":
                proto_enums[(PKG_MAP[ns], name)] = c
                TYPE_INDEX[(PKG_MAP[ns], name)] = "enum"
            elif c["kind"] == "class" and "IMessage<" in c["bases"]:
                proto_msgs[(PKG_MAP[ns], name)] = c
                TYPE_INDEX[(PKG_MAP[ns], name)] = "message"
        if (
            c["kind"] == "class"
            and "RpcService" in c["bases"]
            and name.endswith("RemoteService")
        ):
            services[name] = c

    # Parse messages
    parsed = OrderedDict()
    for (pkg, name), c in proto_msgs.items():
        fields, mrvas = parse_message(c)
        write_rva = mrvas.get("WriteTo")
        tags = decode_tags(elf, write_rva) if write_rva else []
        # Match tags with fields sorted by struct offset (declaration order == tag order).
        fields_sorted = sorted(fields, key=lambda x: x["offset"])
        tag_nos = [t["field_no"] for t in tags]
        if len(tag_nos) == len(fields_sorted) and len(set(tag_nos)) == len(tag_nos):
            tag_map = {fld["offset"]: tag for fld, tag in zip(fields_sorted, tag_nos)}
        else:
            # Repeated/map fields are serialized via WriteMap/WriteRepeatedMessage and are not
            # visible as inline WriteRawTag patterns. Generated proto tags are sequential from 1.
            tag_map = {fld["offset"]: i + 1 for i, fld in enumerate(fields_sorted)}
            if args.debug:
                print(
                    f"INFO sequential tags {pkg}.{name}: fields={len(fields_sorted)} decoded={tag_nos}",
                    file=sys.stderr,
                )
        off2tag = tag_map
        parsed[(pkg, name)] = {
            "fields": fields,
            "off2tag": off2tag,
            "tags_decoded": tags,
            "write_rva": write_rva,
            "tags_sequential": tag_map is not None
            and all(
                tag_map.get(f["offset"]) == i + 1 for i, f in enumerate(fields_sorted)
            ),
        }

    # assign field info
    pkg_fields = defaultdict(list)
    for (pkg, name), info in parsed.items():
        flds = []
        used_tags = set()
        for i, f in enumerate(info["fields"]):
            tag = info["off2tag"].get(f["offset"])
            if tag is None:
                # fallback: sequential by declaration order skipping used
                cand = i + 1
                while cand in used_tags:
                    cand += 1
                tag = cand
            if tag in used_tags:
                # duplicate tag from bad decode: fallback
                cand = 1
                while cand in used_tags:
                    cand += 1
                tag = cand
            used_tags.add(tag)
            fname = f["name"]
            if fname.endswith("_"):
                fname = fname[:-1]
            flds.append(
                {"tag": tag, "cs_type": f["type"], "name": fname, "offset": f["offset"]}
            )
        flds.sort(key=lambda x: x["tag"])
        info["proto_fields"] = flds
        pkg_fields[pkg].append((name, info))

    os.makedirs(args.out, exist_ok=True)
    # Emit proto files: one per C# namespace modeled as one package file per source group
    for pkg in ("axlebolt.rpc", "axlebolt.bolt"):
        out = []
        out.append('syntax = "proto3";')
        out.append(f"package {pkg};")
        out.append("")
        # imports
        imports = set()
        body = []
        # enums
        for (p, nm), c in proto_enums.items():
            if p != pkg:
                continue
            vals = parse_enum(c)
            if not vals:
                continue
            body.append(f"enum {nm} {{")
            emitted = set()
            for vn, vv in vals:
                pv = f"{nm}_{vn}"
                if pv in emitted:
                    continue
                emitted.add(pv)
                body.append(f"  {pv} = {vv};")
            body.append("}")
            body.append("")
        # messages
        for (p, nm), info in parsed.items():
            if p != pkg:
                continue
            body.append(f"message {nm} {{")
            seen_names = set()
            for f in info["proto_fields"]:
                pt, label, imps = cs_type_to_proto(
                    f["cs_type"], parsed, proto_enums, pkg, nm
                )
                imports |= imps
                if label == "repeated":
                    body.append(f"  repeated {pt} {f['name']} = {f['tag']};")
                elif label == "map":
                    body.append(f"  {pt} {f['name']} = {f['tag']};")
                else:
                    body.append(f"  {pt} {f['name']} = {f['tag']};")
            body.append("}")
            body.append("")
        for imp in sorted(imports):
            out.append(f'import "{imp.replace(".", "_")}.proto";')
        if imports:
            out.append("")
        out.extend(body)
        fname = pkg.replace(".", "_") + ".proto"
        with open(os.path.join(args.out, fname), "w") as fh:
            fh.write("\n".join(out) + "\n")
        print(f"wrote {fname}: {len(body)} lines")

    # RPC catalog
    catalog = []
    for sname, c in services.items():
        lines = c["block"]
        cur_rpc_rva = None
        wire_service = None
        for a in c.get("attrs", []):
            am = re.match(r"^\[RpcServiceAttribute\].*RVA: (0x[0-9A-Fa-f]+)", a)
            if am:
                wire_service = attr_string(elf, int(am.group(1), 16))
        pending_rva = None
        for idx, ln in enumerate(lines):
            am = re.match(r"^\t\[RpcAttribute\].*RVA: (0x[0-9A-Fa-f]+)", ln)
            if am:
                cur_rpc_rva = int(am.group(1), 16)
                continue
            m = re.match(r"^\t// RVA: (0x[0-9A-Fa-f]+)", ln)
            if m:
                pending_rva = int(m.group(1), 16)
                continue
            m = re.match(r"^\tpublic (.+?) (\w+)\((.*)\) \{ \}", ln)
            if m and cur_rpc_rva is not None:
                ret, mname, params = m.group(1), m.group(2), m.group(3)
                plist = []
                if params.strip():
                    for p in params.split(","):
                        p = p.strip()
                        if p == "CancellationToken ct":
                            continue
                        pm = re.match(r"^(.+?) (\w+)$", p)
                        if pm:
                            plist.append({"type": pm.group(1), "name": pm.group(2)})
                        else:
                            plist.append({"type": p, "name": ""})
                catalog.append(
                    {
                        "service": sname,
                        "wire_service": wire_service or sname,
                        "method": mname,
                        "wire_method": attr_string(elf, cur_rpc_rva),
                        "return": ret,
                        "params": plist,
                        "rva": pending_rva,
                    }
                )
                cur_rpc_rva = None
        # reset at end
    with open(args.catalog, "w") as fh:
        json.dump(catalog, fh, indent=1)
    print(f"wrote catalog: {len(services)} services, {len(catalog)} methods")

    # write raw message json for later use
    raw = {}
    for (p, nm), info in parsed.items():
        raw[f"{p}.{nm}"] = {
            "write_rva": hex(info["write_rva"] or 0),
            "tags": [
                {
                    "field_no": t["field_no"],
                    "wire": t["wire"],
                    "off": (hex(t["off"]) if t["off"] is not None else None),
                }
                for t in info["tags_decoded"]
            ],
            "fields": [
                {
                    "tag": f["tag"],
                    "name": f["name"],
                    "cs_type": f["cs_type"],
                    "offset": hex(f["offset"]),
                }
                for f in info["proto_fields"]
            ],
        }
    with open("/root/projects/DanyStand/analysis/proto-raw.json", "w") as fh:
        json.dump(raw, fh, indent=1)


if __name__ == "__main__":
    main()
