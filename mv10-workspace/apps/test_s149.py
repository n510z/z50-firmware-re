"""Unicorn bench for S149-MEM (apps/fwpatch/build_s149.py). Runs the real entry of 0x101272AA up to 0x101272B4 in
the S148 image and in the S149 image and compares the whole register file and the stack.

  1  build() is deterministic; the body differs from S148 only inside the declared edits
  2  count 60 + 4K slot (byte [r0] == 2)  -> r1 = RING, everything else identical to S148
  3  count 60 + other slot (byte 0, 1)    -> identical to S148
  4  count 18 + 4K slot                   -> identical to S148
  5  the RING word changed in memory      -> r1 follows it (live tuning)
  6  mode-3 layout: pools sorted, no overlap, 0x1B inside the old 0x2D range, ring fits

Usage: python -B test_s149.py
"""
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE / 'fwpatch'))
import build_s149 as s

REGS = [UC_ARM_REG_R0 + i for i in range(13)] + [UC_ARM_REG_SP, UC_ARM_REG_LR]
DESC, STACK = 0xC9400000, 0xC7800000
checks = []


def check(name, ok):
    checks.append((name, ok))
    print(('ok   ' if ok else 'FAIL ') + name)


def run(image, mode_byte, count, ring=None):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    size = (len(image) + 0xFFFF) & ~0xFFFF
    mu.mem_map(s.BASE, size)
    mu.mem_write(s.BASE, image)
    mu.mem_map(DESC, 0x1000)
    mu.mem_map(STACK - 0x10000, 0x10000)
    mu.mem_write(DESC, bytes([mode_byte, 2, 0, 0]))
    if ring is not None:
        mu.mem_write(ring[0], struct.pack('<I', ring[1]))
    for i, r in enumerate(REGS[:13]):
        mu.reg_write(r, 0x1000 + i)
    mu.reg_write(UC_ARM_REG_R0, DESC)
    mu.reg_write(UC_ARM_REG_R1, count)
    mu.reg_write(UC_ARM_REG_SP, STACK - 0x100)
    mu.reg_write(UC_ARM_REG_LR, 0x10100001)
    mu.emu_start(s.HOOK | 1, s.HOOK_RET, count=200)
    state = [mu.reg_read(r) for r in REGS] + [mu.reg_read(UC_ARM_REG_PC)]
    return state, bytes(mu.mem_read(STACK - 0x140, 0x40))


def main():
    src = s.SOURCE.read_bytes()
    image, report = s.build(src)
    image2, _ = s.build(src)
    spans = [(int(e['address'], 16) - s.BASE, len(e['new']) // 2) for e in report['edits']]
    inside = lambda i: any(a <= i < a + n for a, n in spans)
    diff = [i for i, (x, y) in enumerate(zip(src[:-2], image)) if x != y]
    check('1 deterministic build, body differs only inside the declared edits',
          image == image2 and diff and all(inside(i) for i in diff))
    ring_at = int(report['layout']['ring_word'], 16)

    def same(mode, count):
        a, sa = run(src, mode, count)
        b, sb = run(image, mode, count)
        a[12] = b[12] = 0                              # r12 is the trampoline's scratch (free at a call boundary)
        return a, b, sa, sb

    a, b, sa, sb = same(2, 60)
    want = list(a)
    want[1] = s.RING
    check(f'2 count 60 + 4K slot -> r1 = {s.RING}, rest identical', b == want and a[15] == s.HOOK_RET and sa == sb)
    for mode in (0, 1):
        a, b, sa, sb = same(mode, 60)
        check(f'3 count 60 + slot byte {mode} -> identical', a == b and sa == sb)
    a, b, sa, sb = same(2, 18)
    check('4 count 18 + 4K slot -> identical', a == b and sa == sb)
    b, _ = run(image, 2, 60, ring=(ring_at, 36))
    check('5 RING word changed in memory -> r1 follows', b[1] == 36)

    word = lambda adr: struct.unpack_from('<I', image, adr - s.BASE)[0]
    rows = sorted((base, base + size, pid) for pid, (_, size, _, _, base, _) in s.pools(image, word).items())
    overlap = [(hex(x[2]), hex(y[2])) for x, y in zip(rows, rows[1:]) if y[0] < x[1]]
    b1 = s.pools(image, word)[0x1B]
    d2 = s.pools(image, word)[0x2D]
    check('6 mode-3 layout: no overlap, 0x1B after the shortened 0x2D inside its old range, ring fits',
          not overlap and b1[4] == d2[4] + d2[1] and b1[4] + b1[1] <= s.OLD_2D[4] + s.OLD_2D[1]
          and s.RING * 0xC6CC00 <= d2[1] and d2[1] == d2[2] * d2[3] and b1[1] == 2 * b1[2])
    if overlap:
        print('   overlaps:', overlap)
    bad = [n for n, ok in checks if not ok]
    print(f'{len(checks) - len(bad)}/{len(checks)} passed')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
