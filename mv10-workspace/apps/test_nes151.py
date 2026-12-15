"""Bench for NES S151 (S150 bench + the S151 changes: stack log hook in a running ARM926, CAM_SetSecurity before the
first connection, no second OPEN on top of a waiting one, attempt ended by the stack). The S150 text follows.

Bench for NES S150: the HID host in a RUNNING ARM926 whose tasks are in USER mode, as on the camera.

S148/S149 on the camera: the first command to HIDH926 got no answer (failure 0x301, hidh step=0). Cause: the tasks
of the ARM926 kernel run in user mode (boot of the stock blob in Unicorn: CPSR 0x10), and HIDH926 used "mcr p15"
(cache), an undefined instruction there. The benches up to S149 ran the ARM926 code in a privileged mode and could
not see it. Here:
- UserArm926 = emulator/emulator/arm926_hidh_model.Arm926 (read-only) with every call made in user mode; an svc
  goes through the stock vector 0xc1000008 into the stock kernel handler 0xc11035f0 (the real cache services
  svc 11/12/13 run); an undefined instruction fails the test;
- UserMode.test_mcr_is_undefined_in_user_mode shows that the bench now reproduces the S149 failure;
- LiveCamera as in the S149 bench (ARM926 runs from power on, first commands still go to the stock handler).
Usage: python -B test_nes151.py"""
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
from unicorn import UC_HOOK_CODE, UcError  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,  # noqa: E402
                               UC_ARM_REG_CPSR, UC_ARM_REG_SPSR)

BASE, LIMIT, TABLE, STOCK = 0xc1235d00, 0xc1238000, 0xc110a420, 0xc108dfa7
ENTRY = model.hb.build(model.EG)[1]['command']
SVC_STACK, VECTOR_SVC, KERNEL_SVC = 0xc1fd0000, 0xc1000008, 0xc11035f0


class UserArm926(model.Arm926):
    """The model with the processor in user mode (0x10), as the tasks of the camera's ARM926 kernel."""
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        u = self.u
        self.svc, self.modes = [], set()
        u.reg_write(UC_ARM_REG_CPSR, 0xd3)                        # SVC mode: its own stack for the kernel handler
        u.reg_write(UC_ARM_REG_SP, SVC_STACK)
        u.reg_write(UC_ARM_REG_CPSR, 0x10)
        u.hook_add(UC_HOOK_CODE, self.in_image, begin=BASE, end=LIMIT - 1)

    def in_image(self, u, address, size, _):
        self.modes.add(u.reg_read(UC_ARM_REG_CPSR) & 0x1f)

    def interrupt(self, u, number, _):
        pc, cpsr = u.reg_read(UC_ARM_REG_PC), u.reg_read(UC_ARM_REG_CPSR)
        if number != 2:
            raise AssertionError(f'exception {number} at {pc:#x} in mode {cpsr & 0x1f:#x} (1 = undefined instruction)')
        assert cpsr & 0x1f == 0x10, f'svc from mode {cpsr & 0x1f:#x}: it would destroy lr_svc'
        thumb = cpsr & 0x20
        code = bytes(u.mem_read(pc - (2 if thumb else 4), 4))
        number = code[0] if thumb else struct.unpack('<I', code)[0] & 0xffffff
        self.svc.append((number, u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)))
        u.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x3f) | 0x13 | 0x80)   # exception entry by hand (Unicorn does not)
        u.reg_write(UC_ARM_REG_SPSR, cpsr)
        u.reg_write(UC_ARM_REG_LR, pc)                            # Unicorn: PC is already past the svc
        u.reg_write(UC_ARM_REG_PC, VECTOR_SVC)

    def call(self, function, *args, count=200000):
        self.u.reg_write(UC_ARM_REG_CPSR, 0x10)
        return super().call(function, *args, count=count)


t.BT['bt_setsecurity'] = 0x102fa440       # S151 calls it; the bench camera answers 0 (not accepted): only written down
model.Arm926 = UserArm926                 # the bench camera (test_apps_s145.BtCamera.boot) takes it from the module


class UserMode(unittest.TestCase):
    def test_mcr_is_undefined_in_user_mode(self):
        """What S148/S149 did on the camera: a cache command of cp15 in a task."""
        a = UserArm926()
        at = 0xc1f80000
        a.u.mem_write(at, struct.pack('<2I', 0xee070f3a, 0xe12fff1e))   # mcr p15, 0, r0, c7, c10, 1; bx lr
        with self.assertRaises((AssertionError, UcError)) as e:   # Unicorn: UC_ERR_INSN_INVALID, or exception 1
            a.call(at, BASE)
        self.assertRegex(str(e.exception), 'Invalid instruction|exception 1 at')
        a.u.reg_write(UC_ARM_REG_CPSR, 0xd3)                      # the same code in a privileged mode is fine
        a.u.reg_write(UC_ARM_REG_LR, model.RETURN)
        a.u.reg_write(UC_ARM_REG_R0, BASE)
        a.u.emu_start(at, model.RETURN, count=10)
        self.assertEqual(a.u.reg_read(UC_ARM_REG_PC), model.RETURN)

    def test_status_command_answers_in_user_mode(self):
        a = UserArm926()
        answer = a.command(3)
        self.assertEqual(answer[:4], (2, 0x0b, 1, 0))             # channel 2, code 0x0b, one result word = 0
        self.assertEqual(a.modes, {0x10})                         # HIDH926 never left user mode
        self.assertEqual(a.svc[0], (13, BASE, 0x2300))            # the entry: whole area, clean + invalidate
        self.assertTrue({n for n, _, _ in a.svc} <= {11, 12, 13})
        self.assertIn((11, BASE + 0x20, 32), a.svc)               # command line dropped before it is read
        self.assertIn((12, BASE + 0x40, 64), a.svc)               # status lines written back for the EG
        self.assertEqual(struct.unpack('<I', a.shared(0x70, 4))[0], 4)   # step marker: after the answer
        self.assertEqual(struct.unpack('<I', a.shared(0x58, 4))[0], 1)   # commands
        self.assertEqual(a.word(VECTOR_SVC + 0x20), KERNEL_SVC)   # the svc really went to the stock handler

    def test_connection_and_report_in_user_mode(self):
        a = UserArm926()
        self.assertEqual(a.command(1, bytes.fromhex('e417d8631040'))[3], 2)      # open: link pending
        a.link()
        a.channel(0x40, 2)
        a.channel(0x41, 2)
        self.assertEqual(a.status()['state'], 4)                  # HIDH_READY
        a.channel(0x41, 5, data=b'\xa1' + bytes(range(1, 11)))
        self.assertEqual(a.status()['reports'], 1)
        self.assertEqual([e for e in a.events if e[2] >> 24 == 0x52][0][2] & 0xff, 10)
        self.assertEqual(a.modes, {0x10})

    def test_live_log_hook_reaches_hidh_log(self):
        """What btpad.h bp_log_hook writes: the stub becomes a branch to the 12-byte jump in the zero padding."""
        a = UserArm926()
        u = a.u
        stub, jump = 0xc11047ec, 0xc110474c
        self.assertEqual(bytes(u.mem_read(stub, 2)), b'\x70\x47')              # stock: bx lr
        self.assertEqual(bytes(u.mem_read(jump, 52)), bytes(52))                # stock: zero padding
        self.assertEqual(struct.unpack('<I', bytes(u.mem_read(0xc1104740, 4)))[0], 0xe59f0038)   # code before it ends at ..4c
        # give the stub its stock callers back: the model patched the 566 BL sites, here one stock BL is used
        site = a.info['sites'][0]
        u.mem_write(site[0], struct.pack('<HH', *site[1]))
        u.mem_write(jump, struct.pack('<3I', 0x46c04778, 0xe51ff004, a.info['log']))
        u.mem_write(stub, struct.pack('<H', 0xe000 | (((jump - (stub + 4)) >> 1) & 0x7ff)))
        caller = 0xc1300000                    # free RAM within the BL range: Thumb push {lr}; bl stub; pop {pc}
        off = (stub - (caller + 2 + 4)) >> 1
        u.mem_write(caller, struct.pack('<HHHH', 0xb500, 0xf000 | (off >> 11) & 0x7ff, 0xf800 | off & 0x7ff, 0xbd00))
        before = struct.unpack('<I', a.shared(0x280, 4))[0]
        a.call(caller | 1, 0xc1100000, 0xc1100004, 0x11, 0x22)
        self.assertEqual(struct.unpack('<I', a.shared(0x280, 4))[0], before + 1)
        lr, tag, fmt, a0, a1 = struct.unpack('<5I', a.shared(0x2a0 + (before % 128)*32, 20))
        self.assertEqual((lr, tag, fmt, a0, a1), (caller + 7, 0xc1100000, 0xc1100004, 0x11, 0x22))
        self.assertEqual(a.modes, {0x10})

    def test_second_open_does_not_make_a_second_channel(self):
        """S150 on the camera: OPEN, 15 s later OPEN again while the first channel request still waited."""
        a = UserArm926()
        pad = bytes.fromhex('e417d8637955')
        self.assertEqual(a.command(1, pad)[3], 2)
        a.link()
        self.assertEqual(a.status()['state'], 2)                  # HIDH_CONTROL: the request is on its way
        cid = a.status()['cid_control']
        self.assertEqual(a.command(1, pad, seq=2)[3], 2)          # still on its way, nothing new
        self.assertEqual(len(a.cids), 1)
        self.assertEqual(a.status()['cid_control'], cid)
        a.channel(cid, 4, status=5)                               # the stack refuses (security): attempt over
        self.assertEqual(a.status()['state'], 0)
        self.assertEqual(a.events[-1], (0x4009, 0x00050000, 0x53000305))
        self.assertEqual(a.command(2, seq=3)[3], 0)               # CLOSE: free for the next attempt
        self.assertEqual(a.command(1, pad, seq=4)[3], 2)
        self.assertEqual(len(a.links), 2)

    def test_unknown_events_reach_the_journal(self):
        a = UserArm926()
        a.command(1, bytes.fromhex('e417d8637955'))
        a.link()
        a.channel(0x40, 9)
        self.assertEqual(a.events[-1][2], 0x53000000 | 0x3e9)
        a.link(event=3, status=0)
        self.assertEqual(a.events[-1][2], 0x53000000 | 0x223)

    def test_log_from_a_privileged_mode_uses_no_svc(self):
        """The stack log may be called from the kernel or an interrupt: there hidh_cache does the cache itself."""
        a = UserArm926()
        u = a.u
        u.reg_write(UC_ARM_REG_CPSR, 0xd3)
        for i, v in enumerate((0xc1100000, 0xc1100004, 1, 2)):
            u.reg_write(UC_ARM_REG_R0 + i, v)
        u.reg_write(UC_ARM_REG_SP, SVC_STACK - 0x100)
        u.reg_write(UC_ARM_REG_LR, model.RETURN)
        u.emu_start(a.info['log'], model.RETURN, count=20000)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), model.RETURN)
        self.assertEqual(a.svc, [])
        self.assertEqual(struct.unpack('<I', a.shared(0x280, 4))[0], 1)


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


class S145OnS151(t.Gamepad):
    """The S145 tests on S147 with the ARM926 stopped at the start (install before the start, as S145)."""

    def test_search_choose_and_pairing_question(self):
        self.skipTest('S146+ connects the found pad by itself: see S151Live.test_search_auto_connects_live')

    def test_saved_pad_connects_learns_and_plays(self):
        self.skipTest('expects SetDebugMode(3, 1, 2); S151 sends 0 (op in the command line): see S151Live')

    def test_bluetooth_already_running_is_left_alone(self):
        self.skipTest('S147 installs into a running ARM926 on purpose (the camera runs it from power on): see S151Live')


class S151Live(t.Gamepad):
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
        for text in ('BTPAD S151', 'cmd 3', 'cmd 1', 'cmd 2', 'arm926 reset=00000000', 'install HIDH926 (ARM926 running) ...', 'install 3',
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
                 (t.row(0, 'GAMEPAD (BLUETOOTH) S151'), t.look('page')),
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
        for text in ('install 3', 'stack log hook 1', 'setsecurity(1,0) ret=',
                     'connect E417D8631040 "8BitDo Pro 2" cod=002508 ...', 'CONFIRM REQUEST', 'ssp confirm ret=2'):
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


class S151Silent(t.Gamepad):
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
