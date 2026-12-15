"""REGSNAP 2 (SNAKE.NKA) in Unicorn on the S140 application fixture: 38 system pages saved as A:\\S<page>.BIN
(first 0x400 bytes, the bytes the registers hold), no register write, UI tasks suspended and resumed."""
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
PAGES = ([0x04251000 + i * 0x1000 for i in range(15)] + [0x04260000, 0x04261000, 0x04262000, 0x04263000, 0x04265000,
         0x04267000, 0x04268000, 0x04269000, 0x0426b000, 0x0426d000, 0x0426e000, 0x04283000, 0x04284000, 0x04285000,
         0x04286000] + [0x04288000 + i * 0x1000 for i in range(8)])


def build():
    nka.APPS['regsnap2'] = ([APP / 'regsnap2.c'], 'regsnap2_main', 'REGSNAP2')
    return nka.build_app('regsnap2')[0]


class SnapMachine(fx.Machine):
    def __init__(self, app):
        super().__init__(app, on_wait=lambda m, n: m.keys('menu') if n == 40 else None)
        self.card, self.writes = {}, []
        u = self.u
        for p in PAGES:
            u.mem_map(p, 0x1000)
            u.mem_write(p, struct.pack('<1024I', *[(p ^ (i * 0x9e3779b1)) & 0xffffffff for i in range(1024)]))
            u.hook_add(UC_HOOK_MEM_WRITE, lambda uc, acc, a, s, v, d: self.writes.append(a), begin=p, end=p + 0xfff)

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


class Regsnap2Test(unittest.TestCase):
    def test_pages_saved_read_only_exclusive(self):
        m = SnapMachine(build())
        self.assertEqual(m.run(), 0x6000 + len(PAGES))
        for p in PAGES:
            self.assertEqual(m.card[f'A:\\S{p >> 12:05X}.BIN'], bytes(m.u.mem_read(p, 0x400)))
        self.assertEqual(m.writes, [])
        self.assertNotIn('A:\\S0426F.BIN', m.card)
        ids = [m.ids[t] for t in fx.UI]
        self.assertEqual([(k, t) for k, t, _ in m.svc], [('sus', t) for t in ids] + [('rsm', t) for t in reversed(ids)])
        self.assertTrue(m.card['A:\\REGSNAP2.TXT'].decode().rstrip().endswith('== END'))


if __name__ == '__main__':
    unittest.main(verbosity=2)