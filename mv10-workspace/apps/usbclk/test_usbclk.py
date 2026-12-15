"""USBCLK 3 (SNAKE.NKA) as compiled ARM code in Unicorn on the S140 application fixture (test_apps_s140.Machine):
loader-style placement, firmware services as fixtures, a model of the clock/reset words with their set (+0x100)
/ clear (+0x200) aliases, a stock USB power-up that happens while the trace runs (GEVNTADR, glue, PHY, bus
master pulse), and a bus master that reads 0 while one chosen bit is clear.
Covers the application logic only; what the camera does is the camera's answer."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, r'Z:\proshivka\emulator\emulator')
sys.path.insert(0, r'Z:\proshivka\emulator\tools')
import build_nka as nka  # noqa: E402
import test_apps_s140 as fx  # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR  # noqa: E402

APP = Path(__file__).resolve().parent
STOCK = {0x04281038: 0x00860b00, 0x0428103c: 0x0f070052, 0x04281040: 0xdd900900, 0x04281044: 0xb03db08a,
         0x04281048: 0x00000080, 0x0428104c: 0x300bbbbb, 0x04280024: 1, 0x04280034: 0x50000000,
         0x04280064: 0x312, 0x04280068: 0x8ff00, 0x04280074: 0xc8, 0x04280078: 0, 0x0428007c: 0xb1c1f8,
         0x04280080: 0xf0c1c0, 0x04280084: 0x11f7ffc3, 0x04280088: 0xee}
SKIP = {(0x04281040, 11), (0x04281044, 21), (0x0428103c, 1), (0x0428103c, 4), (0x0428103c, 6)}
USB = (0x04281044, 13)
UP = {0x2aa0c400: 0xc95c8c00, 0x2aa20000: 0x403, 0x2aa31080: 0x1026, 0x04282004: 0xb8d9}
PAGES = (0x04280000, 0x04281000, 0x04282000, 0x04287000, 0x0426a000, 0x04264000, 0x04251000, 0x2aa0c000,
         0x2aa10000, 0x2aa20000, 0x2aa31000, 0x2b100000, 0x2b000000)


def build():
    nka.APPS['usbclk'] = ([APP / 'usbclk.c'], 'usbclk_main', 'USBCLK')
    return nka.build_app('usbclk')[0]


class ClkMachine(fx.Machine):
    def __init__(self, app, press=None, up_wait=None, usb=USB, busy_until=None):
        super().__init__(app, on_wait=self.scenario)
        self.press, self.up_wait, self.usb, self.up = press, up_wait, usb, False
        self.busy, self.busy_until, self.thr_writes = False, busy_until, []
        self.card, self.saves, self.mmio_writes, self.toggles = {}, [], [], []
        u = self.u
        for p in PAGES:
            u.mem_map(p, 0x1000)
        for a, v in STOCK.items():
            u.mem_write(a, struct.pack('<I', v))
        u.mem_write(0x2aa20000, struct.pack('<I', 0x408))
        for p in PAGES:
            u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=p, end=p + 0xfff)
        u.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=0x2aa0c000, end=0x2aa10fff)

    def scenario(self, m, n):
        if self.busy_until is not None:
            self.busy = self.up and n < self.busy_until
        if self.up_wait and n == self.up_wait:
            self.up = True
            for a, v in UP.items():
                self.u.mem_write(a, struct.pack('<I', v))
        if self.press and n == (self.up_wait or 0) + 3:
            self.keys(self.press)

    def word(self, a):
        return struct.unpack('<I', bytes(self.u.mem_read(a, 4)))[0]

    def alive(self):
        return self.up and (self.word(self.usb[0]) >> self.usb[1]) & 1

    def on_write(self, u, access, a, size, value, data):
        self.mmio_writes.append((a, value))
        if a == 0x2aa0c108:
            self.thr_writes.append(value)
            u.mem_write(a, struct.pack('<I', value if self.alive() else 0))
            return
        if 0x04281138 <= a <= 0x0428124c and (a & 0xff) >= 0x38:
            reg = 0x04281000 | (a & 0xff)
            old = self.word(reg)
            u.mem_write(reg, struct.pack('<I', old | value if a < 0x04281200 else old & ~value))
            self.toggles.append((reg, value, a < 0x04281200))

    def on_read(self, u, access, a, size, value, data):
        alive = self.alive()
        u.mem_write(0x2aa0c16c, struct.pack('<I', 0x20300000 if alive else 0))
        u.mem_write(0x2aa10040, struct.pack('<I', 0x1e0164 if alive else 0))

    def service(self, u, address, size, name):
        r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if name == 'open' and r[1] == 0x301 and self.busy:
            u.reg_write(UC_ARM_REG_R0, 0x0439008c)
        elif name == 'open' and r[1] == 0x301:
            path = bytes(u.mem_read(struct.unpack('<I', bytes(u.mem_read(r[0], 4)))[0], 40)).split(b'\0')[0].decode()
            u.mem_write(r[0] + 8, struct.pack('<I', 0x77))
            self.position[r[0]] = [path, 0]
            u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        elif name == 'write':
            path = next(p for p, _ in self.position.values())
            self.card[path] = bytes(u.mem_read(r[1], r[2]))
            self.saves.append(self.card[path])
            u.mem_write(r[3], struct.pack('<I', r[2]))
            u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        else:
            return super().service(u, address, size, name)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))


class UsbclkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build()

    def text(self, m):
        return m.card['A:\\USBCLK.TXT'].decode()

    def test_menu_stops_the_trace_read_only(self):
        m = ClkMachine(self.app, press='menu')
        self.assertEqual(m.run(), 0x600d)
        t = self.text(m)
        self.assertIn('== BEFORE', t)
        self.assertIn('04281040: DD900900 B03DB08A 00000080 300BBBBB', t)
        self.assertIn('== TRACE END', t)
        self.assertIn('== AFTER', t)
        self.assertIn('NO BMU PULSE: bit test skipped', t)
        self.assertEqual(m.mmio_writes, [])                   # nothing written anywhere
        self.assertTrue(t.rstrip().endswith('== END'))

    def test_trace_catches_usb_up_then_bit_test(self):
        m = ClkMachine(self.app, press='ok', up_wait=40)
        self.assertEqual(m.run(), 0x600d)
        t = self.text(m)
        lines = t.splitlines()
        for a, v in UP.items():                                # every power-up change is in the trace
            self.assertTrue(any(l.startswith('C ') and f' {a:08X} ' in l and l.endswith(f'>{v:08X}') for l in lines), hex(a))
        up = [l for l in lines if l.startswith('== USB UP at ms')]
        self.assertEqual(len(up), 1)
        end = next(l for l in lines if l.startswith('== TRACE END'))
        self.assertLess(lines.index(up[0]), lines.index(end))
        after = t.split('== AFTER')[1]
        self.assertIn('2AA0C400: C95C8C00', after)
        for a, v in STOCK.items():                             # every word back to stock
            self.assertEqual(m.word(a), v, hex(a))
        self.assertEqual({w[0] for w in m.mmio_writes if 0x2aa00000 <= w[0] < 0x2ab00000}, {0x2aa0c108})   # only the probe
        self.assertEqual(m.word(0x2aa0c108), 0)
        self.assertEqual(m.thr_writes[:2], [0x10000, 0])
        self.assertIn('PROBE GTXTHRCFG was 00000000 control 00010000', t)
        tested = set()
        for i in range(0, len(m.toggles), 2):                  # each clear is followed by the same set
            (r1, v1, s1), (r2, v2, s2) = m.toggles[i], m.toggles[i + 1]
            self.assertEqual((r1, v1, s1, r2, v2, s2), (r1, v1, False, r1, v1, True))
            tested.add((r1, v1.bit_length() - 1))
        expect = {(a, b) for a, v in STOCK.items() if 0x04281038 <= a <= 0x0428104c
                  for b in range(32) if (v >> b) & 1} - SKIP
        self.assertEqual(tested, expect)
        hits = [l for l in lines if l.startswith('  HIT')]
        self.assertEqual(len(hits), 1)
        self.assertEqual(lines[lines.index(hits[0]) - 1], 'T 04281044 b13')
        self.assertTrue(any(s.decode().rstrip().endswith('T 04281044 b13') for s in m.saves))
        self.assertTrue(t.rstrip().endswith('== END'))

    def test_usb_up_without_ok_writes_nothing(self):
        m = ClkMachine(self.app, press='menu', up_wait=40)
        self.assertEqual(m.run(), 0x600d)
        t = self.text(m)
        self.assertIn('== USB UP at ms', t)
        self.assertEqual(m.mmio_writes, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)


class BusyCardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build()

    def test_log_survives_a_busy_card_and_is_saved_after_unplug(self):
        m = ClkMachine(self.app, press='ok', up_wait=40, busy_until=4000)
        self.assertEqual(m.run(), 0x600d)
        t = m.card['A:\\USBCLK.TXT'].decode()
        self.assertIn('== CARD BUSY: UNPLUG TRACE', t)
        self.assertIn('== SAVED AFTER ms', t)
        self.assertIn('== USB UP at ms', t)
        self.assertIn('T 04281044 b13', t)
        self.assertEqual(len([l for l in t.splitlines() if l.startswith('  HIT')]), 1)
        self.assertTrue(t.rstrip().endswith('== END') or 'SAVED AFTER' in t.splitlines()[-1])
