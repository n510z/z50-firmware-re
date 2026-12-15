"""Unicorn bench for touch from the PC: the S153-TCH handler (apps/fwpatch/build_rmt153.py) and the
FEE4 path the PC already uses on WL.

What really runs: the emitted FEE9 dispatcher, the compiled rmt_touch, the STOCK touch publisher
0x10214634 (subscriber loop), the STOCK touch log 0x1021472a (100-entry ring, real memcpy), and the
STOCK subscriber chain 0x10058d97 -> 0x1005d99e -> 0x10099f09 -> 0x100910d4 -> 0x1015c87e ->
0x10208d16. Stubbed: the gate getter, the PTP response, the kernel lock/unlock wrappers
(0x10172f44/0x10172f3e for the service lock, 0x1015c74a/0x1015c74e for the subscriber's own), the
interface-object getter 0x100e6208, the final interface call through [object+0x50], and the WL
dispatcher the new one falls through to. The runtime pointers of the subscriber chain are the ones
read from the camera on 2026-11-16 ([0xc181b1c4] = 0xc181b96c, [0xc181b96c+0xc] = 0x10099f09).

Checks:
   1  build() reproduces the artifact; exactly one body word differs from WL
   2  FEE9 press: the service lock taken and released once, the subscriber called once with the
      event buffer, the event logged with the service's number, counter unchanged, response OK
   3  FEE9 release: logged, counter + 1, the next press gets the new number
   4  the full stock chain: FEE9 -> publisher -> real subscriber 0x10058d97 -> ... -> the interface
      call receives the event buffer, bytes unchanged
   5  the FEE4 path of WL (subscriber called directly) reaches the same interface call
   6  refusals (gesture 0 and 11, down 2, x 720, y 480, second finger outside, foreign service,
      other panel size, gate shut): nothing published, nothing logged, counter unchanged
   7  the real log wraps at 100: after 105 events it holds 100, oldest first starting at #5
   8  FEE6 / FEE8 / FEE7 fall through to the WL dispatcher with r2/r3 intact; FEE9 does not
   9  every response gets the container (r1)

Usage: python -B test_touch.py [EG1630WL.BIN] [EG1630WM.BIN]
"""
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE / 'fwpatch'))
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_rmt153 as tch

WL = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / 'out' / 'usbw' / 'EG1630WL.BIN')
WM = Path(sys.argv[2] if len(sys.argv) > 2 else HERE / 'out' / 'usbw' / 'EG1630WM.BIN')
EG_BASE = 0x10020000
THUMB_RET = b'pG'
CTX, STACK, RET = 0xC9400000, 0xC7800000, 0xC7000000
OUTBUF, OUTLEN = 0xC7900000, 0xC7900004
SETTING_GET, SEND_RESP = 0x10172412, 0x1041998A
SVC_LOCK, SVC_UNLOCK = 0x10172F44, 0x10172F3E
SUB_LOCK, SUB_UNLOCK, GUI_OBJECT = 0x1015C74A, 0x1015C74E, 0x100E6208
WL_DISPATCH = 0x11E18BC4
OBJ, EVENT, COUNTER = 0xC1F94E88, 0xC1F94F04, 0xC1F95018
STATE, RING = 0xC18171A4, 0xC1F95130
LISTENER = 0x10058D97
GUI = 0xC8000000                                   # the modelled interface object
GUI_CALL = 0xC7A00001                              # [GUI + 0x50]: the call that gets the event
SUB_STUB = 0xC7A00011                              # a recording subscriber


def event(down=1, gesture=1, direction=0, x=28, y=148, x0=None, y0=None, second=(0, 0), stamp=1000):
    e = bytearray(0x3C)
    e[8], e[9], e[10], e[11] = down, gesture, direction, 1 if down else 0
    struct.pack_into('<HHH', e, 0x10, 0x50 if down else 0, x, y)
    struct.pack_into('<HH', e, 0x1A, *second)
    struct.pack_into('<IHH', e, 0x24, stamp, x if x0 is None else x0, y if y0 is None else y0)
    return bytes(e)


class Bench:
    def __init__(self, image):
        self.image = image
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        mu.mem_map(EG_BASE & ~0xFFFFF, (len(image) + 0x1FFFFF) & ~0xFFFFF)
        mu.mem_write(EG_BASE, image)
        mu.mem_map(0xC1800000, 0x1000000)          # service objects, ring, subscriber chain
        mu.mem_map(0xC7000000, 0x3000000)          # stack, stubs, container
        self.calls = {}
        self.resp, self.transport, self.gui, self.subs = [], [], [], []
        self.gate = 1

        def ret(value=0):
            mu.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)

        def count(name):
            self.calls[name] = self.calls.get(name, 0) + 1

        def stub(address, fn):
            mu.mem_write(address & ~1, THUMB_RET)
            mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: fn(), begin=address & ~1, end=(address & ~1) + 2)

        def on_resp():
            params = struct.unpack('<5I', bytes(mu.mem_read(mu.reg_read(UC_ARM_REG_R3), 20)))
            self.resp.append(list(params))
            self.transport.append(mu.reg_read(UC_ARM_REG_R0))
            ret(1)

        def on_gui():
            p = mu.reg_read(UC_ARM_REG_R0)
            self.gui.append((p, bytes(mu.mem_read(p, 0x3C))))
            ret(0)

        def on_sub():
            p = mu.reg_read(UC_ARM_REG_R0)
            self.subs.append((p, bytes(mu.mem_read(p, 0x3C))))
            ret(0)

        stub(SETTING_GET, lambda: ret(self.gate))
        stub(SEND_RESP, on_resp)
        for name, address in (('svc_lock', SVC_LOCK), ('svc_unlock', SVC_UNLOCK),
                              ('sub_lock', SUB_LOCK), ('sub_unlock', SUB_UNLOCK)):
            stub(address, (lambda n: lambda: (count(n), ret(0)))(name))
        stub(GUI_OBJECT, lambda: (count('gui_object'), ret(GUI)))
        stub(GUI_CALL, on_gui)
        stub(SUB_STUB, on_sub)
        stub(WL_DISPATCH, lambda: (count('wl'), self.keep()))
        mu.hook_add(UC_HOOK_MEM_UNMAPPED, self.unmapped)
        self.reset()

    def keep(self):
        self.calls['wl:r2r3'] = (self.mu.reg_read(UC_ARM_REG_R2), self.mu.reg_read(UC_ARM_REG_R3))

    def unmapped(self, mu, access, address, size, value, user):
        print(f'UNMAPPED pc={mu.reg_read(UC_ARM_REG_PC):#x} addr={address:#x}')
        return False

    def reset(self, subscriber=SUB_STUB):
        """The touch service as read on the camera: TPIS object, 720x480, empty log."""
        w = self.mu.mem_write
        w(OBJ, struct.pack('<3I', 0x01000147, 0x53495054, 0x00474C46))
        w(OBJ + 0x70, struct.pack('<3I', subscriber, 0, 0))
        w(EVENT, bytes(0x3C * 3))
        w(COUNTER, struct.pack('<3I', 0x66, 720, 480))
        w(STATE, bytes(0x30))
        w(RING, bytes(0x3C * 100))
        # the subscriber chain's runtime pointers, as on the camera
        w(0xC181B090 + 0x134, struct.pack('<I', 0xC181B96C))
        w(0xC181B96C, struct.pack('<4I', 0xC181B090, 0x1006AF27, 0x1006AF9D, 0x10099F09))
        w(0xC1F96E88, bytes(8))
        w(GUI + 0x50, struct.pack('<I', GUI_CALL))
        self.calls.clear()
        self.subs.clear()
        self.gui.clear()

    def run(self, start, r0=0, r1=CTX):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_R0, r0)
        mu.reg_write(UC_ARM_REG_R1, r1)
        mu.reg_write(UC_ARM_REG_R2, OUTBUF)
        mu.reg_write(UC_ARM_REG_R3, OUTLEN)
        mu.reg_write(UC_ARM_REG_LR, RET)
        self.resp.clear()
        mu.emu_start(start | 1, RET, count=5_000_000)

    def fee(self, sub, ev=None):
        if ev is not None:
            self.mu.mem_write(EVENT, ev)
        self.mu.mem_write(CTX, struct.pack('<8I', 32, 0, 0, sub, 0, 0, 0, 0))
        self.run(self.layout['fd_begin4'])
        return self.resp[0] if self.resp else None

    def word(self, address):
        return struct.unpack('<I', bytes(self.mu.mem_read(address, 4)))[0]

    def ring(self):
        count, start = struct.unpack('<bb', bytes(self.mu.mem_read(STATE + 1, 2)))
        data = bytes(self.mu.mem_read(RING, 0x3C * 100))
        order = range(start, start + count) if count >= 100 else range(count)
        return [data[(i % 100) * 0x3C:(i % 100) * 0x3C + 0x3C] for i in order]


def main():
    wl = WL.read_bytes()
    image, report = tch.build(wl)
    b = Bench(image)
    b.layout = {k: int(v, 16) for k, v in report['layout'].items()}
    checks = []

    def check(name, ok, detail=''):
        checks.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'   {detail}'))

    n = (len(wl) - 2) // 4
    words = lambda d: struct.unpack(f'<{n}I', d[:n * 4])
    changed = sum(1 for x, y in zip(words(wl), words(image)) if x != y)
    check('1 rebuild == artifact, one body word differs from WL',
          (not WM.exists() or image == WM.read_bytes()) and changed == 1, (changed, WM.exists()))

    press = b.fee(0xFEE9, event(1))
    logged = b.ring()
    ok = (press and press[0] == 0x2001 and press[1] == 0x66 and press[2] == 1
          and b.calls.get('svc_lock') == 1 and b.calls.get('svc_unlock') == 1
          and [p for p, _ in b.subs] == [EVENT] and len(logged) == 1
          and struct.unpack_from('<I', logged[0], 4)[0] == 0x66 and logged[0][8:] == event(1)[8:]
          and b.word(COUNTER) == 0x66)
    check('2 FEE9 press: lock, one subscriber call, logged with the service number', ok,
          (press, b.calls, len(logged), hex(b.word(COUNTER))))

    release = b.fee(0xFEE9, event(0))
    again = b.fee(0xFEE9, event(1, x=100, y=100))
    check('3 FEE9 release: logged, counter + 1, the next press gets the new number',
          release and release[0] == 0x2001 and release[1] == 0x66 and again[1] == 0x67
          and len(b.ring()) == 3 and b.word(COUNTER) == 0x67, (release, again, hex(b.word(COUNTER))))

    b.reset(subscriber=LISTENER)
    ev = event(1, x=300, y=200)
    full = b.fee(0xFEE9, ev)
    check('4 full stock chain: FEE9 -> publisher -> 0x10058d97 ... -> interface call gets the event',
          full and full[0] == 0x2001 and [p for p, _ in b.gui] == [EVENT]
          and b.gui[0][1][8:] == ev[8:] and b.calls.get('sub_lock') == 1
          and b.calls.get('sub_unlock') == 1 and b.calls.get('gui_object') == 1,
          (full, b.gui, b.calls))

    b.reset()
    b.mu.mem_write(EVENT, event(1, x=28, y=148))
    b.run(LISTENER, r0=EVENT)
    check('5 the WL FEE4 path (subscriber called directly) reaches the same interface call',
          [p for p, _ in b.gui] == [EVENT] and b.calls.get('sub_lock') == 1, (b.gui, b.calls))

    b.reset()
    bad = {'gesture 0': event(gesture=0), 'gesture 11': event(gesture=11), 'down 2': event(down=2),
           'x 720': event(x=720), 'y 480': event(y=480),
           'pinch second finger outside': event(gesture=8, second=(10, 480))}
    results = {}
    for name, e in bad.items():
        results[name] = b.fee(0xFEE9, e)
    b.mu.mem_write(OBJ + 4, b'XXXX')
    results['foreign service'] = b.fee(0xFEE9, event())
    b.reset()
    b.mu.mem_write(COUNTER + 4, struct.pack('<I', 1024))
    results['panel 1024'] = b.fee(0xFEE9, event())
    b.reset()
    b.gate = 0
    results['gate'] = b.fee(0xFEE9, event())
    b.gate = 1
    ok = (all(r and r[0] == 0x201D for k, r in results.items() if k != 'gate')
          and results['gate'][0] == 0xA001 and not b.subs and not b.ring()
          and b.word(COUNTER) == 0x66 and not b.calls.get('svc_lock'))
    check('6 refusals: nothing published, nothing logged, counter unchanged', ok,
          {k: hex(r[0]) if r else None for k, r in results.items()})

    b.reset()
    for i in range(105):
        b.fee(0xFEE9, event(0, x=i, y=1))
    ring = b.ring()
    check('7 the real log wraps at 100: 100 entries, oldest first from #5',
          len(ring) == 100 and struct.unpack_from('<H', ring[0], 0x12)[0] == 5
          and struct.unpack_from('<H', ring[-1], 0x12)[0] == 104, (len(ring), ring[0][0x12:0x14].hex()))

    b.reset()
    falls = {}
    for sub in (0xFEE6, 0xFEE8, 0xFEE7):
        b.calls.clear()
        b.fee(sub)
        falls[hex(sub)] = (b.calls.get('wl', 0), b.calls.get('wl:r2r3'))
    b.calls.clear()
    b.fee(0xFEE9, event())
    check('8 FEE6/FEE8/FEE7 reach the WL dispatcher with r2/r3 intact; FEE9 does not',
          all(v == (1, (OUTBUF, OUTLEN)) for v in falls.values()) and not b.calls.get('wl'), falls)

    check('9 every response got the container (r1)', b.transport and all(x == CTX for x in b.transport),
          sorted({hex(x) for x in b.transport}))

    bad_checks = [name for name, ok in checks if not ok]
    print(f'{len(checks) - len(bad_checks)}/{len(checks)} passed')
    return 1 if bad_checks else 0


if __name__ == '__main__':
    sys.exit(main())
