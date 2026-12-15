"""Unicorn behavioural bench for S152-RMT (apps/fwpatch/build_rmt152.py).

What really runs here: the three emitted dispatchers, the compiled C handlers, the STOCK
family-2 key handler 0x101acc7b and the stock key-state publisher 0x101acb5a it tail-calls
(including the real ARM memcpy), and - to check the PC key table - the STOCK key codec 0x10245fd7. Stubbed: the settings getter, the PTP
response and data-send calls, the transport receive-buffer getters, the kernel notify, and the
three fall-through targets (S148 fd_begin2, the S70R 0x94FF begin and data), which must be reached
untouched for every sub-command that is not ours.

The display controller is modelled as a page of registers holding the values the camera showed on
2026-11-15 (docs/11-LUT-LOG-PLUGINS-RU.md, section 15: OSD and live layer 720x480, live buffer
0xED733000) over a framebuffer page filled with a known pattern, so decimation can be checked
byte for byte against the same arithmetic done in Python.

Checks:
   1  build() reproduces the artifact file; the body differs from S148 in exactly three words
   2  FEE6 index 0..3 return the live display registers; index 4 -> 0x201D; gate off -> 0xA001
   3  FEE5 begin accepts a valid request (returns 1, sends no response)
   4  FEE5 begin refuses a bad selector, a step that is not 1/2/4/8, and a row past the plane
   5  FEE5 begin with the gate shut -> 0xA001
   6  FEE5 data, step 1: every byte of every row matches the framebuffer, response geometry right
   7  FEE5 data, col_step 4 / row_step 4: decimated bytes match the Python reference
   8  FEE5 data over 32 KiB -> 0x201D and nothing is sent
   9  FEE5 data with the gate shut after begin -> 0xA001, nothing is sent (revalidation)
  10  FEE5 alpha plane and live Y plane come out of their own registers
  11  FEE5 with the live layer disabled -> 0x201D
  12  FEE8 press OK on the CAMERA's idle state (words 8/9 = 3/0x10000 kept): word 1 bit 0 set,
      the stock family-2 handler copies the state into the store 0xc1f94b84 and notifies;
      release clears the bit and leaves every other word as it was
  13  FEE8 chord: MENU + up set both documented bits at once
  14  FEE8 dials: the signed sub/main deltas land in words 4 and 5; release zeroes them
  15  the stock codec puts every key of the PC table at its (word, mask) when the raw MCU frame
      offset - 8 is set: the PC table and docs/KEYMAP-Z50-RU.md agree
  16  FEE8 bad op -> 0x201D, foreign codec message -> 0x201D and nothing changes; gate off -> 0xA001
  19  every response and data call gets the container (r1) as its transport object, never r0
  17  an unknown sub-command on 0x94FD falls through to S148 fd_begin2 with no response of ours
  18  FEE0 on 0x94FF falls through to the S70R begin and data slots with r2/r3 intact

Usage: python -B test_remote.py [EG1630WI.BIN] [EG1630WL.BIN]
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
import build_rmt152 as rm

S148 = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / 'out' / 'usbw' / 'EG1630WI.BIN')
S152 = Path(sys.argv[2] if len(sys.argv) > 2 else HERE / 'out' / 'usbw' / 'EG1630WL.BIN')
EG_BASE = 0x10020000
LCD = 0x20144000
CTX, STACK, RET = 0xC9400000, 0xC7800000, 0xC7000000
RXBUF, RXCAP = 0xC9600000, 0x7FFF4
OUTBUF, OUTLEN = 0xC7900000, 0xC7900004
KEY_STATE, KEY_STORE, KEY_GLOBALS, KEY_MSG = 0xC25565E8, 0xC1F94B84, 0xC1817134, 0xC18DB06C
# the idle key state read from the camera on 2026-11-16 (S148 FEE2)
CAMERA_IDLE = [0x200, 0, 0, 0, 0, 0, 0, 0, 3, 0x10000, 0, 0]
# the camera's own OSD colour base (docs/11-LUT-LOG-PLUGINS-RU.md section 15); the other three
# are spaced so that no modelled plane, in any bank, overlaps another
FB_OSD_COLOR, FB_OSD_ALPHA, FB_SRC_Y, FB_SRC_UV = 0xED733000, 0xED810000, 0xED8A0000, 0xED940000
W, H = 720, 480
THUMB_RET = b'pG'
SETTING_GET, SEND_RESP, SEND_DATA = 0x10172412, 0x1041998A, 0x104198FC
GET_RXBUF, GET_RXCAP, NOTIFY = 0x10419810, 0x10419824, 0x10172E60
FALLBACK = {'fd_begin2': 0x11E18608, 'ff_begin': 0x11E13D68, 'ff_data': 0x11E13D98}

# camera-verified key bits: name -> (offset in the codec argument, state word, mask)
# the offset is the raw MCU frame offset of docs/KEYMAP-Z50-RU.md minus 8
KEYS = {
    'up': (0x24, 0, 0x20), 'down': (0x25, 0, 0x10), 'left': (0x23, 0, 0x40), 'right': (0x22, 0, 0x80),
    'ok': (0x4A, 1, 0x1), 'menu': (0x43, 1, 0x8000), 'fn1': (0x3B, 0, 0x4000), 'fn2': (0x3C, 2, 0x4000),
    'i': (0x48, 1, 0x400), 'ael': (0x1C, 0, 0x2000), 'iso': (0x16, 1, 0x20000000),
    'expcomp': (0x15, 0, 0x400), 'delete': (0x45, 1, 0x4000), 'rec': (0x09, 1, 0x2000),
    'shutter_half': (0x07, 0, 0x80000000), 'shutter_full': (0x08, 0, 0x40000000),
}
DIALS = {'main': (0x0B, 4), 'sub': (0x0C, 5)}       # camera 2026-11-16: word 4 = main, 5 = sub


def registers(osd=1, src=1, src_format=0x300000):
    r = {
        0x2110: osd, 0x2200: 0x30006, 0x2204: (H << 16) | W, 0x2440: FB_OSD_COLOR,
        0x24C0: FB_OSD_ALPHA, 0x2500: W * 2, 0x2540: W, 0x2400: (H << 16) | W,
        0x0110: src, 0x0200: src_format, 0x0204: (H << 16) | W, 0x0260: 1 << 8,
        0x0240: W, 0x0250: W,
    }
    for bank in range(4):
        r[0x0210 + 4 * bank] = FB_SRC_Y + 0x10000 * bank
        r[0x0220 + 4 * bank] = FB_SRC_UV + 0x10000 * bank
    return r


def pattern(seed, length):
    return bytes((seed + 7 * i + (i >> 5)) & 0xFF for i in range(length))


def reference(plane, first, rows, col_step, row_step, group, stride, groups):
    out = bytearray()
    for r in range(0, rows, row_step):
        row = (first + r) * stride
        for c in range(0, groups, col_step):
            out += plane[row + c * group:row + c * group + group]
    return bytes(out)


class Bench:
    def __init__(self):
        self.image, self.report = rm.build(S148.read_bytes())
        self.layout = {k: int(v, 16) for k, v in self.report['layout'].items()}
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        mu.mem_map(EG_BASE & ~0xFFFFF, (len(self.image) + 0x1FFFFF) & ~0xFFFFF)
        mu.mem_write(EG_BASE, self.image)
        mu.mem_map(0x20140000, 0x10000)                       # display controller
        mu.mem_map(0xC1800000, 0xF00000)                      # key service globals and store
        mu.mem_map(0xC7000000, 0x3000000)                     # stack, stubs, container, rx buffer
        mu.mem_map(0xED700000, 0x400000)                      # the frame buffers
        self.planes = {
            FB_OSD_COLOR: pattern(0x11, W * 2 * H), FB_OSD_ALPHA: pattern(0x55, W * H),
            FB_SRC_Y + 0x10000: pattern(0x99, W * H), FB_SRC_UV + 0x10000: pattern(0xC3, W * H),
        }
        for base, data in self.planes.items():
            mu.mem_write(base, data)
        self.gate = 1
        self.resp = []
        self.sent = []
        self.marks = {}
        self.set_registers(registers())
        mu.mem_write(KEY_GLOBALS, bytes(0x60))                # service idle: no reentry, notify open
        self.idle()
        self.transport = []                                   # r0 of every response / data call

        def ret(value=0):
            mu.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)

        def mark(name):
            self.marks[name] = self.marks.get(name, 0) + 1

        def stub(address, fn):
            mu.mem_write(address, THUMB_RET)
            mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: fn(), begin=address, end=address + 2)

        def on_resp():
            params = struct.unpack('<5I', bytes(mu.mem_read(mu.reg_read(UC_ARM_REG_R3), 20)))
            abort = struct.unpack('<I', bytes(mu.mem_read(mu.reg_read(UC_ARM_REG_SP), 4)))[0]
            self.resp.append((mu.reg_read(UC_ARM_REG_R1), list(params), abort))
            self.transport.append(mu.reg_read(UC_ARM_REG_R0))
            ret(1)

        def on_send():
            source = mu.reg_read(UC_ARM_REG_R1)
            self.transport.append(mu.reg_read(UC_ARM_REG_R0))
            length = mu.reg_read(UC_ARM_REG_R2)
            self.sent.append((source, length, bytes(mu.mem_read(source, length)) if length else b''))
            ret(1)

        stub(SETTING_GET, lambda: ret(self.gate))
        stub(SEND_RESP, on_resp)
        stub(SEND_DATA, on_send)
        stub(GET_RXBUF, lambda: ret(RXBUF))
        stub(GET_RXCAP, lambda: ret(RXCAP))
        stub(NOTIFY, lambda: (mark('notify'), ret(0))[1])
        for name, address in FALLBACK.items():
            stub(address, (lambda n: lambda: (mark(n), self.keep_regs(n))[0])(name))
        mu.hook_add(UC_HOOK_MEM_UNMAPPED, self.on_unmapped)

    def keep_regs(self, name):
        self.marks[name + ':r2r3'] = (self.mu.reg_read(UC_ARM_REG_R2), self.mu.reg_read(UC_ARM_REG_R3))

    def on_unmapped(self, mu, access, address, size, value, user):
        print(f'UNMAPPED pc={mu.reg_read(UC_ARM_REG_PC):#x} addr={address:#x} access={access}')
        return False

    def set_registers(self, values):
        self.mu.mem_write(LCD, bytes(0x4000))
        for offset, value in values.items():
            self.mu.mem_write(LCD + offset, struct.pack('<I', value))

    def call(self, slot, sub, p2=0, p3=0, p4=0, p5=0, length=32):
        mu = self.mu
        mu.mem_write(CTX, struct.pack('<8I', length, 0, 0, sub, p2, p3, p4, p5))
        mu.mem_write(OUTBUF, bytes(8))
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_R0, 0x111)
        mu.reg_write(UC_ARM_REG_R1, CTX)
        mu.reg_write(UC_ARM_REG_R2, OUTBUF)
        mu.reg_write(UC_ARM_REG_R3, OUTLEN)
        mu.reg_write(UC_ARM_REG_LR, RET)
        self.resp.clear()
        self.sent.clear()
        before = dict(self.marks)
        mu.emu_start(self.layout[slot] | 1, RET, count=40_000_000)
        return dict(r0=mu.reg_read(UC_ARM_REG_R0), resp=list(self.resp), sent=list(self.sent),
                    new={k: v for k, v in self.marks.items() if v != before.get(k)})

    def idle(self):
        """the camera's idle key state and the codec's own message, as read on the camera"""
        self.mu.mem_write(KEY_STATE, struct.pack('<12I', *CAMERA_IDLE))
        self.mu.mem_write(KEY_MSG, struct.pack('<4I', 0, KEY_STATE, 0x10245F71, 0x10245F87))

    def codec(self, offset, value):
        """run the stock codec on a key frame with one byte set; returns the decoded state"""
        mu = self.mu
        body = bytearray(0x79)
        body[0x04], body[0x0F], body[offset] = 1, 2, value
        mu.mem_write(OUTBUF + 0x100, bytes(body))
        mu.mem_write(OUTBUF + 0x200, bytes(4))
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_R0, OUTBUF + 0x100)
        mu.reg_write(UC_ARM_REG_R1, 0x79)
        mu.reg_write(UC_ARM_REG_R2, OUTBUF + 0x200)
        mu.reg_write(UC_ARM_REG_LR, RET)
        mu.emu_start(0x10245FD7, RET, count=2_000_000)
        return self.state()

    def state(self, count=12):
        return list(struct.unpack(f'<{count}I', bytes(self.mu.mem_read(KEY_STATE, 4 * count))))

    def store(self, count=12):
        return list(struct.unpack(f'<{count}I', bytes(self.mu.mem_read(KEY_STORE, 4 * count))))


def status(result):
    return result['resp'][0][1][0] if result['resp'] else None


def params(result):
    return result['resp'][0][1] if result['resp'] else None


def main():
    b = Bench()
    checks = []

    def check(name, ok, detail=''):
        checks.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'   {detail}'))

    s148 = S148.read_bytes()
    words = lambda d: struct.unpack(f'<{(len(s148) - 2) // 4}I', d[:len(s148) - 2])
    changed = sum(1 for x, y in zip(words(s148), words(b.image)) if x != y)
    check('1 rebuild == artifact file, 3 body words changed',
          b.image == S152.read_bytes() and changed == 3, f'changed={changed}')

    # ---- 2: FEE6 screen info
    reg = registers()
    info = {i: b.call('fd_begin3', 0xFEE6, i) for i in range(4)}
    want = {
        0: [reg[0x2110], reg[0x2200], reg[0x2204], reg[0x2500]],
        1: [reg[0x2440], reg[0x24C0], reg[0x2540], reg[0x2204]],
        2: [reg[0x0110], reg[0x0200], reg[0x0204], reg[0x0260]],
        3: [reg[0x0210 + 4], reg[0x0220 + 4], reg[0x0240], reg[0x0250]],
    }
    ok = all(status(info[i]) == 0x2001 and params(info[i])[1:] == want[i] for i in range(4))
    check('2 FEE6 returns the live display registers', ok,
          {i: [hex(x) for x in params(info[i])] for i in range(4)})
    bad = b.call('fd_begin3', 0xFEE6, 4)
    b.gate = 0
    shut = b.call('fd_begin3', 0xFEE6, 0)
    b.gate = 1
    check('2b FEE6 bad index -> 0x201D, gate shut -> 0xA001',
          status(bad) == 0x201D and status(shut) == 0xA001, (status(bad), status(shut)))

    # ---- 3..5: FEE5 begin
    begin_ok = b.call('ff_begin3', 0xFEE5, 0 | (2 << 8) | (2 << 16), 0, 32)
    check('3 FEE5 begin accepts a valid request', begin_ok['r0'] == 1 and not begin_ok['resp'],
          begin_ok)
    worst = [b.call('ff_begin3', 0xFEE5, 7, 0, 8),                      # selector 7
             b.call('ff_begin3', 0xFEE5, 0 | (3 << 8), 0, 8),           # col step 3
             b.call('ff_begin3', 0xFEE5, 0, H, 8),                      # first row past the plane
             b.call('ff_begin3', 0xFEE5, 0, 0, 0)]                      # no rows
    check('4 FEE5 begin refuses selector/step/row mistakes',
          all(r['r0'] == 0 and status(r) == 0x201D for r in worst), [status(r) for r in worst])
    b.gate = 0
    shut = b.call('ff_begin3', 0xFEE5, 0, 0, 8)
    b.gate = 1
    check('5 FEE5 begin with the gate shut -> 0xA001', status(shut) == 0xA001, status(shut))

    # ---- 6..7: FEE5 data
    plane = b.planes[FB_OSD_COLOR]
    rows = 16
    data1 = b.call('ff_data3', 0xFEE5, 0, 100, rows)
    expect1 = reference(plane, 100, rows, 1, 1, 4, W * 2, W // 2)
    ok = (len(data1['sent']) == 1 and data1['sent'][0][2] == expect1
          and params(data1)[1:] == [len(expect1), W // 2, rows, 4])
    check('6 FEE5 data, step 1, matches the framebuffer rows', ok,
          None if ok else (params(data1), len(expect1)))
    half = H // 2
    data4 = [b.call('ff_data3', 0xFEE5, 0 | (4 << 8) | (4 << 16), first, half)
             for first in (0, half)]
    expect4 = [reference(plane, first, half, 4, 4, 4, W * 2, W // 2) for first in (0, half)]
    ok = all(len(d['sent']) == 1 and d['sent'][0][2] == e
             and params(d)[1:] == [len(e), 90, half // 4, 4] for d, e in zip(data4, expect4))
    ok = ok and b''.join(d['sent'][0][2] for d in data4) == reference(plane, 0, H, 4, 4, 4, W * 2, W // 2)
    check('7 FEE5 data, col and row step 4: two halves make the whole decimated plane', ok,
          None if ok else ([params(d) for d in data4], [len(e) for e in expect4]))

    # ---- 8..9: refusals in the data slot
    big = b.call('ff_data3', 0xFEE5, 0, 0, H)
    check('8 FEE5 data over 32 KiB -> 0x201D and nothing sent',
          status(big) == 0x201D and not big['sent'] and big['resp'][0][2] == 1, status(big))
    b.gate = 0
    shut = b.call('ff_data3', 0xFEE5, 0, 0, 16)
    b.gate = 1
    check('9 FEE5 data with the gate shut -> 0xA001, nothing sent',
          status(shut) == 0xA001 and not shut['sent'], status(shut))

    # ---- 10..11: the other planes
    alpha = b.call('ff_data3', 0xFEE5, 1 | (2 << 8), 0, 8)
    want_alpha = reference(b.planes[FB_OSD_ALPHA], 0, 8, 2, 1, 1, W, W)
    live = b.call('ff_data3', 0xFEE5, 2 | (2 << 8), 4, 8)
    want_live = reference(b.planes[FB_SRC_Y + 0x10000], 4, 8, 2, 1, 1, W, W)
    check('10 FEE5 alpha and live Y come from their own registers',
          alpha['sent'] and alpha['sent'][0][2] == want_alpha
          and live['sent'] and live['sent'][0][2] == want_live,
          (params(alpha), params(live)))
    b.set_registers(registers(src=0))
    off = b.call('ff_data3', 0xFEE5, 2, 0, 8)
    b.set_registers(registers())
    check('11 live layer disabled -> 0x201D', status(off) == 0x201D, status(off))

    # ---- 12..16: keys
    def key(m0=0, m1=0, m2=0, op=1, sub=0, main_=0):
        return b.call('fd_begin3', 0xFEE8, m0, m1, m2, op | (sub & 0xFF) << 8 | (main_ & 0xFF) << 16)

    def masks(*names):
        m = [0, 0, 0]
        for n in names:
            m[KEYS[n][1]] |= KEYS[n][2]
        return m

    b.idle()
    b.mu.mem_write(KEY_STORE, b'\xEE' * 0x30)
    press = key(*masks('ok'))
    pressed, stored = b.state(), b.store()
    release = key(*masks('ok'), op=2)
    released = b.state()
    want = list(CAMERA_IDLE)
    want[1] |= 1
    check('12 FEE8 press/release on the camera idle state: store, notify, nothing else touched',
          status(press) == 0x2001 and pressed == want and stored == want
          and params(press)[1:] == [want[0], want[1], want[2], KEY_MSG]
          and press['new'].get('notify', 0) == 1
          and status(release) == 0x2001 and released == CAMERA_IDLE and b.store() == CAMERA_IDLE,
          ([hex(x) for x in pressed], [hex(x) for x in released], params(press), press['new']))

    key(*masks('menu', 'up'))
    state = b.state()
    key(*masks('menu', 'up'), op=2)
    check('13 FEE8 chord MENU + up', state[1] == 0x8000 and state[0] == 0x220
          and b.state() == CAMERA_IDLE, [hex(x) for x in state[:3]])

    key(sub=-1, main_=1)                              # param5 byte 1 -> word 4, byte 2 -> word 5
    state = b.state()
    key(op=2)
    check('14 FEE8 dial deltas land in words 4 and 5 as signed values, release zeroes them',
          state[4] == 0xFFFFFFFF and state[5] == 1 and b.state() == CAMERA_IDLE,
          [hex(x) for x in state[:8]])

    failed = []
    for name, (offset, word, mask) in KEYS.items():
        st = b.codec(offset, 1)
        want = [0] * 12
        want[0], want[8] = 0x200, 2                       # the two markers of a key frame
        want[word] |= mask
        if st != want:
            failed.append((name, [hex(x) for x in st], [hex(x) for x in want]))
    for name, (offset, word) in DIALS.items():
        st = b.codec(offset, 0xFF)
        if st[word] != 0xFFFFFFFF:
            failed.append((name, hex(st[word])))
    b.idle()
    check('15 stock codec: every key of the PC table sits at its (word, mask), dials signed',
          not failed, failed)

    bad_op = key(1, op=3)
    b.mu.mem_write(KEY_MSG, struct.pack('<2I', 0, 0xC0000000))
    foreign = key(*masks('menu'))
    untouched = b.state() == CAMERA_IDLE and not foreign['new'].get('notify')
    b.idle()
    b.gate = 0
    shut = key(*masks('ok'))
    b.gate = 1
    check('16 FEE8 bad op / foreign codec message -> 0x201D untouched, gate shut -> 0xA001',
          status(bad_op) == 0x201D and status(foreign) == 0x201D and untouched
          and status(shut) == 0xA001 and b.state() == CAMERA_IDLE,
          (status(bad_op), status(foreign), untouched, status(shut)))

    # ---- 17..18: fall-through
    other = b.call('fd_begin3', 0xFEE4, 0x10172349, 0)
    check('17 unknown sub-command on 0x94FD falls to S148 fd_begin2',
          other['new'].get('fd_begin2', 0) == 1 and not other['resp'], other['new'])
    fee0_begin = b.call('ff_begin3', 0xFEE0, 0xC9000000, 0x100)
    fee0_data = b.call('ff_data3', 0xFEE0, 0xC9000000, 0x100)
    check('18 FEE0 on 0x94FF falls to the S70R slots with r2/r3 intact',
          fee0_begin['new'].get('ff_begin', 0) == 1 and fee0_data['new'].get('ff_data', 0) == 1
          and b.marks.get('ff_begin:r2r3') == (OUTBUF, OUTLEN)
          and b.marks.get('ff_data:r2r3') == (OUTBUF, OUTLEN),
          (fee0_begin['new'], fee0_data['new'], b.marks.get('ff_data:r2r3')))

    check('19 every response and data call got the container (r1), never r0',
          b.transport and all(x == CTX for x in b.transport),
          sorted({hex(x) for x in b.transport}))

    bad = [n for n, ok in checks if not ok]
    print(f'{len(checks) - len(bad)}/{len(checks)} passed')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
