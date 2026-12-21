#!/usr/bin/env python3
"""Find direct BL callers of methods in libil2cpp.so by RVA."""
import sys, struct, re
sys.path.insert(0, '/root/projects/DanyStand/tools')
from a64dis import load_elf, load_method_map
elf, dump = sys.argv[1], sys.argv[2]
targets = [int(x, 16) for x in sys.argv[3:]]
data, segs = load_elf(elf)
methods = load_method_map(dump)
# scan executable segments
for vaddr, off, filesz in segs:
    if not (vaddr <= 0x1000000):  # text+il2cpp
        pass
res = {t: set() for t in targets}
for vaddr, off, filesz in segs:
    seg = data[off:off+filesz]
    n = len(seg)//4
    for i in range(n):
        pos = i*4
        (w,) = struct.unpack_from('<I', seg, pos)
        if (w & 0xFC000000) == 0x94000000:
            imm = w & 0x03FFFFFF
            if imm & 0x02000000: imm -= 0x04000000
            tgt = vaddr + pos + imm*4
            if tgt in res:
                res[tgt].add(vaddr + pos)
for t in targets:
    print(f'target {t:x} ({"; ".join(methods.get(t, ["?"]))[:60]}): {len(res[t])} callers')
    for c in sorted(res[t])[:30]:
        print('  ', hex(c), ';', '; '.join(methods.get(c, []))[:120])
