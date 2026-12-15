"""Unicorn bench for the ENCTEST 2 probe (encprobe.py): runs the emitted Thumb code itself.

Checks:
  1  ping returns 'ENC2', counts, stores CNTFRQ
  2  install with handler cell B = 0 (not recording) -> only A hooked, B untouched
  3  install again with B set -> A kept, B hooked; originals saved before the swap
  4  stub A: log (CNTPCT, off, val), tail call: original sees r0..r3, lr and sp unchanged
  5  stub B: log (CNTPCT, status, ring index), tail call with status intact
  6  CNTPCT advances between records (timestamps are real counter reads)
  7  full log: no record written past MAX, original still called
  8  uninstall restores both cells, disarms; second uninstall changes nothing
  9  uninstall leaves a cell alone that the firmware re-pointed meanwhile
"""
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import encprobe as ep

BASE, ORIG_A, ORIG_B, RET, STACK = 0xC8000000, 0xC9000000, 0xC9000100, 0xC9000200, 0xC7F00000


def main():
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    mu.mem_map(0xC1800000, 0x600000)
    mu.mem_map(0xC7E00000, 0x200000)
    mu.mem_map(BASE, 0x100000)
    mu.mem_map(0xC9000000, 0x1000)
    img, ent = ep.build(BASE)
    mu.mem_write(BASE, img)
    for a in (ORIG_A, ORIG_B, RET):
        mu.mem_write(a, b'pG')                    # bx lr
    seen = {}
    R = mu.reg_read
    regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_LR, UC_ARM_REG_SP)
    mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: seen.__setitem__('a', [R(r) for r in regs]), begin=ORIG_A, end=ORIG_A + 1)
    mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: seen.__setitem__('b', [R(r) for r in regs]), begin=ORIG_B, end=ORIG_B + 1)
    w = lambda a: struct.unpack('<I', bytes(mu.mem_read(a, 4)))[0]
    put = lambda a, v: mu.mem_write(a, struct.pack('<I', v))

    def call(entry, r0=0, r1=0, r2=0, r3=0):
        seen.clear()
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (r0, r1, r2, r3)):
            mu.reg_write(reg, v)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, RET | 1)
        mu.emu_start(entry | 1, RET, count=100000)
        return R(UC_ARM_REG_R0)

    checks = []

    def check(name, ok):
        checks.append(ok)
        print(('PASS ' if ok else 'FAIL ') + name)

    put(ep.CELL_A, ORIG_A | 1)
    put(ep.CELL_B, 0)
    put(ep.RING_IDX, 7)
    r = call(ent['ping'])
    check('1 ping', r == ep.MAGIC and w(BASE + ep.H_PINGS) == 1)

    r = call(ent['install'])
    check('2 install, B not set yet', r == 1 and w(ep.CELL_A) == ent['stub_a'] | 1 and w(ep.CELL_B) == 0
          and w(BASE + ep.H_ORIG_A) == ORIG_A | 1 and w(BASE + ep.H_ARMED) == 1)

    put(ep.CELL_B, ORIG_B | 1)
    r = call(ent['install'])
    check('3 install with B', r == 3 and w(ep.CELL_A) == ent['stub_a'] | 1 and w(ep.CELL_B) == ent['stub_b'] | 1
          and w(BASE + ep.H_ORIG_A) == ORIG_A | 1 and w(BASE + ep.H_ORIG_B) == ORIG_B | 1)

    call(ent['stub_a'], 0xC00, 0x8000, 0x1111, 0x2222)
    rec_a = struct.unpack('<4I', bytes(mu.mem_read(BASE + ep.LOG_A, 16)))
    check('4 stub A logs + tail call intact', seen.get('a') == [0xC00, 0x8000, 0x1111, 0x2222, RET | 1, STACK]
          and rec_a[2:] == (0xC00, 0x8000) and w(BASE + ep.H_NA) == 1)

    call(ent['stub_b'], 0x1000, 0x55, 0x66, 0x77)
    rec_b = struct.unpack('<4I', bytes(mu.mem_read(BASE + ep.LOG_B, 16)))
    check('5 stub B logs + tail call intact', seen.get('b') == [0x1000, 0x55, 0x66, 0x77, RET | 1, STACK]
          and rec_b[2:] == (0x1000, 7) and w(BASE + ep.H_NB) == 1)

    call(ent['stub_a'], 0xC00, 0x1000)
    rec_a2 = struct.unpack('<4I', bytes(mu.mem_read(BASE + ep.LOG_A + 16, 16)))
    t1, t2 = rec_a[0] | rec_a[1] << 32, rec_a2[0] | rec_a2[1] << 32
    check(f'6 CNTPCT advances ({t1} -> {t2})', t2 > t1)

    put(BASE + ep.H_NA, ep.MAX_A)
    call(ent['stub_a'], 0xC00, 0x8000, 1, 2)
    past = bytes(mu.mem_read(BASE + ep.LOG_A + ep.MAX_A * 16, 16))
    check('7 full log: nothing past MAX, original called', w(BASE + ep.H_NA) == ep.MAX_A
          and past == bytes(mu.mem_read(BASE + ep.LOG_B, 16)) and seen.get('a', [0])[0] == 0xC00)

    r = call(ent['uninstall'])
    r2 = call(ent['uninstall'])
    check('8 uninstall restores, second is a no-op', r == 3 and r2 == 0 and w(ep.CELL_A) == ORIG_A | 1
          and w(ep.CELL_B) == ORIG_B | 1 and w(BASE + ep.H_ARMED) == 0)

    call(ent['install'])
    put(ep.CELL_B, 0x10ABCDE1)                    # firmware re-pointed the handler meanwhile
    r = call(ent['uninstall'])
    check('9 foreign cell left alone', r == 1 and w(ep.CELL_B) == 0x10ABCDE1 and w(ep.CELL_A) == ORIG_A | 1)

    mu.mem_map(ep.MALLOC & ~0xFFF, 0x1000)
    mu.mem_write(ep.MALLOC, b'pG')
    mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: seen.__setitem__('m', [R(r) for r in regs]),
                begin=ep.MALLOC, end=ep.MALLOC + 1)
    call(ent['malloc0'], 0x123000, 0x77)
    m0 = seen.get('m')
    call(ent['malloc1'], 0x1400000, 0x77)
    m1 = seen.get('m')
    check('10 malloc wrappers: size in r0, pool in r1, tail call', m0 and m1 and m0[:2] == [0x123000, 0]
          and m1[:2] == [0x1400000, 1] and m0[4] == RET | 1 and m1[5] == STACK)

    step, ref1, ref = ep.plan_refs(2560, 0xC3B00010, 0x1000000)
    errs = 0
    for args in ((2568, 0xC3B00010, 0x1000000), (2000, 0xC3B00010, 0x2000000), (2560, 0xC3B00010, 0xE00000),
                 (2560, ep.REF_BASE + 0x100000, 0x1000000)):
        try:
            ep.plan_refs(*args)
        except ValueError:
            errs += 1
    check('11 ref plan: B + step == ref1 (32-bit), 4 KiB aligned, bad inputs refused',
          (ep.REF_BASE + step) & 0xFFFFFFFF == ref1 == 0xC3B01000 and ref == 3840 * 2560 * 3 // 2 and errs == 4)

    page = ep.prm_block(3840, 2560)
    check('12 PRM1 page: only W/H set, magic not in it', struct.unpack_from('<2I', page, 0xBE0) == (3840, 2560)
          and sum(page) == sum(struct.pack('<2I', 3840, 2560)) and page[:4] == bytes(4))

    mu.mem_write(0xC8090000, bytes(range(64)))
    put(BASE + ep.COPY_DESC, 0xC8090000); put(BASE + ep.COPY_DESC + 4, BASE + ep.LOG_A); put(BASE + ep.COPY_DESC + 8, 16)
    n = call(ent['copy'])
    check('14 copy: 16 words from any address into the probe log', n == 16
          and bytes(mu.mem_read(BASE + ep.LOG_A, 64)) == bytes(range(64)))

    rd = lambda a, n: list(struct.unpack(f'<{n}I', bytes(mu.mem_read(a, 4 * n))))
    mu.mem_write(0xC8080000, bytes(0x400))
    check('13 resident(): own image yes, empty memory / wrong base no', ep.resident(rd, BASE)
          and not ep.resident(rd, 0xC8080000) and not ep.resident(rd, BASE + 0x10))

    print(f'{sum(checks)}/{len(checks)} passed')
    return all(checks)


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
