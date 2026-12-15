"""PANELTEST 3 (SNAKE.NKA) as compiled ARM code in Unicorn on the S140 application fixture. Checks the
application logic: exclusivity, the frame-flag check writes, step 2 stop/start, step 3 = the q3 display
sequence in order with the stock layer buffers kept, step 4 = panel reset + 169 words, the log. Not hardware."""
import re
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
INTE, INTF = 0x20145210, 0x20145214
STOCK_BUF = {0x20144210: 0xeda33000, 0x20144220: 0xeda87600}    # the overlay planes stay the fixture's (mapped)
SEQ = [(int(m.group(1), 16), None if m.group(2) == 'KEEP' else int(m.group(2), 16))
       for m in re.finditer(r'\{ 0x([0-9a-f]+)u, (KEEP|0x[0-9a-f]+)u? \}', (APP / 'paneltest3_seq.h').read_text())]


def build():
    nka.APPS['paneltest3'] = ([APP / 'paneltest3.c'], 'paneltest3_main', 'PANELTEST3')
    return nka.build_app('paneltest3')[0]


class P3Machine(fx.Machine):
    def __init__(self, app, scenario):
        super().__init__(app, on_wait=scenario)
        self.card, self.writes = {}, []
        u = self.u
        mapped = [(b, e) for b, e, _ in u.mem_regions()]
        for p in (0x20140000, 0x20141000, 0x20142000, 0x20143000, 0x2014c000, 0x2014d000, 0x2014e000, 0x04282000,
                  0x2c0a0000, 0xc1809000, CALIB, 0x1063b000):
            if not any(b <= p <= e for b, e in mapped):
                u.mem_map(p, 0x1000)
        for b, e in ((0x20140000, 0x2014ffff), (0x04282000, 0x04282fff), (0x2c0a0000, 0x2c0a0fff)):
            u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=b, end=e)
        eg = EG.read_bytes()
        u.mem_write(0x1063b000, eg[0x1063b000 - EG_BASE:0x1063c000 - EG_BASE])
        for a, v in {SPI + 0x14: 0x2c, INTE: 0x0011f1f1, **STOCK_BUF}.items():
            u.mem_write(a, struct.pack('<I', v))
        self.stock_osd = struct.unpack('<I', bytes(u.mem_read(0x20146440, 4)))[0]
        self.stock_alpha = struct.unpack('<I', bytes(u.mem_read(0x201464c0, 4)))[0]
        u.mem_write(0xc1809df8, bytes(4))
        u.mem_write(0xc1809e00, struct.pack('<I', CALIB))
        u.mem_write(CALIB, bytes((i * 7 + 3) & 0xff for i in range(0x200)))

    def on_write(self, u, access, a, size, value, data):
        self.writes.append((a, value & 0xffffffff))
        if a == INTE and not value & 0x10000:
            u.mem_write(INTF, struct.pack('<I', 0x00110000))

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


def toggle_ok(m, n):
    m.keys('ok') if n % 2 else m.keys()


class Paneltest3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = build()

    def test_menu_exits_without_writes(self):
        m = P3Machine(self.app, lambda m, n: m.keys('menu') if n == 3 else None)
        self.assertEqual(m.run(), 0x6000)
        self.assertEqual(m.writes, [])
        ids = [m.ids[t] for t in fx.UI]
        self.assertEqual([(k, t) for k, t, _ in m.svc], [('sus', t) for t in ids] + [('rsm', t) for t in reversed(ids)])

    def test_all_steps(self):
        m = P3Machine(self.app, toggle_ok)
        self.assertEqual(m.run(), 0x6004)
        w = m.writes
        flag = [(INTE, 0x0000f1f1), (INTF, 0x00110000), (INTE, 0x0011f1f1)]
        self.assertEqual(w[:3], flag)                                                 # step 1
        restart = [(0x20144100, 2), (0x20146100, 2), (0x20145200, 2), (0x20145200, 0x11), (0x20144100, 1),
                   (0x20146100, 1)]
        self.assertEqual(w[3:9], restart)                                             # step 2
        self.assertEqual(w[9:12], flag)
        keep = {**STOCK_BUF, 0x20146440: m.stock_osd, 0x201464c0: m.stock_alpha}
        seq = [(a, keep[a] if v is None else v) for a, v in SEQ]
        self.assertEqual(len(seq), 156)
        self.assertEqual(w[12:12 + len(seq)], seq)                                    # step 3
        rest = w[12 + len(seq):]
        self.assertEqual(rest[:3], flag)
        self.assertEqual(len([v for a, v in rest if a == SPI]), 169)                   # step 4
        self.assertIn((P1, 0x00400000), rest)
        self.assertEqual(rest[-3:], flag)
        t = m.card['A:\\PANELT3.TXT'].decode()
        self.assertEqual(t.count('== STEP '), 4)
        self.assertEqual(sum(1 for line in t.splitlines() if line.startswith('INTF 00110000')), 4)
        self.assertIn('== ALL STEPS DONE', t)
        self.assertIn('SPI TIMEOUTS 0', t)


if __name__ == '__main__':
    unittest.main(verbosity=2)
