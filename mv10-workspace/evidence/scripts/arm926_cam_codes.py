"""Enumerate CAM_* command/event codes of the Z50 ARM926 BT service by executing its code->name function.
Function 0xc1091508 (Thumb) takes a code in r0 and returns a name string in r0.
Usage: python -I arm926_cam_codes.py <z50-eg-stock.bin> <out.txt> [max_code_hex]
"""
import struct, sys, collections
from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_ALL
from unicorn.arm_const import *
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
S, E, R = 0x119ec030, 0x11c32ef0, 0xC1000000
F = 0xc1091508; RET = 0xC1FFFF00
top = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x8000
mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
mu.mem_map(0xC0000000, 0x2000000, UC_PROT_ALL); mu.mem_write(R, d[S - B:E - B])
def cstr(a):
    try: b = bytes(mu.mem_read(a, 80))
    except UcError: return None
    s = b.split(b'\0')[0]
    return s.decode('latin1') if s and all(32 <= c < 127 for c in s) else None
res = {}
for code in range(0, top):
    mu.reg_write(UC_ARM_REG_R0, code); mu.reg_write(UC_ARM_REG_SP, 0xC1FF0000); mu.reg_write(UC_ARM_REG_LR, RET)
    try:
        mu.emu_start(F | 1, RET, count=400)
    except UcError:
        continue
    if mu.reg_read(UC_ARM_REG_PC) & ~1 != RET: continue
    s = cstr(mu.reg_read(UC_ARM_REG_R0))
    if s: res[code] = s
cnt = collections.Counter(res.values()); default = cnt.most_common(1)[0][0] if cnt else None
with open(sys.argv[2], 'w', encoding='utf-8') as f:
    f.write(f'# CAM_* codes from ARM926 name function 0x{F:08x} (executed), default name {default!r} omitted\n')
    for c, s in sorted(res.items()):
        if s != default: f.write(f'0x{c:04x}  {s}\n')
print(len(res), 'codes resolved,', sum(1 for s in res.values() if s != default), 'named; default', default)
