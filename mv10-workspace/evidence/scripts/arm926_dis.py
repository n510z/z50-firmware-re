"""Disassemble Thumb ranges in the Z50 ARM926 blob (runtime base 0xC1000000).
Usage: python -I arm926_dis.py <eg.bin> <addr>:<bytes>[:<back>] ...
"""
import sys, capstone
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
S, E, R = 0x119ec030, 0x11c32ef0, 0xC1000000; blob = d[S - B:E - B]
t = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
for spec in sys.argv[2:]:
    p = spec.split(':'); a = int(p[0], 16); n = int(p[1], 16); back = int(p[2], 16) if len(p) > 2 else 0
    print(f'== 0x{a:08x}')
    for i in t.disasm(blob[a - R - back:a - R - back + n + back], a - back):
        print(f'  {i.address:08x}: {i.mnemonic} {i.op_str}')
