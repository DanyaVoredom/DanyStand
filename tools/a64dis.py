#!/usr/bin/env python3
"""Disassemble an AArch64 ELF function by RVA with method-name annotations from dump.cs."""

import argparse, json, re, struct, sys
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from capstone.arm64 import ARM64_OP_REG, ARM64_OP_IMM, ARM64_OP_MEM

DEFAULT_DUMP = "/root/projects/DanyStand/analysis/dump-0.11.0/dump.cs"


def load_elf(path):
    data = open(path, "rb").read()
    e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    segs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type = struct.unpack_from("<I", data, off)[0]
        if p_type != 1:
            continue
        p_offset, p_vaddr, p_paddr, p_filesz, p_memsz = struct.unpack_from(
            "<QQQQQ", data, off + 8
        )
        segs.append((p_vaddr, p_offset, p_filesz))
    return data, segs


def rva_to_off(segs, rva):
    for vaddr, off, filesz in segs:
        if vaddr <= rva < vaddr + filesz:
            return off + (rva - vaddr)
    return None


def load_method_map(dump_path):
    """RVA -> 'Namespace.Class.Method' from Il2CppDumper dump.cs."""
    m = {}
    cls = None
    ns = ""
    pending_rva = None
    pending_attrs = []
    try:
        lines = open(dump_path, encoding="utf-8", errors="ignore").read().splitlines()
    except OSError:
        return m
    for ln in lines:
        if ln.startswith("// Namespace:"):
            ns = ln.split(":", 1)[1].strip()
            continue
        cm = re.match(
            r"^(?:public|internal|private|protected)?\s*(?:sealed |abstract |static )*(?:class|struct|enum|interface)\s+([^\s:{]+)",
            ln,
        )
        if cm and not ln.startswith((" ", "\t")):
            cls = cm.group(1)
            continue
        if ln.startswith("\t// RVA: "):
            rm = re.match(r"\t// RVA: (?:0x)?([0-9A-Fa-f]+)", ln)
            if rm and rm.group(1) != "-1":
                pending_rva = int(rm.group(1), 16)
            continue
        if (
            pending_rva is not None
            and ln.startswith("\t")
            and "(" in ln
            and ")" in ln
            and "{" in ln
        ):
            sig = ln.strip()
            sig = re.sub(r"\s*\{\s*\}.*$", "", sig)
            name = f"{cls}.{sig}" if cls else sig
            m.setdefault(pending_rva, []).append(name)
            pending_rva = None
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("elf")
    ap.add_argument("rva", help="RVA/VA hex")
    ap.add_argument("--size", type=lambda x: int(x, 0), default=0x300)
    ap.add_argument("--dump", default=DEFAULT_DUMP)
    ap.add_argument("--no-annotate", action="store_true")
    ap.add_argument(
        "--literals",
        default="/root/projects/DanyStand/analysis/dump-0.11.0/stringliteral.json",
    )
    a = ap.parse_args()
    rva = int(a.rva, 0)
    data, segs = load_elf(a.elf)
    off = rva_to_off(segs, rva)
    if off is None:
        print("rva not in segment", hex(rva))
        sys.exit(1)
    methods = {} if a.no_annotate else load_method_map(a.dump)
    try:
        lits = {int(x["address"], 16): x["value"] for x in json.load(open(a.literals))}
    except Exception:
        lits = {}
    code = data[off : off + a.size]
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    for ins in md.disasm(code, rva):
        note = ""
        if (
            ins.mnemonic == "bl"
            and ins.operands
            and ins.operands[0].type == ARM64_OP_IMM
        ):
            tgt = ins.operands[0].imm
            if tgt in methods:
                note = "  ; " + " | ".join(methods[tgt])
        elif (
            ins.mnemonic == "b"
            and ins.operands
            and ins.operands[0].type == ARM64_OP_IMM
        ):
            tgt = ins.operands[0].imm
            if tgt in methods:
                note = "  ; tail " + " | ".join(methods[tgt])
        for op in ins.operands:
            if op.type == ARM64_OP_IMM and op.imm in lits:
                s = str(lits[op.imm])
                note += f"  ; lit={s[:60]!r}"
        print(f"{ins.address:08x}: {ins.mnemonic:<8} {ins.op_str}{note}")


if __name__ == "__main__":
    main()
