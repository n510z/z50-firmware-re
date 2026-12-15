"""Bench for c2.py stage b: the real S144 code in Unicorn.
  1  frame descriptor 0x101271C4 stock, mode 2: stride 3984, plane 2176, 3840 x 2160, C at +3984*2180 (256-aligned)
  2  same with the patched code word and the armed PRM1 page of profile b: plane 2576, 3840 x 2560, C at plan c_off,
     frame end inside the new slot
  3  size accessors 0x101E6118 / 0x101E6124 (index 2) armed -> P+0x400 / P+0x404, other indexes untouched
  4  ring region arguments at 0x101272AA use the slot literal (stops at the create call 0x100E4FB8)
"""
import struct, sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import *
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import livecore as lc
import profiles as pf
import c2

BASE, RET, STACK = 0x10020000, 0xC7000000, 0xC7F00000
checks = []


def check(name, good):
    checks.append(bool(good))
    print(('PASS ' if good else 'FAIL ') + name)


def machine(page=None, plan=None):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    mu.mem_map(0x10000000, 0x2000000)
    mu.mem_write(BASE, pf.S144.read_bytes())
    mu.mem_map(0xC0000000, 0x11000000)
    mu.mem_write(RET, b'pG')
    mu.mem_write(0xD0395EC4, struct.pack('<I', 0x3154474F))
    if page:
        mu.mem_write(lc.P + 4, page[4:])
        mu.mem_write(lc.P, struct.pack('<I', lc.P_MAGIC))
    if plan:
        mu.mem_write(c2.DESC_SITE, struct.pack('<I', plan['word']))
        mu.mem_write(c2.SLOT_LIT, struct.pack('<I', plan['slot']))
    return mu


def run(mu, entry, r0=0, r1=0, until=RET):
    mu.reg_write(UC_ARM_REG_R0, r0); mu.reg_write(UC_ARM_REG_R1, r1)
    mu.reg_write(UC_ARM_REG_SP, STACK); mu.reg_write(UC_ARM_REG_LR, RET | 1)
    mu.emu_start(entry | 1, until, count=400000)
    return mu.reg_read(UC_ARM_REG_R0)


OBJ, SRC, MODE, FRAME = 0xC6000000, 0xC6000100, 0xC6000200, 0x8AF00000


def descriptor(mu):
    mu.mem_write(OBJ + 4, struct.pack('<I', SRC))
    mu.mem_write(SRC, struct.pack('<I', FRAME))
    mu.mem_write(MODE, b'\x02')
    run(mu, 0x101271C4, OBJ, MODE)
    d = bytes(mu.mem_read(OBJ, 0x68))
    h = lambda o: struct.unpack_from('<H', d, o)[0]
    y, cc = struct.unpack_from('<2I', d, 0x2C)
    return dict(stride=h(0x1E), plane=h(0x20), w=h(0x22), h=h(0x24), y=y, c=cc)


d = descriptor(machine())
check(f'1 stock descriptor {d}', (d['stride'], d['plane'], d['w'], d['h']) == (3984, 2176, 3840, 2160)
      and d['y'] == FRAME and d['c'] - d['y'] == (3984 * 2180 + 0xFF) & ~0xFF)

plan = c2.frame_plan(2560)
prof = c2.profile_b(2688, 2652, 2560, True, 0xB2C3E000)
page, flags = lc.prm_page(prof)
d = descriptor(machine(page, plan))
end = d['c'] + 3984 * (2560 // 2)
check(f"2 patched descriptor {d}, slot {plan['slot']:#x}", (d['stride'], d['plane'], d['w'], d['h']) == (3984, 2576, 3840, 2560)
      and d['c'] - d['y'] == plan['c_off'] and end - FRAME <= plan['slot'] and plan['word'] == 0x84222210
      and plan['slot'] == 0xEB4400)

mu = machine(page)
r = [run(mu, 0x101E6118, i) for i in range(3)] + [run(mu, 0x101E6124, i) for i in range(3)]
check(f'3 size accessors {[hex(x) for x in r]} flags {flags:#x}', r == [0x1136B1AC, 0x1136B1B0, lc.P + 0x400, 0x1136B1B8,
      0x1136B1BC, lc.P + 0x404] and struct.unpack('<2H', bytes(mu.mem_read(lc.P + 0x400, 4))) == (3840, 2560)
      and struct.unpack('<2I', bytes(mu.mem_read(lc.P + 0xBE0, 8))) == (3840, 2560) and flags & 4)

# 4: 0x101272AA(desc, count): pool checks are firmware calls -> hook them to "yes", stop at the region create call
mu = machine(page, plan)
mu.mem_write(MODE, b'\x02')
for stub in (0x101222E2, 0x100E4F1E, 0x10172F44):
    mu.mem_write(stub, bytes.fromhex('01207047'))             # movs r0,#1 ; bx lr
mu.mem_write(0xC261EDBC + 0x2D * 4, struct.pack('<I', FRAME))
run(mu, 0x101272AA, MODE, 40, until=0x100E4FB8)
sp = mu.reg_read(UC_ARM_REG_SP)
base, total, slot, count = struct.unpack('<4I', bytes(mu.mem_read(sp, 16)))
check(f'4 ring region args base {base:#x} total {total:#x} slot {slot:#x} count {count}',
      (base, slot, count, total) == (FRAME, 0xEB4400, 40, 40 * 0xEB4400) and total <= 0x25464000)

print(f'{sum(checks)}/{len(checks)} passed')
sys.exit(0 if all(checks) else 1)
