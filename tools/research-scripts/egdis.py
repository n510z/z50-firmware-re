"""Disassemble EG1630WE regions (VA=file+0x10020000)."""
import sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB

EG = Path(r"Z:/proshivka/emulator/firmware/extracted/z50-eg-stock.bin")
BASE = 0x10020000
eg = EG.read_bytes()

cs_a = Cs(CS_ARCH_ARM, CS_MODE_ARM)
cs_t = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

def dis(va, n=40, thumb=False):
    off = va - BASE
    code = eg[off:off + n*4 + 16]
    md = cs_t if thumb else cs_a
    out = []
    for ins in md.disasm(code, va):
        out.append(f"{ins.address:08x}  {ins.bytes.hex():<10} {ins.mnemonic} {ins.op_str}")
        if len(out) >= n:
            break
    return "\n".join(out)

def find_xrefs(target, align=4):
    """Find literal words == target and ADR ranges covering it."""
    import struct
    hits = []
    needle = struct.pack("<I", target)
    i = eg.find(needle)
    while i != -1:
        if i % align == 0:
            hits.append(BASE + i)
        i = eg.find(needle, i + 1)
    return hits

if __name__ == "__main__":
    va = int(sys.argv[1], 16)
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    th = len(sys.argv) > 3 and sys.argv[3] == "t"
    print(dis(va, n, th))
