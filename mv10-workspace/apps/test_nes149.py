"""Bench for NES S149 (file kept from S147): the HID host is put into a RUNNING ARM926 (the camera: reset bit 0 from power on, see
evidence/camera/nes146-btpad-2026-11-13.txt).

LiveCamera = the S145 bench camera (emulator/emulator/test_apps_s145.py, read-only) with these changes:
- the ARM926 model runs the stock blob from the start (no reset, no reload at the Bluetooth start or stop);
- the model sees what the application writes into the zero area 0xc1235d00.. (shared RAM; that area was never
  read, so no ARM926 cache line holds it);
- a command reaches HIDH926 only when the table word 0xc110a420 holds its entry AND the first `stale` commands
  after that still go to the stock CAM_SetDebugMode (old table word in the ARM926 D-cache): answer 0x1009, status 0,
  HIDH926 command counter unchanged.
Also runs the S145 tests on S147 (ARM926 stopped at the start: the old install path).
Usage: python -B test_nes147.py"""
import struct
import sys
import unittest
sys.dont_write_bytecode = True
EMU = 'Z:/proshivka/emulator'
sys.path[:0] = [EMU + '/tools', EMU + '/tools/nka/nes', EMU + '/emulator']
from pathlib import Path
import build_nka as nka  # noqa: E402
import build_hidh148  # noqa: E402
build_hidh148.use_here()                  # the ARM926 model builds the mv10 copy of hidh926.c

SRC = Path(__file__).resolve().parent/'nes146/nes'
nka.APPS['nes'] = ([SRC/'nes_main.c', SRC/'nes_core.c'], 'nes_main', 'NES', ['-O2'])

import test_apps_s145 as t  # noqa: E402
import arm926_hidh_model as model  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_PC  # noqa: E402

BASE, LIMIT, TABLE, ENTRY, STOCK = 0xc1235d00, 0xc1238000, 0xc110a420, 0xc1236fa1, 0xc108dfa7


class LiveCamera(t.BtCamera):
    def __init__(self, app, files=None, on_wait=None, stale=2, **kw):
        super().__init__(app, files, on_wait, reset=0, **kw)
        self.boot()                                               # the ARM926 runs the stock code from power on
        self.booted = 0
        self.stale, self.stock_answers, self.synced = stale, 0, False

    def _return(self, u, value):
        u.reg_write(UC_ARM_REG_R0, value)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def service(self, u, address, size, name):
        if name == 'bt_debugmode':
            a = self.arm
            if not self.synced and struct.unpack('<I', bytes(u.mem_read(BASE, 4)))[0] == 0x48444948:
                a.u.mem_write(BASE, bytes(u.mem_read(BASE, LIMIT - BASE)))   # the image the application wrote
                self.synced = True
            table = struct.unpack('<I', bytes(u.mem_read(TABLE, 4)))[0]
            if table != ENTRY or not self.synced or self.stale > 0:
                if table == ENTRY:
                    self.stale -= 1
                r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
                self.bt.append((name, r))
                self.stock_answers += 1
                self.queue.append((r[1], (0x1009, 0, 0)))          # stock SetDebugMode: accepted, status 0
                return self._return(u, 2)
        if name == 'bt_stop':                                     # the camera: the ARM926 keeps running
            r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
            self.bt.append((name, r))
            self.word(t.RECORDS + 0x800, 1)
            self.queue.append((r[1], (0x040b0002, t.RECORDS + 0x800, 0)))
            return self._return(u, 1)
        return super().service(u, address, size, name)


class S145OnS149(t.Gamepad):
    """The S145 tests on S147 with the ARM926 stopped at the start (install before the start, as S145)."""

    def test_search_choose_and_pairing_question(self):
        self.skipTest('S146+ connects the found pad by itself: see S149Live.test_search_auto_connects_live')

    def test_saved_pad_connects_learns_and_plays(self):
        self.skipTest('expects SetDebugMode(3, 1, 2); S149 sends 0 (op in the command line): see S149Live')

    def test_bluetooth_already_running_is_left_alone(self):
        self.skipTest('S147 installs into a running ARM926 on purpose (the camera runs it from power on): see S149Live')


class S149Live(t.Gamepad):
    test_bluetooth_already_running_is_left_alone = test_old_settings_file_and_bluetooth_off = None
    test_pad_dpad_and_stick_in_the_menus = test_saved_pad_connects_learns_and_plays = None
    test_search_choose_and_pairing_question = None

    def test_saved_pad_live_install_connects_and_learns(self):
        steps = [(t.row(13, 'PAD: CONNECTING'),
                  t.radio(('link',), ('channel', 0x40, 2), ('channel', 0x41, 2), ('report', t.REST)))]
        for name, report in (('A', t.press(1, 1)), ('B', t.press(1, 2)), ('SELECT', t.press(2, 4)), ('START', t.press(2, 8))):
            steps += [(t.row(5, 'PRESS ON THE PAD: ' + name), t.look('prompt ' + name)),
                      (t.after(1), t.radio(('report', report))), (t.after(3), t.radio(('report', t.REST)))]
        steps += [(t.row(0, 'NES - CHOOSE A GAME'), t.look('list')), (t.after(1), t.tap('menu'))]
        d = t.Driver(steps)
        files = {'A:\\NES\\GAME.NES': self.rom, 'A:\\NES.CFG': t.config()}
        m = LiveCamera(self.app, files, on_wait=d, stale=2)
        m.run()
        self.assertEqual(d.steps, [], f'stopped before step {len(d.done)}: {d.seen.get("stuck")}')
        self.finished(m)
        self.assertEqual(d.seen['list'][13], ' PAD: CONNECTED')
        self.assertEqual(m.booted, 0)                             # never reset or reloaded
        self.assertEqual(m.stock_answers, 2)                      # two answers from the stock handler, then HIDH926
        self.assertEqual([r[0] for n, r in m.bt if n == 'bt_debugmode'], [0] * 5)      # always 0: harmless for the stock handler
        self.assertEqual(m.word(TABLE), ENTRY)
        log = m.written['A:\\BTPAD.TXT'].decode()
        for text in ('BTPAD S149', 'cmd 3', 'cmd 1', 'cmd 2', 'arm926 reset=00000000', 'install HIDH926 (ARM926 running) ...', 'install 3',
                     'not HIDH926 yet', 'status command, try 3', 'connected'):
            self.assertIn(text, log)
        names = [n for n, _ in m.bt if n in ('bt_mode', 'bt_start', 'bt_stop')]
        self.assertEqual(names, ['bt_mode', 'bt_start', 'bt_stop'])
        self.assertLess(log.index('start='), log.index('install 3'))   # installed after the start
        for name in ('A', 'B', 'SELECT', 'START'):
            self.assertIn('PRESS ON THE PAD: ' + name, d.seen['prompt ' + name][5])

    def test_search_auto_connects_live(self):
        steps = [(t.row(0, 'NES - CHOOSE A GAME'), t.tap('right')),
                 (t.row(0, 'SETTINGS'), t.tap('up')), (t.after(2), t.tap('up')), (t.after(2), t.tap('ok')),
                 (t.row(0, 'GAMEPAD (BLUETOOTH) S149'), t.look('page')),
                 (t.after(1), t.tap('down')), (t.after(2), t.tap('ok')),
                 (t.row(1, 'STATE: CONNECTING'), lambda d, m: m.deliver(0x4002, 0xc1f00000, 123456)),
                 (t.after(3), t.look('chosen')),
                 (t.after(1), t.tap('menu')), (t.row(0, 'SETTINGS'), t.tap('menu')), (t.row(0, 'NES - CHOOSE'), t.tap('menu'))]
        d = t.Driver(steps)
        m = LiveCamera(self.app, {'A:\\NES\\GAME.NES': self.rom}, on_wait=d, stale=1)
        m.run()
        self.assertEqual(d.steps, [], f'stopped before step {len(d.done)}: {d.seen.get("stuck")}')
        self.finished(m)
        self.assertEqual(m.ssp, [(0xc1f00000, 1)])
        self.assertEqual(m.written['A:\\NES.CFG'][36:42], t.PAD)
        self.assertEqual([r[0] for n, r in m.bt if n == 'bt_debugmode'], [0] * 4)
        log = m.written['A:\\BTPAD.TXT'].decode()
        for text in ('install 3', 'connect E417D8631040 ...', 'CONFIRM REQUEST', 'ssp confirm ret=2'):
            self.assertIn(text, log)


class SilentCamera(LiveCamera):
    """The camera with S148: the command is accepted and never answered; a second command would block for ever."""
    def service(self, u, address, size, name):
        if name == 'bt_debugmode':
            r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
            if any(n == name for n, _ in self.bt):
                raise AssertionError('second command after one without an answer: the camera hangs here')
            self.bt.append((name, r))
            return self._return(u, 2)
        return super().service(u, address, size, name)


class S149Silent(t.Gamepad):
    test_bluetooth_already_running_is_left_alone = test_old_settings_file_and_bluetooth_off = None
    test_pad_dpad_and_stick_in_the_menus = test_saved_pad_connects_learns_and_plays = None
    test_search_choose_and_pairing_question = None

    def test_no_answer_does_not_hang(self):
        steps = [(t.row(0, 'NES - CHOOSE A GAME'), t.look('list')), (t.after(1), t.tap('menu'))]
        d = t.Driver(steps)
        files = {'A:\\NES\\GAME.NES': self.rom, 'A:\\NES.CFG': t.config()}
        m = SilentCamera(self.app, files, on_wait=d)
        m.run()
        self.assertEqual(d.steps, [], f'stopped before step {len(d.done)}: {d.seen.get("stuck")}')
        self.finished(m)
        self.assertEqual(len([1 for n, _ in m.bt if n == 'bt_debugmode']), 1)
        self.assertNotIn('bt_stop', [n for n, _ in m.bt])
        log = m.written['A:\\BTPAD.TXT'].decode()
        for text in ('NO ANSWER', 'hidh step', 'table word', 'end: no answer before'):
            self.assertIn(text, log)


if __name__ == '__main__':
    unittest.main(verbosity=2)
