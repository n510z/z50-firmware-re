"""LCDSNAP 1 (SNAKE.NKA) as compiled ARM code in Unicorn on the S140 application fixture (test_apps_s140.Machine):
loader-style placement, firmware services as fixtures, the register pages it reads mapped with stock-like
values, and a scripted LCD off/on (eye sensor) during the trace that changes the panel CS pin and the
backlight timer. Covers the application logic only (read-only, what it logs and saves)."""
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
PAGES = (0x04280000, 0x04281000, 0x04282000, 0x20144000, 0x20145000, 0x20146000, 0x2014d000, 0x2014e000,
         0x2c010000, 0x2c011000, 0x2c0a0000)
STOCK = {0x04281040: 0xdd900900, 0x04282010: 0x2d00, 0x04282208: 0xff04, 0x04282224: 0x12, 0x20145200: 0x13,
         0x2c011000: 0x21, 0x2c011108: 0x712, 0x2c0a090c: 0x3f, 0x2c0a0910: 0xf00, 0x2c0a0934: 0x9f60}


def build():
    nka.APPS['lcdsnap'] = ([APP / 'lcdsnap.c'], 'lcdsnap_main', 'LCDSNAP')
    return nka.build_app('lcdsnap')[0]


class SnapMachine(fx.Machine):
    def __init__(self, app, toggle_at=None, press_at=None):
        super().__init__(app, on_wait=self.scenario)
        self.toggle_at, self.press_at = toggle_at, press_at
        self.card, self.saves, self.mmio_writes, self.reads = {}, [], [], set()
        u = self.u
        mapped = [(b, e) for b, e, _ in u.mem_regions()]
        for p in PAGES:
            if not any(b <= p <= e for b, e in mapped):     # the fixture already maps some display pages
                u.mem_map(p, 0x1000)
            u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=p, end=p + 0xfff)
            u.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=p, end=p + 0xfff)
        for a, v in STOCK.items():
            u.mem_write(a, struct.pack('<I', v))

    def scenario(self, m, n):
        if self.toggle_at and n in self.toggle_at:          # panel CS low/high, backlight duty change
            cs = self.toggle_at.index(n) % 2
            self.u.mem_write(0x04282010, struct.pack('<I', 0x2c00 if cs else 0x2d00))
            self.u.mem_write(0x2c01112c, struct.pack('<I', 0x400 if cs else 0x712))
        if self.press_at and n == self.press_at:
            self.keys('menu')

    def on_write(self, u, access, a, size, value, data):
        self.mmio_writes.append((a, value))

    def on_read(self, u, access, a, size, value, data):
        self.reads.add(a & ~3)

    def service(self, u, address, size, name):
        r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if name == 'open' and r[1] == 0x301:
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


class LcdsnapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build()

    def text(self, m):
        return m.card['A:\\LCDSNAP.TXT'].decode()

    def test_snapshot_trace_snapshot_read_only(self):
        m = SnapMachine(self.app, toggle_at=[40, 60, 80, 100], press_at=140)
        self.assertEqual(m.run(), 0x600d)
        t = self.text(m)
        for tag in ('== BEFORE', '== TRACE (C ms addr old>new)', '== TRACE END', '== AFTER', '== END'):
            self.assertIn(tag, t)
        self.assertIn('04281040: DD900900', t)
        self.assertIn('04282200: 00000000 00000000 0000FF04', t)
        self.assertIn('2C0A0908: 00000000 0000003F 00000F00', t)
        lines = t.splitlines()
        cs = [l for l in lines if l.startswith('C ') and ' 04282010 ' in l]
        # toggles at waits 40/60/80/100 fall inside the trace (20 would hit the first snapshot)
        self.assertEqual([l.split()[-1] for l in cs], ['00002D00>00002C00', '00002C00>00002D00', '00002D00>00002C00'])
        self.assertTrue(any(l.startswith('C ') and ' 2C01112C ' in l for l in lines))
        self.assertEqual(m.mmio_writes, [])                   # never writes a register
        for rx in (0x2c0a0900, 0x2c0a0904, 0x2c0a0800, 0x2c0a0804):
            self.assertNotIn(rx, m.reads)                      # SPI data/FIFO registers never read
        self.assertTrue(t.rstrip().endswith('== END'))

    def test_every_block_is_announced_and_saved_before_it_is_read(self):
        m = SnapMachine(self.app, press_at=30)
        self.assertEqual(m.run(), 0x600d)
        first = '\n'.join(s.decode() for s in m.saves)
        for a in ('04282400', '2C011100', '2C0A0908'):
            self.assertIn(f'# READ {a}', first)


if __name__ == '__main__':
    unittest.main(verbosity=2)
