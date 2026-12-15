#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unicorn test of the LUTLAB hook: the real function 0x100e271e of the stock Z50 C2.60 image, patched the way
LUTLAB patches it, with the stub taken from the built SNAKE.NKA.

Checks: the IMP table writes are the same with and without the hook (capture mode), the six tables are captured,
replacement pointers reach the table memories, the S == 0 path returns, registers and stack are preserved.
"""
import struct
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_UNMAPPED, UC_HOOK_CODE
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
IMAGE = HERE.parents[2] / 'emulator' / 'firmware' / 'extracted' / 'z50-eg-stock.bin'
NKA = HERE.parent / 'out' / 'lutlab' / 'SNAKE.NKA'
BASE = 0x10020000
TARGET = 0x100e271e
ORIGINAL = bytes.fromhex('70b50c00054638d02368')
BLOCK = 0xc5000000
STACK = 0xc6000000
SRC = 0xc7000000
HANDLE = 0xc7100000
STRUCT = 0xc7100100
RETURN = 0xc7200000
IMP = 0x20380000


def stub_from_nka():
    data = NKA.read_bytes()
    at = data.find(struct.pack('<I', 0x100e2729))
    assert at > 0 and data.find(struct.pack('<I', 0x100e2729), at + 1) < 0, 'resume literal not unique'
    start = data.rfind(b'\xff\xb4', 0, at)
    assert 0 < at - start < 0x100
    return data[start:at + 4], at - 4 - start


def machine(image, hook):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x10000000, 0x02000000)
    uc.mem_write(BASE, image[:0x01fe0000])
    for base, size in ((BLOCK, 0x10000), (STACK - 0x10000, 0x10000), (SRC, 0x10000), (HANDLE, 0x10000),
                       (RETURN, 0x1000), (IMP, 0x100000)):
        uc.mem_map(base, size)
    uc.mem_write(RETURN, b'\x00\xbf' * 8)
    if hook:
        stub, literal = stub_from_nka()
        uc.mem_write(BLOCK, struct.pack('<I', 0x5254554c))
        uc.mem_write(BLOCK + 0x40, stub)
        uc.mem_write(BLOCK + 0x40 + literal, struct.pack('<I', BLOCK))
        assert bytes(uc.mem_read(TARGET, 10)) == ORIGINAL
        uc.mem_write(TARGET, bytes.fromhex('dff804f000bf') + struct.pack('<I', (BLOCK + 0x40) | 1))
    return uc


def table(k):
    return b''.join(struct.pack('<H', (k * 1000 + i * 7) & 0xffff) for i in range(206))


def call(uc, pointers):
    writes = []
    uc.mem_write(HANDLE, struct.pack('<8I', 0, 0, 0, 0, 0, 0, 0, 0))
    if pointers is not None:
        uc.mem_write(STRUCT, struct.pack('<6I', *pointers))
    regs = {UC_ARM_REG_R4: 0x44444444, UC_ARM_REG_R5: 0x55555555, UC_ARM_REG_R6: 0x66666666,
            UC_ARM_REG_R7: 0x77777777, UC_ARM_REG_R8: 0x88888888}
    for reg, value in regs.items():
        uc.reg_write(reg, value)
    uc.reg_write(UC_ARM_REG_R0, HANDLE)
    uc.reg_write(UC_ARM_REG_R1, STRUCT if pointers is not None else 0)
    uc.reg_write(UC_ARM_REG_SP, STACK - 0x100)
    uc.reg_write(UC_ARM_REG_LR, RETURN | 1)
    h1 = uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, a, addr, size, value, d: writes.append((addr, size, value & 0xffffffff)),
                     begin=IMP, end=IMP + 0xfffff)
    bad = []
    h2 = uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, size, value, d: bad.append((addr, u.reg_read(UC_ARM_REG_PC))) or False)
    try:
        uc.emu_start(TARGET | 1, RETURN, count=2000000)
    finally:
        uc.hook_del(h1)
        uc.hook_del(h2)
    assert not bad, 'unmapped access %s' % [(hex(a), hex(p)) for a, p in bad]
    assert uc.reg_read(UC_ARM_REG_PC) == RETURN, hex(uc.reg_read(UC_ARM_REG_PC))
    assert uc.reg_read(UC_ARM_REG_SP) == STACK - 0x100
    for reg, value in regs.items():
        assert uc.reg_read(reg) == value, 'callee-saved register changed'
    return writes


def main():
    image = IMAGE.read_bytes()
    assert image[TARGET - BASE:TARGET - BASE + 10] == ORIGINAL, 'image is not stock C2.60'
    sources = [SRC + k * 0x200 for k in range(6)]

    def fill(uc):
        for k in range(6):
            uc.mem_write(sources[k], table(k))

    plain = machine(image, False)
    fill(plain)
    want = call(plain, sources)
    assert want, 'the stock function wrote nothing to the IMP block'
    bases = sorted({addr for addr, _, _ in want})
    print('stock: %d writes, 0x%08x..0x%08x' % (len(want), bases[0], bases[-1]))
    want_none = call(plain, None)
    want_part = call(plain, [sources[0], 0, 0, sources[3], 0, 0])

    hooked = machine(image, True)
    fill(hooked)
    got = call(hooked, sources)
    assert got == want, 'capture mode changed the IMP writes'
    calls, loads = struct.unpack('<2I', hooked.mem_read(BLOCK + 8, 8))
    assert (calls, loads) == (1, 1)
    assert struct.unpack('<6I', hooked.mem_read(BLOCK + 0x10, 24)) == tuple(sources)
    for k in range(6):
        assert bytes(hooked.mem_read(BLOCK + 0x140 + k * 0x1a0, 0x19c)) == table(k)[:0x19c], 'table %d not captured' % k
    assert struct.unpack('<6I', hooked.mem_read(STRUCT, 24)) == tuple(sources), 'S changed in capture mode'
    print('hook, capture: writes identical, 6 tables captured')

    assert call(hooked, None) == want_none
    assert struct.unpack('<2I', hooked.mem_read(BLOCK + 8, 8)) == (2, 1)
    print('hook, S = 0: returns, %d writes as stock' % len(want_none))

    assert call(hooked, [sources[0], 0, 0, sources[3], 0, 0]) == want_part
    assert struct.unpack('<6I', hooked.mem_read(BLOCK + 0x10, 24)) == (sources[0], 0, 0, sources[3], 0, 0)
    print('hook, two tables: writes identical')

    # replace mode: table k <- reversed words of table k, as LUTLAB's TEST REVERSE does
    replacement = []
    for k in range(6):
        words = struct.unpack('<103I', table(k)[:0x19c])
        address = BLOCK + 0xb00 + k * 0x1a0
        hooked.mem_write(address, struct.pack('<103I', *reversed(words)))
        replacement.append(address)
    hooked.mem_write(BLOCK + 0x28, struct.pack('<6I', *replacement))
    hooked.mem_write(BLOCK + 4, struct.pack('<I', 1))
    got = call(hooked, sources)
    reference = machine(image, False)
    for k in range(6):
        reference.mem_write(sources[k], bytes(hooked.mem_read(replacement[k], 0x19c)))
    want_replaced = call(reference, sources)
    assert got == want_replaced and got != want, 'replacement tables did not reach the IMP block'
    for k in range(6):
        assert bytes(hooked.mem_read(BLOCK + 0x140 + k * 0x1a0, 0x19c)) == table(k)[:0x19c], 'capture lost in replace mode'
    print('hook, replace: IMP receives the replacement tables, capture keeps the stock ones')
    print('OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
