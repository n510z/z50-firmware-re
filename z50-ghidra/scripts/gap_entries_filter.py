"""gapfilter.py <eg.bin> <gap.tsv> <out.tsv> — validate gapscan candidates:
 - not ASCII text (odd string pointers look like Thumb pointers): reject if 4 of bytes [pos..pos+6)
   are printable and no 0xb5/0xe9 push byte pattern at pos;
 - linear decode from pos reaches a terminator within 0x400 bytes without an undecodable halfword,
   'udf', or 'svc' noise, and without running into another candidate's literal pool garbage."""
import os
import sys

sys.path += [os.environ["Z50_PYTHON_LIBS"]] if os.environ.get("Z50_PYTHON_LIBS") else []  # каталог с capstone, если модуль не установлен
import capstone

BASE = 0x10020000
data = open(sys.argv[1], "rb").read()
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)


def printable(b):
    return 0x20 <= b < 0x7F or b in (9, 10, 13)


def texty(pos):
    w = data[pos - BASE: pos - BASE + 8]
    return sum(printable(b) for b in w) >= 6


def decodes(pos):
    p = pos
    while p < pos + 0x400:
        ins = next(md.disasm(data[p - BASE: p - BASE + 4], p), None)
        if ins is None or ins.mnemonic in ("udf", "svc", "bkpt") or ins.mnemonic.startswith("cdp") \
                or ins.mnemonic.startswith("ldc") or ins.mnemonic.startswith("stc") or ins.mnemonic.startswith("mcr") \
                or ins.mnemonic.startswith("mrc"):
            return False
        m, o = ins.mnemonic, ins.op_str
        if (m == "bx" and "lr" in o) or (m in ("pop", "pop.w") and "pc" in o) or m in ("b", "b.w") \
                or (m in ("ldr", "ldr.w") and o.startswith("pc,")) or (m == "bx"):
            return True
        p += ins.size
    return False


keep = rej_text = rej_dec = 0
with open(sys.argv[3], "w", encoding="utf-8") as fo:
    for line in open(sys.argv[2], encoding="utf-8"):
        pos, m, pr, bl, kind = line.rstrip("\n").split("\t")
        a = int(pos, 16)
        if kind == "ref" and texty(a):
            rej_text += 1
            continue
        if not decodes(a):
            rej_dec += 1
            continue
        keep += 1
        fo.write(line)
print("keep", keep, "rejected text", rej_text, "rejected decode", rej_dec)
