"""REGSNAP 1 (SNAKE.NKA) as compiled ARM code in Unicorn on the S140 application fixture: every page is
saved as A:\\R<page>.BIN with the bytes the registers hold, the only register writes are the frame-flag check
(INTE bits 16/20 off, INTF W1C, INTE back), the UI tasks are suspended and resumed. Application logic only."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, r'Z:\proshivka\emulator\emulator')
sys.path.insert(0, r'Z:\proshivka\emulator\tools')
import build_nka as nka  # noqa: E402
import test_apps_s140 as fx  # noqa: E402
from unicorn import UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR  # noqa: E402

APP = Path(__file__).resolve().parent
PAGES = [0x20140000, 0x20141000, 0x20142000, 0x20143000, 0x20144000, 0x20145000, 0x20146000, 0x20147000,
         0x2014c000, 0x2014d000, 0x2014e000, 0x04250000, 0x04264000, 0x04266000, 0x0426a000, 0x0426c000,
         0x0426f000, 0x04280000, 0x04281000, 0x04282000, 0x04287000, 0x2c010000, 0x2c011000]
INTE, INTF = 0x20145210, 0x20145214


def build():
    nka.APPS['regsnap'] = ([APP / 'regsnap.c'], 'regsnap_main', 'REGSNAP')
    return nka.build_app('regsnap')[0]


def pattern(page):
    return struct.pack('<1024I', *[(page ^ (i * 0x9e3779b1)) & 0xffffffff for i in range(1024)])


class SnapMachine(fx.Machine):
    def __init__(self, app):
        super().__init__(app, on_wait=self.scenario)
        self.card, self.writes = {}, []
        u = self.u
        mapped = [(b, e) for b, e, _ in u.mem_regions()]
        for p in PAGES:
            if not any(b <= p <= e for b, e in mapped):
                u.mem_map(p, 0x1000)
            if p not in (0x20146000,):                    # keep the fixture's overlay registers
                u.mem_write(p, pattern(p))
        u.mem_write(INTE, struct.pack('<I', 0x0011f1f1))
        u.mem_write(INTF, struct.pack('<I', 0))
        self.expected = {p: bytes(u.mem_read(p, 0x1000)) for p in PAGES}
        for p in PAGES:
            u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=p, end=p + 0xfff)

    def scenario(self, m, n):
        if n == 40:
            self.keys('menu')

    def on_write(self, u, access, a, size, value, data):
        self.writes.append((a, value & 0xffffffff))
        if a == INTE and not value & 0x10000:
            u.mem_write(INTF, struct.pack('<I', 0x00110000))      # the frame flag latches once unmasked

    def service(self, u, address, size, name):
        r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if name == 'open' and r[1] == 0x301:
            path = bytes(u.mem_read(struct.unpack('<I', bytes(u.mem_read(r[0], 4)))[0], 40)).split(b'\0')[0].decode()
            self.position[r[0]] = [path, 0]
            u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        elif name == 'write':
            path = next(p for p, _ in self.position.values())
            self.card[path] = bytes(u.mem_read(r[1], r[2]))
            u.mem_write(r[3], struct.pack('<I', r[2]))
            u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        else:
            return super().service(u, address, size, name)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))


class RegsnapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = SnapMachine(build())
        cls.result = cls.m.run()

    def test_all_pages_saved_with_register_bytes(self):
        self.assertEqual(self.result, 0x6000 + len(PAGES))
        for p in PAGES:
            name = f'A:\\R{p >> 12:05X}.BIN'
            self.assertIn(name, self.m.card)
            data = self.m.card[name]
            if p == 0x20145000:                                      # INTE/INTF were sampled before the save
                self.assertEqual(len(data), 0x1000)
            else:
                self.assertEqual(data, self.m.expected[p], name)

    def test_only_the_frame_flag_check_writes(self):
        self.assertEqual(self.m.writes, [(INTE, 0x0000f1f1), (INTF, 0x00110000), (INTE, 0x0011f1f1)])
        t = self.m.card['A:\\REGSNAP.TXT'].decode()
        self.assertIn('INTE 0011F1F1 INTF 00000000', t)
        self.assertIn('INTF 00110000', t)
        self.assertIn('RESTORED INTE 0011F1F1', t)
        self.assertTrue(t.rstrip().endswith('== END'))

    def test_exclusive(self):
        ids = [self.m.ids[t] for t in fx.UI]
        self.assertEqual([(k, t) for k, t, _ in self.m.svc], [('sus', t) for t in ids] + [('rsm', t) for t in reversed(ids)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
