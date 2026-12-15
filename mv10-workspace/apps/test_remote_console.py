"""Mock-camera test for apps/usb/z50_remote.py, the PC side of S152-RMT.

The mock answers FEE5/FEE6/FEE7/FEE8 with exactly the semantics the firmware handlers have
(apps/fwpatch/rmt152.c, proved against the real code in apps/test_remote.py): the geometry comes
from a register page, a slice is decimated out of a plane with the same arithmetic, a slice larger
than 32 KiB is refused with 0x201D, the gate is checked, and a key request sets or clears bits
of a key state that starts as the one read from the camera. FEE2 answers the operation-slot read
the tool does first. Nothing here talks to a camera.

Checks:
   1  info          - identity, geometry and the per-plane request counts printed
   2  screenshot    - a PNG of the whole 720x480 overlay, every pixel from the mock plane
   3  screenshot --layer live / --step 4 - the other layers and decimation
   4  read_plane    - splits into 32 KiB requests and never asks for more than the cap
   5  decimation    - step 2 and 4 match the reference computed here
   6  key           - press sets the MENU mask, release clears it, the camera's idle state survives
   7  key chord     - four keys in one request, masks merged per word
   8  key guarded   - delete/shutter/rec need --yes
   9  dial          - a click per event, signed delta in its byte of param5, released after each
  10  gate shut     - a clean message, not a traceback
  11  overlay off   - a clean message
  12  watch --out-dir - writes the frames it promises
  13  layer both    - the overlay over the colour live view, the live layer (720x404 NV12, as on
                      the camera) 38 rows down, against an expectation derived per output pixel
  14  layer both at step 8 works; --layer live comes out in colour at 720x404 / step
  15  build check   - S148 and revision 1 (EG1630WK) are refused with a clear message and no
                      FEE5/FEE6/FEE8 request reaches them
  16  raw           - WORD=MASK items become the three masks
  17  tap           - two FEE3 writes of a touch event (pressed, then released) to the service's
                      event buffer, each followed by FEE4 on the stock subscriber with that buffer
  18  tap           - outside 720x480 refused; a foreign subscriber refused before any write
  19  touches       - the ring is read oldest first and decoded (place, gesture, direction)
  20  WM            - recognised; tap goes through FEE9 (the service publisher) and is logged
  21  swipe         - touch, 4 slides with direction/distance/previous point, released as a slide;
                      --flick releases as a flick
  22  pinch         - touch, 4 two-finger pinch events spreading (direction 'out'), release
  23  long press    - tap --hold 1200 sends two touch-repeat events while held
  24  shell         - a script of six commands over ONE connection, sleep and comments honoured
  25  shell         - a bad command stops a script, --keep-going goes on

Usage: python -B test_remote_console.py
"""
import contextlib
import io
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'usb'))
import z50_remote as zr

PTP_OK = 0x2001
W, H = 720, 480
LH = 404                                   # live view rows on the camera
OSD_COLOR_BASE, OSD_ALPHA_BASE, SRC_Y_BASE, SRC_UV_BASE = 0xED733000, 0xED810000, 0xED8A0000, 0xED940000
# the idle key state read from the camera on 2026-11-16
CAMERA_IDLE = [0x200, 0, 0, 0, 0, 0, 0, 0, 3, 0x10000, 0, 0]


def pattern(seed, length):
    return bytes((seed + 7 * i + (i >> 5)) & 0xFF for i in range(length))


class MockCam:
    gate = 1
    osd = 1
    src = 1

    def __init__(self):
        self.planes = {0: pattern(0x11, W * 2 * H), 1: pattern(0x55, W * H),
                       2: pattern(0x99, W * LH), 3: pattern(0xC3, W * (LH // 2))}
        # the live layer as on the camera: 720x404 NV12 (chroma rows halved)
        self.shape = {0: (H, W // 2, 4), 1: (H, W, 1), 2: (LH, W, 1), 3: (LH // 2, W // 2, 2)}
        self.stride = {0: W * 2, 1: W, 2: W, 3: W}
        self.state = list(CAMERA_IDLE)
        self.frames = []
        self.slices = []
        self.slot = zr.S152_SLOT
        self.requests = []
        self.ram = {}                       # address -> bytes, for FEE2/FEE0/FEE3
        self.calls = []                     # FEE4 (function, argument, event bytes at call time)
        self.writes = []
        self.poke(zr.TOUCH_LISTENER_SLOT, struct.pack('<I', zr.TOUCH_LISTENER))
        self.poke(zr.TOUCH_COUNTER, struct.pack('<I', 103))
        self.poke(zr.LCD_SRC_POS, struct.pack('<I', 0x00260000))      # as on the camera
        self.touch_log = []                 # events FEE9 published (WM)
        self.poke(zr.TOUCH_EVENT, bytes(4) + struct.pack('<I', 102) + bytes(0x1C)
                  + struct.pack('<I', 1671102) + bytes(0x14))

    def poke(self, addr, data):
        for i, b in enumerate(data):
            self.ram[addr + i] = b

    def peek(self, addr, n):
        return bytes(self.ram.get(addr + i, 0) for i in range(n))

    def write(self, opcode, params, data):
        sub, addr, length = params[0], params[1], params[2]
        if opcode != 0x94FE or sub != zr.FEE3 or length != len(data):
            return (PTP_OK, [0x201D, 0, 0, 0, 0])
        self.poke(addr, data)
        self.writes.append((addr, bytes(data)))
        return (PTP_OK, [PTP_OK, addr, length, 0, 0])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def device_info(self):
        return dict(model='Z 50', version='C2.60 0.76', serial='000000')

    # ---- the three handlers of S152-RMT, in Python
    def send(self, opcode, params=()):
        sub, p2, p3, p4, p5 = (list(params) + [0] * 5)[:5]
        if opcode != 0x94FD:
            return (PTP_OK, [0x201D, 0, 0, 0, 0])
        self.requests.append(sub)
        if sub == zr.FEE2:
            if not self.gate:
                return (PTP_OK, [0xA001, self.gate, p2, 0, 0])
            if p2 == zr.SLOT_FD_BEGIN:
                return (PTP_OK, [PTP_OK, self.slot, 0x1053D67D, 0x1053D675, 0x94FE])
            return (PTP_OK, [PTP_OK] + list(struct.unpack('<4I', self.peek(p2, 16))))
        if sub == zr.FEE9:
            if self.slot != zr.S153_SLOT:
                raise AssertionError('FEE9 sent to a camera without WM')
            e = bytearray(self.peek(zr.TOUCH_EVENT, 0x3C))
            number = struct.unpack('<I', self.peek(zr.TOUCH_COUNTER, 4))[0]
            struct.pack_into('<I', e, 4, number)
            self.poke(zr.TOUCH_EVENT, bytes(e))
            self.touch_log.append(bytes(e))
            if not e[8]:
                self.poke(zr.TOUCH_COUNTER, struct.pack('<I', number + 1))
            return (PTP_OK, [PTP_OK, number, len(self.touch_log), e[9], e[8]])
        if sub == zr.FEE4:
            self.calls.append((p2, p3, self.peek(p3, 0x3C)))
            return (PTP_OK, [PTP_OK, p2, 0, 0, 0])
        if sub in (zr.FEE5, zr.FEE6, zr.FEE8) and self.slot not in (zr.S152_SLOT, zr.S153_SLOT):
            raise AssertionError('an S152 request reached a camera without revision 2')
        if sub == zr.FEE7:
            return (PTP_OK, [PTP_OK, zr.RMT_MAGIC, self.gate, 152, 0])
        if not self.gate:
            return (PTP_OK, [0xA001, self.gate, 0, 0, 0])
        if sub == zr.FEE6:
            table = {
                0: [self.osd, 0x30006, (H << 16) | W, W * 2],
                1: [OSD_COLOR_BASE, OSD_ALPHA_BASE, W, (H << 16) | W],
                2: [self.src, 0x300004, (LH << 16) | W, 1 << 8],
                3: [SRC_Y_BASE + 0x10000, SRC_UV_BASE + 0x10000, W, W],
            }
            if p2 not in table:
                return (PTP_OK, [0x201D, p2, 0, 0, 0])
            return (PTP_OK, [PTP_OK] + table[p2])
        if sub == zr.FEE8:
            op = p5 & 0xFF
            if op not in (1, 2):
                return (PTP_OK, [0x201D, op, 0, 0, 0])
            sign = lambda v: v | 0xFFFFFF00 if v & 0x80 else v
            self.frames.append((op, p2, p3, p4, (p5 >> 8) & 0xFF, (p5 >> 16) & 0xFF))
            for word, mask in enumerate((p2, p3, p4)):
                self.state[word] = self.state[word] | mask if op == 1 else self.state[word] & ~mask
            self.state[4] = sign((p5 >> 8) & 0xFF) if op == 1 else 0
            self.state[5] = sign((p5 >> 16) & 0xFF) if op == 1 else 0
            return (PTP_OK, [PTP_OK, self.state[0], self.state[1], self.state[2], 0xC18DB06C])
        return (PTP_OK, [0x201D, 0, 0, 0, 0])

    def read(self, opcode, params=()):
        sub, request, first, rows = params[0], params[1], params[2], params[3]
        if opcode == 0x94FF and sub == 0xFEE0:
            return self.peek(request, first), (PTP_OK, [PTP_OK, request, first, 0, 0])
        if opcode != 0x94FF or sub != zr.FEE5:
            return b'', (PTP_OK, [0x201D, 0, 0, 0, 0])
        if not self.gate:
            return b'', (PTP_OK, [0xA001, 0, 0, 0, 0])
        selector, col, row = request & 0xFF, (request >> 8) & 0xFF, (request >> 16) & 0xFF
        if selector > 3 or col not in zr.STEPS or row not in zr.STEPS:
            return b'', (PTP_OK, [0x201D, 0, 0, 0, 0])
        if (selector < 2 and not self.osd) or (selector >= 2 and not self.src):
            return b'', (PTP_OK, [0x201D, 0, 0, 0, 0])
        plane_rows, groups, group = self.shape[selector]
        if first >= plane_rows or rows == 0:
            return b'', (PTP_OK, [0x201D, 0, 0, 0, 0])
        rows = min(rows, plane_rows - first)
        out_groups = -(-groups // col)
        out_rows = -(-rows // row)
        total = out_groups * group * out_rows
        if total == 0 or total > zr.MAX_SLICE:
            return b'', (PTP_OK, [0x201D, 0, 0, 0, 0])
        self.slices.append((selector, first, rows, col, row, total))
        plane, stride = self.planes[selector], self.stride[selector]
        out = bytearray()
        for r in range(0, rows, row):
            at = (first + r) * stride
            for c in range(0, groups, col):
                out += plane[at + c * group:at + c * group + group]
        return bytes(out), (PTP_OK, [PTP_OK, len(out), out_groups, out_rows, group])


def reference(plane, stride, first, rows, col_step, row_step, group, groups):
    out = bytearray()
    for r in range(0, rows, row_step):
        at = (first + r) * stride
        for c in range(0, groups, col_step):
            out += plane[at + c * group:at + c * group + group]
    return bytes(out)


def ycc(y, u, v):
    c, d, e = y - 16, u - 128, v - 128
    return [zr.clamp((298 * c + 409 * e + 128) >> 8), zr.clamp((298 * c - 100 * d - 208 * e + 128) >> 8),
            zr.clamp((298 * c + 516 * d + 128) >> 8)]


def live_reference(cam, px, row, step):
    """The colour of the live pixel nearest to (px, row) that a step-decimated read keeps."""
    if not (0 <= px < W and 0 <= row < LH):
        return [0, 0, 0]
    ky, kx = (row // step) * step, (px // step) * step                 # the kept luma sample
    c = max(1, step // 2)
    crow = ((row // 2) // c) * c                                        # NV12: chroma row = row / 2
    ccol = ((px // 2) // c) * c
    uv = cam.planes[3][crow * W + ccol * 2:crow * W + ccol * 2 + 2]
    return ycc(cam.planes[2][ky * W + kx], uv[0], uv[1])


def composite_reference(cam, step):
    """The expected 'both' image, derived per output pixel instead of per request: overlay pixel
    over the colour live pixel at the same place on the screen, the live layer centred (38 rows
    down on a 480-row screen), black where there is no live picture."""
    top = (H - LH) // 2
    pairs, rows = -(-(W // 2) // step), -(-H // step)
    width = pairs * 2
    out = bytearray(width * rows * 3)
    for y in range(rows):
        row = y * step
        for x in range(width):
            pair, half = x // 2, x & 1
            px = 2 * pair * step + half
            at_colour = row * W * 2 + pair * step * 4
            rgb = ycc(cam.planes[0][at_colour + half], cam.planes[0][at_colour + 2],
                      cam.planes[0][at_colour + 3])
            a = cam.planes[1][row * W + (px // step) * step]
            under = live_reference(cam, px, row - top, step)
            at = (y * width + x) * 3
            for channel in range(3):
                out[at + channel] = rgb[channel] if a == 255 else \
                    (rgb[channel] * a + under[channel] * (255 - a)) // 255
    return bytes(out)


def run(cam, argv):
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            sys.argv = ['z50_remote.py'] + argv
            zr.WpdCamera = lambda *a, **k: cam
            zr.main()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else str(e.code)
    return out.getvalue(), code


def main():
    checks = []

    def check(name, ok, detail=''):
        checks.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'   {detail}'))

    tmp = HERE / 'out' / 'remote-selftest'
    tmp.mkdir(parents=True, exist_ok=True)
    cam = MockCam()

    text, code = run(cam, ['info'])
    check('1 info prints identity, geometry and request counts',
          code == 0 and 'Z 50' in text and '720x480' in text and 'plane 0' in text
          and '22 requests' in text, (code, text))

    png = tmp / 'screen.png'
    cam.slices.clear()
    text, code = run(cam, ['screenshot', str(png), '--layer', 'osd', '--quiet'])
    ok = code == 0 and png.exists()
    if ok:
        from PIL import Image
        image = Image.open(png)
        ok = image.size == (W, H)
        if ok:
            expect, width, height = zr.yuv422_to_rgb(cam.planes[0], W // 2, H)
            ok = image.convert('RGB').tobytes() == expect
    check('2 screenshot of the whole overlay matches the plane byte for byte', ok,
          (code, text, png.exists()))

    live = tmp / 'live.png'
    text, code = run(cam, ['screenshot', str(live), '--layer', 'live', '--step', '4', '--quiet'])
    check('3 live layer and step 4', code == 0 and live.exists(), (code, text))

    check('4 every request stays inside the 32 KiB cap and covers the plane',
          all(total <= zr.MAX_SLICE for *_x, total in cam.slices)
          and sum(1 for s in cam.slices if s[0] == 0) == 22, cam.slices[:4])

    cam.slices.clear()
    g = zr.geometry(cam)
    for step in (2, 4):
        blob, groups, rows, group = zr.read_plane(cam, g, 0, step, step)
        want = reference(cam.planes[0], W * 2, 0, H, step, step, 4, W // 2)
        check(f'5 decimation step {step} matches the reference',
              blob == want and groups == -(-(W // 2) // step) and rows == -(-H // step),
              (len(blob), len(want), groups, rows))

    cam.frames.clear()
    text, code = run(cam, ['key', 'menu', '--hold', '1'])
    check('6 key menu: press sets the mask, release clears it, the idle state survives',
          code == 0 and cam.frames == [(1, 0, 0x8000, 0, 0, 0), (2, 0, 0x8000, 0, 0, 0)]
          and '0x00008000' in text and cam.state == CAMERA_IDLE, (code, text, cam.frames))

    cam.frames.clear()
    text, code = run(cam, ['key', 'up', 'ok', 'fn1', 'i', '--hold', '1'])
    check('7 four keys in one request, masks merged per word',
          code == 0 and cam.frames == [(1, 0x4020, 0x401, 0, 0, 0), (2, 0x4020, 0x401, 0, 0, 0)]
          and cam.state == CAMERA_IDLE, (code, cam.frames))

    text, code = run(cam, ['key', 'delete'])
    guarded = code != 0 and 'add --yes' in str(text) + str(code)
    cam.frames.clear()
    text2, code2 = run(cam, ['key', 'delete', '--yes', '--hold', '1'])
    check('8 delete needs --yes', guarded and code2 == 0 and cam.frames[0] == (1, 0, 0x4000, 0, 0, 0),
          (code, text, code2, cam.frames))

    cam.frames.clear()
    text, code = run(cam, ['dial', 'main', '-2'])
    check('9 dial sends a signed click per event and releases',
          code == 0 and cam.frames == [(1, 0, 0, 0, 0xFF, 0), (2, 0, 0, 0, 0, 0)] * 2
          and cam.state == CAMERA_IDLE, (code, cam.frames))

    cam.gate = 0
    text, code = run(cam, ['screenshot', str(png), '--quiet'])
    gate_ok = code != 0 and 'movie' in str(code) + text
    cam.gate = 1
    cam.osd = 0
    text2, code2 = run(cam, ['screenshot', str(png), '--layer', 'osd', '--quiet'])
    cam.osd = 1
    check('10/11 gate shut and overlay off give clean messages',
          gate_ok and code2 != 0 and 'overlay layer is off' in str(code2), (code, code2, text2))

    both = tmp / 'both.png'
    text, code = run(cam, ['screenshot', str(both), '--layer', 'both', '--step', '2', '--quiet'])
    ok = code == 0 and both.exists()
    if ok:
        from PIL import Image
        got = Image.open(both).convert('RGB')
        ok = got.size == (W // 2, H // 2) and got.tobytes() == composite_reference(cam, 2)
    check('13 layer both: overlay over the colour live view placed 38 rows down, per pixel', ok,
          (code, text, both.exists()))

    text, code = run(cam, ['screenshot', str(both), '--layer', 'both', '--step', '8', '--quiet'])
    ok = code == 0
    if ok:
        from PIL import Image
        got = Image.open(both).convert('RGB')
        ok = got.size == (W // 8, H // 8) and got.tobytes() == composite_reference(cam, 8)
    live = tmp / 'live-colour.png'
    text2, code2 = run(cam, ['screenshot', str(live), '--layer', 'live', '--step', '2', '--quiet'])
    if ok and code2 == 0:
        from PIL import Image
        got = Image.open(live).convert('RGB')
        want = bytearray()
        for r in range(0, LH, 2):
            for c in range(0, W, 2):
                want += bytes(live_reference(cam, c, r, 2))
        ok = got.size == (W // 2, LH // 2) and got.tobytes() == bytes(want)
    else:
        ok = False
    check('14 layer both at step 8 works; the live layer alone is in colour at its own size',
          ok, (code, text, code2, text2))

    frames = tmp / 'frames'
    text, code = run(cam, ['watch', '--out-dir', str(frames), '--frames', '2', '--step', '4',
                           '--interval', '0', '--layer', 'osd'])
    check('12 watch --out-dir writes the frames',
          code == 0 and len(list(frames.glob('screen-*.png'))) == 2, (code, text))

    refused = []
    for slot, words in ((0x11E18BC9, 'revision 1'), (0x11E18609, 'S148')):
        cam.slot = slot
        cam.requests.clear()
        text, code = run(cam, ['info'])
        refused.append(code != 0 and words in str(code) and 'EG1630WL' in str(code)
                       and set(cam.requests) == {zr.FEE2})
    cam.slot = zr.S152_SLOT
    check('15 S148 and revision 1 are refused before any S152 request', all(refused), refused)

    cam.frames.clear()
    text, code = run(cam, ['raw', '1=8000', '0=20', '2=4000', '--hold', '1'])
    bad_raw, code2 = run(cam, ['raw', '5=1'])
    check('16 raw WORD=MASK becomes the three masks',
          code == 0 and cam.frames[0] == (1, 0x20, 0x8000, 0x4000, 0, 0) and code2 != 0,
          (code, cam.frames, code2))

    cam.writes.clear()
    cam.calls.clear()
    text, code = run(cam, ['tap', '28', '148', '--hold', '1'])
    ev = [w[1] for w in cam.writes]
    ok = (code == 0 and [w[0] for w in cam.writes] == [zr.TOUCH_EVENT] * 2
          and [c[:2] for c in cam.calls] == [(zr.TOUCH_LISTENER, zr.TOUCH_EVENT)] * 2
          and [c[2] for c in cam.calls] == ev and len(ev) == 2
          and zr.decode_touch(ev[0])['down'] and not zr.decode_touch(ev[1])['down']
          and all(zr.decode_touch(e)['gesture'] == 'touch' and (zr.decode_touch(e)['x'],
                  zr.decode_touch(e)['y']) == (28, 148) and zr.decode_touch(e)['number'] == 103
                  for e in ev))
    check('17 tap: pressed then released event, each handed to the stock subscriber', ok,
          (code, text, [c[:2] for c in cam.calls]))

    cam.writes.clear()
    text, code = run(cam, ['tap', '720', '10'])
    outside = code != 0 and not cam.writes
    cam.poke(zr.TOUCH_LISTENER_SLOT, struct.pack('<I', 0x10000001))
    text2, code2 = run(cam, ['tap', '10', '10'])
    cam.poke(zr.TOUCH_LISTENER_SLOT, struct.pack('<I', zr.TOUCH_LISTENER))
    check('18 tap outside the panel or with a foreign subscriber is refused before writing',
          outside and code2 != 0 and 'subscriber' in str(code2) and not cam.writes,
          (code, code2, cam.writes))

    ring = bytearray(0x3C * 100)
    for i, (down, gesture, direction, x, y) in enumerate(
            [(1, 1, 0, 563, 337), (1, 2, 5, 380, 340), (0, 3, 5, 68, 400)]):
        e = bytearray(0x3C)
        struct.pack_into('<I', e, 4, 3)
        e[8], e[9], e[10] = down, gesture, direction
        struct.pack_into('<HH', e, 0x12, x, y)
        struct.pack_into('<IHH', e, 0x24, 1587412 + i, 563, 337)
        ring[i * 0x3C:(i + 1) * 0x3C] = e
    cam.poke(zr.TOUCH_RING, bytes(ring))
    cam.poke(zr.TOUCH_STATE, bytes([0, 0, 0, 0, 0, 3, 0, 0]) + bytes(8))
    text, code = run(cam, ['touches', '--last', '5'])
    lines = text.strip().splitlines()
    check('19 touches: ring oldest first, place, gesture and direction decoded',
          code == 0 and len(lines) == 3 and 'touch' in lines[0] and '(563,337)' in lines[0]
          and 'slide' in lines[1] and 'flick' in lines[2] and 'left from (563,337)' in lines[2],
          (code, text))

    # ---- 20..25: WM, gestures, shell
    decode = zr.decode_touch
    cam.slot = zr.S153_SLOT
    cam.touch_log.clear()
    cam.calls.clear()
    text, code = run(cam, ['tap', '100', '200', '--hold', '1'])
    log = [decode(e) for e in cam.touch_log]
    check('20 WM: tap goes through FEE9 and is logged, not through FEE4',
          code == 0 and 'FEE9' in text and not cam.calls and [t['down'] for t in log] == [True, False]
          and all((t['x'], t['y'], t['gesture']) == (100, 200, 'touch') for t in log)
          and log[0]['number'] == log[1]['number'], (code, text, log))

    cam.touch_log.clear()
    text, code = run(cam, ['swipe', '560', '330', '80', '330', '--ms', '1'])
    log = [decode(e) for e in cam.touch_log]
    slides = log[1:-1]
    ok = (code == 0 and len(log) == 6 and log[0]['gesture'] == 'touch' and log[0]['down']
          and [t['gesture'] for t in slides] == ['slide'] * 4 and all(t['down'] for t in slides)
          and all(t['direction'] == 'left' and t['start'] == (560, 330) for t in slides)
          and [t['x'] for t in slides] == [440, 320, 200, 80]
          and struct.unpack_from('<I', cam.touch_log[2], 0x20)[0] == 240
          and struct.unpack_from('<HH', cam.touch_log[2], 0x30) == (440, 330)
          and not log[-1]['down'] and log[-1]['gesture'] == 'slide' and log[-1]['x'] == 80)
    cam.touch_log.clear()
    text2, code2 = run(cam, ['swipe', '300', '100', '300', '400', '--ms', '1', '--flick'])
    last = decode(cam.touch_log[-1])
    check('21 swipe: touch, 4 slides, released as a slide; --flick ends as a flick down',
          ok and code2 == 0 and last['gesture'] == 'flick' and last['direction'] == 'down',
          (code, text, log, code2, last))

    cam.touch_log.clear()
    text, code = run(cam, ['pinch', '360', '240', '100', '400', '--ms', '1'])
    log = [decode(e) for e in cam.touch_log]
    pinches = log[1:-1]
    check('22 pinch: touch, 4 two-finger events spreading out, release',
          code == 0 and len(log) == 6 and [t['gesture'] for t in pinches] == ['pinch'] * 4
          and all(t['direction'] == 'out' and t['second'] for t in pinches)
          and pinches[-1]['x'] == 160 and pinches[-1]['second'] == (560, 240)
          and not log[-1]['down'], (code, text, log))

    cam.touch_log.clear()
    text, code = run(cam, ['tap', '50', '50', '--hold', '1200'])
    log = [decode(e) for e in cam.touch_log]
    check('23 long press: two touch-repeat events while held',
          code == 0 and [t['gesture'] for t in log] == ['touch', 'repeat', 'repeat', 'touch']
          and [t['down'] for t in log] == [True, True, True, False], (code, log))

    script = tmp / 'commands.txt'
    script.write_text('# a menu round trip\nkey menu --hold 1\nsleep 0.01\ntap 28 148 --hold 1\n'
                      'key down --hold 1\nscreenshot "' + str(tmp / 'shell.png') + '" --layer osd --step 8 --quiet\n'
                      'key half --hold 1\n', encoding='utf-8')
    opened = []
    real = zr.WpdCamera

    def counting(*args, **kwargs):
        opened.append(1)
        return cam
    cam.frames.clear()
    cam.touch_log.clear()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        sys.argv = ['z50_remote.py', 'shell', '--script', str(script)]
        zr.WpdCamera = counting
        try:
            zr.main()
            code = 0
        except SystemExit as e:
            code = e.code
    zr.WpdCamera = real
    check('24 shell: five commands and a sleep over one connection',
          code in (0, None) and len(opened) == 1 and len(cam.frames) == 6 and len(cam.touch_log) == 2
          and (tmp / 'shell.png').exists(), (code, len(opened), cam.frames, out.getvalue()))

    script.write_text('key menu --hold 1\nkey nosuchkey\nkey half --hold 1\n', encoding='utf-8')
    cam.frames.clear()
    text, code = run(cam, ['shell', '--script', str(script)])
    stopped = code != 0 and len(cam.frames) == 2
    cam.frames.clear()
    text2, code2 = run(cam, ['shell', '--script', str(script), '--keep-going'])
    check('25 shell: a bad command stops a script, --keep-going goes on',
          stopped and code2 in (0, None) and len(cam.frames) == 4, (code, text, code2, text2, cam.frames))
    cam.slot = zr.S152_SLOT

    bad = [n for n, ok in checks if not ok]
    print(f'{len(checks) - len(bad)}/{len(checks)} passed')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
