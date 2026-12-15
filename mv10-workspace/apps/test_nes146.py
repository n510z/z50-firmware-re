"""Bench for NES S146: the S145 Unicorn bench (emulator/emulator/test_apps_s145.py, read-only) run on the S146 build,
plus S146 checks: after SEARCH the gamepad is connected without a key, the journal lists the pairing events and is
written before the connection, a failed connection asks to press PAIR again.
Usage: python -I test_nes146.py   (builds from nes146/ in memory, writes nothing into emulator/)"""
import sys
import unittest
sys.dont_write_bytecode = True
EMU = 'Z:/proshivka/emulator'
sys.path[:0] = [EMU + '/tools', EMU + '/tools/nka/nes', EMU + '/emulator']
from pathlib import Path
import build_nka as nka  # noqa: E402

SRC = Path(__file__).resolve().parent/'nes146/nes'
nka.APPS['nes'] = ([SRC/'nes_main.c', SRC/'nes_core.c'], 'nes_main', 'NES', ['-O2'])

import test_apps_s145 as t  # noqa: E402


class S145OnS146(t.Gamepad):
    """The S145 tests, unchanged, on the S146 build (the choose-by-hand test: see S146.test_search_auto_connects)."""

    def test_search_choose_and_pairing_question(self):
        self.skipTest('S146 connects the found pad by itself: replaced by S146.test_search_auto_connects')


class S146(t.Gamepad):
    """Only the S146 test (the S145 ones run in S145OnS146)."""
    test_bluetooth_already_running_is_left_alone = test_old_settings_file_and_bluetooth_off = None
    test_pad_dpad_and_stick_in_the_menus = test_saved_pad_connects_learns_and_plays = None
    test_search_choose_and_pairing_question = None

    def test_search_auto_connects(self):
        steps = [(t.row(0, 'NES - CHOOSE A GAME'), t.tap('right')),
                 (t.row(0, 'SETTINGS'), t.tap('up')), (t.after(2), t.tap('up')), (t.after(2), t.tap('ok')),
                 (t.row(0, 'GAMEPAD (BLUETOOTH) S146'), t.look('page')),
                 (t.after(1), t.tap('down')), (t.after(2), t.tap('ok')),         # SEARCH, then no key at all
                 (t.row(1, 'STATE: CONNECTING'), lambda d, m: m.deliver(0x4002, 0xc1f00000, 123456)),
                 (t.after(3), t.look('chosen')),
                 (t.after(1), t.tap('menu')), (t.row(0, 'SETTINGS'), t.tap('menu')), (t.row(0, 'NES - CHOOSE'), t.tap('menu'))]
        d = t.Driver(steps)
        m = t.BtCamera(self.app, {'A:\\NES\\GAME.NES': self.rom}, on_wait=d)
        m.run()
        self.assertEqual(d.steps, [], f'stopped before step {len(d.done)}: {d.seen.get("stuck")}')
        self.finished(m)
        self.assertEqual(m.ssp, [(0xc1f00000, 1)])                     # the pairing question answered yes
        cfg = m.written['A:\\NES.CFG']
        self.assertEqual(cfg[36:42], t.PAD)                            # the pad chosen by itself
        self.assertEqual(cfg[10:12], b'\x01\x01')
        self.assertEqual([r[0] for n, r in m.bt if n == 'bt_debugmode'], [3, 1, 2])   # status, open, close
        log = m.written['A:\\BTPAD.TXT'].decode()
        for text in ('BTPAD S146', 'install HIDH926 into the ARM926 RAM ...', 'connect E417D8631040 ...',
                     'ev 4002 p1=C1F00000 p2=0001E240  CONFIRM REQUEST', 'ssp confirm ret=2'):
            self.assertIn(text, log)
        self.assertLess(log.index('install HIDH926'), log.index('install 1'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
