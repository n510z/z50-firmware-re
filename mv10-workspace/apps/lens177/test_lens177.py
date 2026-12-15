# SPDX-License-Identifier: GPL-3.0-or-later
"""Execute the actual NKA in the project's Unicorn loader fixture."""
import struct
import sys
import unittest
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
from build import ROOT, build
from decode import decode
sys.path.insert(0, str(ROOT / 'emulator/emulator'))
import test_apps_s140 as fx
from boot_z50 import resolve_image


class Machine(fx.Machine):
    def __init__(self, data, short=False):
        super().__init__(data)
        self.card, self.writes, self.short = {}, [], short
        code = Path(resolve_image('stock')[0]).read_bytes()
        for page in [0x1008d000, 0x1008e000, 0xc18dd000, 0xc18fa000, 0xc2387000,
                     0xc18c0000, 0xc182c000, 0xc237f000, 0xc18db000, 0xc286b000, 0xc2188000]:
            self.u.mem_map(page, 4096)
            if page < 0x20000000:
                self.u.mem_write(page, code[page-0x10020000:page-0x10020000+4096])
            self.u.hook_add(UC_HOOK_MEM_WRITE, lambda u,a,p,s,v,d: self.writes.append(p),
                            begin=page, end=page+4095)
        self.u.mem_write(0xc18c05f9, b'\x05')
        self.u.mem_write(0xc18c0658, b'\x03')
        self.u.mem_write(0xc286b340, bytes.fromhex('550f009c'))
        self.u.mem_write(0xc286b380, bytes.fromhex('550f0000'))
        self.u.mem_write(0xc286b700, b'\x55'+bytes(256)+b'\xab')
        self.u.mem_write(0xc2188c80, b'\x55'+bytes(40)+b'\xab')

        self.set_live(True)
        self.corrupt = False

    def set_live(self, enabled):
        for off, value in [(0x110, int(enabled)), (0x200, 0x300004), (0x204, 404 << 16 | 720)]:
            self.u.mem_write(fx.LCD + off, struct.pack('<I', value))

    def service(self, u, address, size, name):
        r = [u.reg_read(UC_ARM_REG_R0+i) for i in range(4)]
        if name == 'open' and r[1] == 0x301:
            ptr, = struct.unpack('<I', u.mem_read(r[0], 4))
            path = bytes(u.mem_read(ptr, 32)).split(b'\0')[0].decode()
            self.position[r[0]] = [path, 0]
        elif name == 'write':
            path, _ = next(iter(self.position.values()))
            n = r[2] - int(self.short)
            self.card[path] = bytes(u.mem_read(r[1], n))
            self.files[path] = self.card[path] if not self.corrupt else bytes(n)
            u.mem_write(r[3], struct.pack('<I', n))
        else:
            return super().service(u, address, size, name)
        u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))


class TestApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build()

    def test_snapshot(self):
        m = Machine(self.data)
        self.assertEqual(m.run(), 0)
        self.assertEqual(m.waits, [300]+[60]*71+[250]*20)
        self.assertEqual(m.osd(), m.camera_picture)
        self.assertEqual(list(m.live), [m.base])
        self.assertEqual(list(m.card), [r'A:\LENS177.BIN'])
        raw = m.card[r'A:\LENS177.BIN']
        result = decode(raw)
        self.assertEqual(result['available'], {'16a':64, '20b':64, 'history':64})
        self.assertEqual(result['states'], {5:64})
        self.assertEqual(result['ready'], {3:64})
        self.assertEqual(m.writes, [])
        self.assertEqual(m.svc, [])
        self.assertEqual(m.position, {})
        with self.assertRaises(ValueError):
            decode(raw[:-1]+bytes([raw[-1]^1]))

    def test_wrong_firmware(self):
        m = Machine(self.data)
        m.u.mem_write(0x1008da02, b'\0')
        self.assertEqual(m.run(), -2)
        self.assertFalse(m.card)

    def test_menu_and_interruption(self):
        m = Machine(self.data)
        m.set_live(False)
        seen = []
        def scenario(machine, n):
            if n == 2:
                seen.append(machine.osd() != machine.camera_picture)
            if n == 8:
                machine.set_live(True)
            if n == 21:
                machine.u.mem_write(fx.ALPHA, bytes([255]) * (720*480))
            if n == 26:
                machine.u.mem_write(fx.ALPHA, machine.camera_picture[1])
                machine.u.mem_write(0xc18c05f9, bytes([12]))
            if machine.waits[-1] == 250:
                seen.append(machine.osd() != machine.camera_picture)
        m.on_wait = scenario
        self.assertEqual(m.run(), 0)
        self.assertEqual(seen, [True]*21)
        self.assertEqual(m.waits.count(60), 96)
        self.assertEqual(decode(next(iter(m.card.values())))['states'], {12:64})

    def test_timeout(self):
        m = Machine(self.data)
        m.set_live(False)
        self.assertEqual(m.run(), -5)
        self.assertFalse(m.card)
        self.assertEqual(m.osd(), m.camera_picture)

    def test_cancel_after_overlay(self):
        m = Machine(self.data)
        m.on_wait = lambda m,n: m.u.mem_write(fx.STATE+4,bytes([1])) if n==11 else None
        self.assertEqual(m.run(), -3)
        self.assertEqual(m.osd(), m.camera_picture)
        self.assertFalse(m.card)

    def test_failed_verification(self):
        m = Machine(self.data)
        m.corrupt = True
        self.assertEqual(m.run(), -6)
        self.assertFalse(m.position)

    def test_cancel(self):
        m = Machine(self.data)
        m.on_wait = lambda m,n: m.u.mem_write(fx.STATE+4,b'\1')
        self.assertEqual(m.run(), -3)
        self.assertFalse(m.card)

    def test_short_write(self):
        m = Machine(self.data, short=True)
        self.assertEqual(m.run(), -4)
        self.assertEqual(m.waits[0], 300)  # initial menu handoff
        self.assertEqual(m.waits[1:].count(300), 3)
        with self.assertRaises(ValueError):
            decode(next(iter(m.card.values())))


if __name__ == '__main__':
    unittest.main(verbosity=2)
