"""PANELTEST 1 (SNAKE.NKA) as compiled ARM code in Unicorn on the S140 application fixture
(test_apps_s140.Machine): stock base/brightness tables are the real EG1630WI bytes, the calibration buffer
and the SPI/GPIO pages are fixtures. Covers the application logic only: stage A reads and saves without
a register write; stage B (OK) pulses the panel reset, sends the words with CS around each one and
restores the SPI configuration."""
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
EG = Path(r'Z:\proshivka\линукс\usbtrace\reference\EG1630WI.BIN')
EG_BASE = 0x10020000
CALIB = 0xc2100000
SPI, P1, P4 = 0x2c0a0900, 0x04282004, 0x04282010
STOCK_SPI = {0x08: 0x31, 0x0c: 0x3f, 0x10: 0xf00, 0x14: 0x2c, 0x34: 0x9f60, 0x4c: 0x801}


def build():
    nka.APPS['paneltest'] = ([APP / 'paneltest.c'], 'paneltest_main', 'PANELTEST')
    return nka.build_app('paneltest')[0]


class PanelMachine(fx.Machine):
    def __init__(self, app, key, calib=True):
        super().__init__(app, on_wait=self.scenario)
        self.key, self.card, self.saves, self.writes = key, {}, [], []
        u = self.u
        mapped = [(b, e) for b, e, _ in u.mem_regions()]
        for p in (0x04282000, 0x2c0a0000, 0xc1809000, CALIB, 0x1063b000):
            if not any(b <= p <= e for b, e in mapped):
                u.mem_map(p, 0x1000)
        for p in (0x04282000, 0x2c0a0000):
            u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=p, end=p + 0xfff)
        eg = EG.read_bytes()
        u.mem_write(0x1063b000, eg[0x1063b000 - EG_BASE:0x1063c000 - EG_BASE])
        self.base_table = struct.unpack('<50H', eg[0x1063b410 - EG_BASE:0x1063b410 - EG_BASE + 100])
        self.bright = struct.unpack('<4H', eg[0x1063b408 - EG_BASE:0x1063b410 - EG_BASE])
        for off, v in STOCK_SPI.items():
            u.mem_write(SPI + off, struct.pack('<I', v))
        u.mem_write(P4, struct.pack('<I', 0x2d00))
        u.mem_write(0xc1809df8, bytes([0, 2, 0, 0]))           # brightness index 2
        u.mem_write(0xc1809e00, struct.pack('<I', CALIB if calib else 0))
        u.mem_write(CALIB, bytes((i * 7 + 3) & 0xff for i in range(0x200)))

    def scenario(self, m, n):
        if n == 3:
            self.keys(self.key)

    def on_write(self, u, access, a, size, value, data):
        self.writes.append((a, value & 0xffffffff))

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

    def expected_words(self, calib=True):
        w = [0xfd00, 0x0200] + [self.bright[2] if (x >> 8) == 0x1c else x for x in self.base_table]
        if calib:
            buf = bytes((i * 7 + 3) & 0xff for i in range(0x200))
            for p, off in enumerate((0x20, 0x70, 0xc0, 0x110, 0x160, 0x1b0)):
                w.append(0xfde1 + p)
                w += [buf[off + 4 * i] | (i + 1) << 8 for i in range(18)]
        return w + [0xfd00, 0x0101, 0xfd00]


class PaneltestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build()

    def text(self, m):
        return m.card['A:\\PANELTST.TXT'].decode()

    def test_menu_reads_and_saves_without_any_register_write(self):
        m = PanelMachine(self.app, 'menu')
        self.assertEqual(m.run(), 0x600d)
        t = self.text(m)
        self.assertIn('CALIB PTR C2100000 BRIGHT IDX 02', t)
        self.assertIn('WORDS 169', t)
        self.assertIn('STAGE B SKIPPED', t)
        words = [int(x, 16) for line in t.splitlines() if line.startswith('W ') for x in line.split()[1:]]
        self.assertEqual(words, m.expected_words())
        self.assertEqual(m.writes, [])

    def test_ok_resets_panel_sends_words_and_restores_spi(self):
        m = PanelMachine(self.app, 'ok')
        self.assertEqual(m.run(), 0x600d)
        w = m.writes
        self.assertEqual([v for a, v in w if a == P1], [0x00400000, 0x00400040])
        self.assertLess(w.index((P1, 0x00400040)), next(i for i, (a, _) in enumerate(w) if a == SPI))
        tx = [v for a, v in w if a == SPI]
        self.assertEqual(tx, m.expected_words())
        for i, (a, v) in enumerate(w):                        # every word inside CS low ... CS high
            if a == SPI:
                before = [x for x in w[:i] if x[0] == P4][-1]
                after = [x for x in w[i:] if x[0] == P4][0]
                self.assertEqual((before[1], after[1]), (0x01000000, 0x01000100))
        u = m.u
        for off, v in STOCK_SPI.items():
            if off != 0x14:
                self.assertEqual(struct.unpack('<I', bytes(u.mem_read(SPI + off, 4)))[0], v, hex(off))
        self.assertIn('SENT 169 TIMEOUTS 0', self.text(m))

    def test_no_calibration_pointer_sends_no_gamma(self):
        m = PanelMachine(self.app, 'menu', calib=False)
        self.assertEqual(m.run(), 0x600d)
        self.assertIn('WORDS 55', self.text(m))


if __name__ == '__main__':
    unittest.main(verbosity=2)
