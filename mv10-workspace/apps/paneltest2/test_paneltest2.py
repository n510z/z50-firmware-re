"""PANELTEST 2 (SNAKE.NKA) as compiled ARM code in Unicorn on the S140 application fixture
(test_apps_s140.Machine: UI task table, sus/rsm svc, keys, overlay). Stock base/brightness tables are the real
EG1630WI bytes; system, clock, GPIO and SPI pages hold the LCDSNAP stock values. Covers the application
logic only (which registers each step writes, in which order, exclusivity, the log), not the hardware effect."""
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
SPI, P1, P4, P7, P9, P10, FUNC_P9 = 0x2c0a0900, 0x04282004, 0x04282010, 0x0428201c, 0x04282024, 0x04282028, 0x04282224
STOCK = {SPI + 0x08: 0x31, SPI + 0x0c: 0x3f, SPI + 0x10: 0xf00, SPI + 0x14: 0x2c, SPI + 0x34: 0x9f60, SPI + 0x4c: 0x801,
         0x04280074: 0xc8, 0x04281028: 0x31004110, 0x0428103c: 0x0f0f0052, 0x04281058: 0x20000000, 0x0428105c: 0,
         P1: 0xb0c9, P4: 0x2d00, P7: 0xa400, P9: 0x2d0, P10: 0x2200, FUNC_P9: 0x12}
WATCHED = (0x04280000, 0x04281000, 0x04282000, 0x2c0a0000)


def build():
    nka.APPS['paneltest2'] = ([APP / 'paneltest2.c'], 'paneltest2_main', 'PANELTEST2')
    return nka.build_app('paneltest2')[0]


class Panel2Machine(fx.Machine):
    def __init__(self, app, scenario):
        super().__init__(app, on_wait=scenario)
        self.card, self.saves, self.writes = {}, [], []
        u = self.u
        mapped = [(b, e) for b, e, _ in u.mem_regions()]
        for p in WATCHED + (0xc1809000, CALIB, 0x1063b000):
            if not any(b <= p <= e for b, e in mapped):
                u.mem_map(p, 0x1000)
        for p in WATCHED:
            u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=p, end=p + 0xfff)
        eg = EG.read_bytes()
        u.mem_write(0x1063b000, eg[0x1063b000 - EG_BASE:0x1063c000 - EG_BASE])
        self.base_table = struct.unpack('<50H', eg[0x1063b410 - EG_BASE:0x1063b410 - EG_BASE + 100])
        self.bright = struct.unpack('<4H', eg[0x1063b408 - EG_BASE:0x1063b410 - EG_BASE])
        for a, v in STOCK.items():
            u.mem_write(a, struct.pack('<I', v))
        u.mem_write(0xc1809df8, bytes([0, 0, 0, 0]))           # brightness index 0, as on the camera
        u.mem_write(0xc1809e00, struct.pack('<I', CALIB))
        u.mem_write(CALIB, bytes((i * 7 + 3) & 0xff for i in range(0x200)))

    def on_write(self, u, access, a, size, value, data):
        self.writes.append((a, value & 0xffffffff, len(self.waits)))

    def service(self, u, address, size, name):
        r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if name == 'open' and r[1] == 0x301:
            path = bytes(u.mem_read(struct.unpack('<I', bytes(u.mem_read(r[0], 4)))[0], 40)).split(b'\0')[0].decode()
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

    def expected_words(self):
        w = [0xfd00, 0x0200] + [self.bright[0] if (x >> 8) == 0x1c else x for x in self.base_table]
        buf = bytes((i * 7 + 3) & 0xff for i in range(0x200))
        for p, off in enumerate((0x20, 0x70, 0xc0, 0x110, 0x160, 0x1b0)):
            w.append(0xfde1 + p)
            w += [buf[off + 4 * i] | (i + 1) << 8 for i in range(18)]
        return w + [0xfd00, 0x0101, 0xfd00]


def press_menu(m, n):
    if n == 3:
        m.keys('menu')


def toggle_ok(m, n):
    m.keys('ok') if n % 2 else m.keys()


class Paneltest2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build()

    def check_exclusive(self, m):
        ids = [m.ids[t] for t in fx.UI]
        self.assertEqual([(k, t) for k, t, _ in m.svc], [('sus', t) for t in ids] + [('rsm', t) for t in reversed(ids)])
        self.assertTrue(all(n == 1 for k, _, n in m.svc if k == 'sus'))     # before the first screen is drawn

    def test_menu_exits_without_any_register_write(self):
        m = Panel2Machine(self.app, press_menu)
        self.assertEqual(m.run(), 0x6000)
        self.check_exclusive(m)
        self.assertEqual(m.writes, [])
        t = m.card['A:\\PANELT2.TXT'].decode()
        self.assertIn('WORDS 169', t)
        self.assertIn('START 000000C8 31004110 0F0F0052 20000000', t)
        self.assertTrue(t.rstrip().endswith('== EXIT'))

    def test_all_steps_in_order_each_followed_by_a_panel_init(self):
        m = Panel2Machine(self.app, toggle_ok)
        self.assertEqual(m.run(), 0x600b)
        self.check_exclusive(m)
        w = [(a, v) for a, v, _ in m.writes]
        tx = [v for a, v in w if a == SPI]
        words = m.expected_words()
        self.assertEqual(len(tx), 11 * len(words))
        self.assertEqual(tx, words * 11)
        inits = [i for i, (a, v) in enumerate(w) if (a, v) == (SPI + 0x28, 0x1ff)]
        self.assertEqual(len(inits), 11)

        def between(k):                                  # writes of step k: after init k-1, before init k
            lo = inits[k - 1] if k else -1
            seg = w[lo + 1:inits[k]]
            cs = {(P4, 0x01000000), (P4, 0x01000100)}
            return [x for x in seg if not (SPI <= x[0] < SPI + 0x100) and x not in cs]
        self.assertEqual(between(0), [(P1, 0x00400000), (P1, 0x00400040)])
        self.assertEqual(between(1), [(P1, 0x00400000), (P1, 0x00400040)])          # held, no second pulse
        self.assertEqual(between(2), [(P7, 0x20000000), (P7, 0x20002000), (P1, 0x00400000), (P1, 0x00400040)])
        self.assertEqual(between(3)[0], (0x04280074, 0xa4))
        self.assertEqual(between(4)[0], (0x04281028, 0x310041d0))
        self.assertEqual(between(5)[0], (0x0428123c, 0x52))
        self.assertEqual(between(6)[0], (0x04281058, 0x20080000))
        self.assertEqual(between(7)[0], (0x04281058, 0x20c80000))
        self.assertEqual(between(8)[0], (0x04281058, 0x60c80000))
        self.assertEqual(between(9)[:3], [(P1, 0x00010000), (P10, 0x20000000), (P4, 0x40004000)])
        self.assertEqual(between(10)[:2], [(P9, 0x00020002), (FUNC_P9, 0x10)])
        waits = m.waits
        self.assertIn(3000, waits)
        self.assertEqual(waits.count(3000), 2)                                       # steps 2 and 3 hold 3 s
        t = m.card['A:\\PANELT2.TXT'].decode()
        self.assertEqual(t.count('== STEP '), 11)
        self.assertEqual(t.count('SPI TIMEOUTS 0'), 11)
        self.assertIn('== ALL STEPS DONE', t)
        self.assertIn('AFTER 000000A4 310041D0 0F0F0052 60C80000', t)

    def test_log_is_saved_before_each_step_runs(self):
        m = Panel2Machine(self.app, toggle_ok)
        m.run()
        started = [s.decode() for s in m.saves]
        for k in range(1, 12):
            first = next(i for i, s in enumerate(started) if f'== STEP {k} ' in s)
            self.assertNotIn('AFTER', started[first].split(f'== STEP {k} ')[1])     # saved before the step acts


if __name__ == '__main__':
    unittest.main(verbosity=2)
