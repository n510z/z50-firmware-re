"""For ref addresses in the ARM926 blob: find enclosing Thumb function (push {...,lr}), and BL/BLX callers.
Usage: python -I arm926_funcs.py <eg.bin> <addr> [addr ...] [--dis N]
"""
import struct, sys, capstone
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
S, E, R = 0x119ec030, 0x11c32ef0, 0xC1000000
blob = d[S - B:E - B]; N = len(blob)
args = sys.argv[2:]; dis = 0
if '--dis' in args: i = args.index('--dis'); dis = int(args[i+1]); args = args[:i] + args[i+2:]
thb = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
def h(o): return struct.unpack_from('<H', blob, o)[0]
def func_start(a):
    o = a - R
    for k in range(o & ~1, max(0, o - 0x2000), -2):
        x = h(k)
        if (x & 0xFF00) == 0xB500: return R + k          # push {.., lr}
        if x == 0xE92D and (h(k+2) & 0x4000): return R + k  # push.w {.., lr}
    return None
# collect all Thumb BL/BLX targets once
calls = {}
for o in range(0, N - 3, 2):
    a, b = h(o), h(o + 2)
    if (a & 0xF800) == 0xF000 and (b & 0xC000) == 0xC000:
        s = (a >> 10) & 1; j1 = (b >> 13) & 1; j2 = (b >> 11) & 1
        i1 = 1 - (j1 ^ s); i2 = 1 - (j2 ^ s)
        imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((a & 0x3FF) << 12) | ((b & 0x7FF) << 1)
        if s: imm -= 1 << 25
        pc = R + o + 4
        tgt = pc + imm if (b & 0x1000) else (pc + imm) & ~3
        calls.setdefault(tgt, []).append(R + o)
for x in args:
    a = int(x, 16); f = func_start(a)
    c = calls.get(f, [])
    print(f'ref 0x{a:08x}: func 0x{f:08x}  callers {len(c)}: {", ".join(hex(v) for v in c[:8])}')
    if dis:
        o = f - R
        for ins in thb.disasm(blob[o:o + dis * 4], f):
            print(f'   {ins.address:08x}: {ins.mnemonic} {ins.op_str}')
            if ins.address > a + 0x10 and ins.mnemonic.startswith('pop'): break
