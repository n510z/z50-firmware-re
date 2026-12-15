"""Bench for Z50 LIVE: runs the real S144 hook code in Unicorn with the PRM1 pages the profiles build,
and the apply/revert journal against an in-memory camera.

  1  profiles build: T1/T2 = Nikon 7/5 records, input 3780, c1 output H, read-past-input refused
  2  T2 lookup 0x10100F24(8) unarmed, plain 4K (ACT != OGT1)  -> 0x11E16680 (S144 plain record)
  3  T2 lookup unarmed, Open Gate (ACT = OGT1)                 -> 0x1136E0C8 (S144 5/3 record)
  4  T2 lookup armed c1, Open Gate and plain                   -> P+0x300, hit counter P+0x18 counts
  5  T1 lookup 0x10100EFA(8) armed c1                          -> P+0x100, hit counter P+0x14
  6  buffer branch 0x101245DA unarmed -> 6000/4000/2268; armed c1 -> 6000/4000/H, hit P+0x20
  7  apply: magic 0 first, ram/lit old values journaled, lit written through the PA alias, page, magic last
  8  apply refuses (and arms nothing, undoes words) when a word does not hold its expected stock value
  9  revert: words back, PRM1 disarmed; journal cleared; a word changed by someone else is not overwritten
"""
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import livecore as lc
import profiles as pf

BASE = 0x10020000
RET, STACK = 0xC7000000, 0xC7F00000
checks = []


def check(name, ok):
    checks.append(bool(ok))
    print(('PASS ' if ok else 'FAIL ') + name)


def machine(page=None, og=False):
    img = pf.S144.read_bytes()
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    mu.mem_map(0x10000000, 0x2000000)
    mu.mem_write(BASE, img)
    mu.mem_map(0xC0000000, 0x11000000)
    mu.mem_write(RET, b'pG')
    if og:
        mu.mem_write(0xD0395EC4, struct.pack('<I', 0x3154474F))
    if page:
        mu.mem_write(lc.P + 4, page[4:])
        mu.mem_write(lc.P, struct.pack('<I', lc.P_MAGIC))
    return mu


def run(mu, entry, r0=0, r1=0, until=RET):
    mu.reg_write(UC_ARM_REG_R0, r0); mu.reg_write(UC_ARM_REG_R1, r1)
    mu.reg_write(UC_ARM_REG_SP, STACK); mu.reg_write(UC_ARM_REG_LR, RET | 1)
    mu.emu_start(entry | 1, until, count=200000)
    return [mu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)]


w = lambda mu, a: struct.unpack('<I', bytes(mu.mem_read(a, 4)))[0]

# 1
c1 = pf.c1(2688)
t2 = pf.t2_record(out_h=2688)
try:
    pf.t2_record(out_h=2702)
    refused = False
except ValueError:
    refused = True
check('1 profiles: 7/5 records, input 3780, out 2688, read-past refused',
      struct.unpack_from('<H', t2, 0x16)[0] == 3780 and struct.unpack_from('<H', t2, 0x6C)[0] == 2688
      and t2[0x78:0x80] == bytes.fromhex('11000700ec010500') and struct.unpack_from('<H', pf.t1_record(), 0)[0] == 3780
      and refused)
page, flags = lc.prm_page(c1)

# 2, 3
r_plain = run(machine(), 0x10100F24, 8, 0)[0]
r_og = run(machine(og=True), 0x10100F24, 8, 0)[0]
check(f'2 T2 unarmed plain -> {r_plain:#x}', r_plain == 0x11E16680)
check(f'3 T2 unarmed OG -> {r_og:#x}', r_og == 0x1136E0C8)

# 4
mu = machine(page, og=True)
r1_ = run(mu, 0x10100F24, 8, 0)[0]
mu2 = machine(page, og=False)
r2_ = run(mu2, 0x10100F24, 8, 0)[0]
check(f'4 T2 armed -> {r1_:#x} / {r2_:#x}, hits {w(mu, lc.P + 0x18)}', r1_ == r2_ == lc.P + 0x300 and w(mu, lc.P + 0x18) == 1)

# 5
mu = machine(page, og=True)
r = run(mu, 0x10100EFA, 8, 0)[0]
check(f'5 T1 armed -> {r:#x}, hits {w(mu, lc.P + 0x14)}', r == lc.P + 0x100 and w(mu, lc.P + 0x14) == 1)

# 6  the stub stores stride/width into the descriptor at r4 (+2/+4) and returns the height in r0
DESC = 0xC6000000


def buffer_branch(mu):
    mu.reg_write(UC_ARM_REG_R4, DESC)
    h = run(mu, 0x101245DA, until=0x101245FA)[0]
    stride, width = struct.unpack('<2H', bytes(mu.mem_read(DESC + 2, 4)))
    return [stride, width, h]


r_stock = buffer_branch(machine(og=True))
mu = machine(page, og=True)
r_arm = buffer_branch(mu)
check(f'6 buffer branch stock {r_stock} armed {r_arm}', r_stock == [6000, 4000, 2268]
      and r_arm == [6000, 4000, 2688] and w(mu, lc.P + 0x20) == 1)


# 7..9 journal against a fake camera
class FakeCam:
    def __init__(self):
        self.mem, self.log = {}, []
        self.mem[pf.FRAME_LIT] = pf.FRAME_STOCK
        self.mem[pf.ROW5 + 4] = 2268

    def word(self, a):
        a = a - lc.ALIAS + lc.CODE_LO if lc.ALIAS <= a < lc.ALIAS + 0x700000 else a
        return self.mem.get(a, 0)

    def write(self, a, data):
        self.log.append((a, bytes(data[:8])))
        va = a - lc.ALIAS + lc.CODE_LO if lc.ALIAS <= a < lc.ALIAS + 0x700000 else a
        for i in range(0, len(data) - len(data) % 4, 4):
            self.mem[va + i] = struct.unpack_from('<I', data, i)[0]


lc.STATE = HERE / 'test-live-state.json'
lc.STATE.unlink(missing_ok=True)
fc = FakeCam()
lc.apply(fc, c1)
first, last = fc.log[0], fc.log[-1]
lit_writes = [a for a, _ in fc.log if a == lc.alias(pf.FRAME_LIT)]
check('7 apply order + alias + values', first == (lc.P, bytes(4)) and last == (lc.P, struct.pack('<I', lc.P_MAGIC))
      and lit_writes == [0xCC5247AC] and fc.mem[pf.FRAME_LIT] == 6000 * 2688 and fc.mem[pf.ROW5 + 4] == 2688
      and fc.mem[lc.P + 4] == flags == 0xB)

lc.revert(fc)
fc2 = FakeCam()
fc2.mem[pf.ROW5 + 4] = 1234                        # not stock: must refuse
try:
    lc.apply(fc2, c1)
    ok8 = False
except lc.Fail:
    ok8 = fc2.mem.get(lc.P, 0) != lc.P_MAGIC and fc2.mem[pf.FRAME_LIT] == pf.FRAME_STOCK
check('8 apply refuses on unexpected stock value, arms nothing, undoes words', ok8)

check('9a revert restores words, disarms', fc.mem[pf.FRAME_LIT] == pf.FRAME_STOCK and fc.mem[pf.ROW5 + 4] == 2268
      and fc.mem[lc.P] == 0 and lc.load_state()['applied'] is None)
lc.apply(fc, c1)
fc.mem[pf.ROW5 + 4] = 999                          # e.g. firmware rebuilt the row table
try:
    lc.revert(fc)
    ok9 = False
except lc.Fail:
    ok9 = fc.mem[pf.ROW5 + 4] == 999
check('9b revert does not overwrite a word someone else changed', ok9)
lc.STATE.unlink(missing_ok=True)

print(f'{sum(checks)}/{len(checks)} passed')
sys.exit(0 if all(checks) else 1)
