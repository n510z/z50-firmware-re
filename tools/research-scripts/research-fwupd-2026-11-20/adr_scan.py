"""Scan DSC BootLoader (ARM) for PC-relative string references (ADR = add/sub rd, pc, #imm)
and dump resolved string targets. Boot area = 0x10000000..0x1001FFFF of the dump."""
import re
import capstone

DUMP = r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN'
data = open(DUMP, 'rb').read()
BASE = 0x10000000
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
md.detail = True

adr_targets = {}
# sweep ARM code in boot area, 4-byte aligned start offsets, window 0x200-0x20000
for off in range(0x100, 0x20000 - 4, 4):
    code = data[off:off + 4]
    ins = next(md.disasm_lite(code, BASE + off), None)
    if not ins:
        continue
    addr, size, mnem, op_str = ins
    m = re.match(r'^(add|sub)$', mnem)
    if not m:
        continue
    mo = re.match(r'^(\w+), (pc|r15), #?(0x[0-9a-f]+|\d+)$', op_str.replace('#', '#'))
    if not mo:
        continue
    rd, _, imm = mo.group(1), mo.group(2), int(mo.group(3).replace('#', ''), 0)
    target = addr + 8 + imm if mnem == 'add' else addr + 8 - imm
    adr_targets.setdefault(target, []).append(addr)

def read_cstr(off):
    end = data.find(b'\x00', off)
    if end < 0:
        return None
    s = data[off:end]
    if len(s) >= 2 and all(32 <= b < 127 for b in s):
        return s.decode()
    return None

print('=== ADR-resolved strings (boot area 0x10000000-0x1001FFFF) ===')
for target in sorted(adr_targets):
    if target < 0x10000000 or target >= 0x10040000:
        continue
    off = target - BASE
    s = read_cstr(off)
    if s and len(s) >= 2:
        refs = ', '.join(hex(a) for a in adr_targets[target])
        print(hex(target), repr(s), '<-', refs)
