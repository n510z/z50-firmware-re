# SPDX-License-Identifier: GPL-3.0-or-later
"""Z50 remote control over USB: see the camera screen on the PC and press its keys.

Needs S152-RMT revision 2 on the camera (apps/fwpatch/build_rmt152.py -> out/usbw/EG1630WL.BIN)
and the camera in movie mode with USB set to MTP/PTP. Transport: emulator/tools/z50_usb/z50_ptp.py.
Before anything else the tool reads the 0x94FD operation slot (FEE2) and refuses to talk to S148
or to revision 1 (EG1630WK), which answers through the wrong transport object.

  python -B z50_remote.py info                      identity, display geometry, plane sizes
  python -B z50_remote.py screenshot out.png        the whole screen, menus and NKA apps included
  python -B z50_remote.py screenshot out.png --step 4 --layer osd
  python -B z50_remote.py watch --step 4            a window that refreshes and takes the keyboard
  python -B z50_remote.py watch --step 4 --out-dir frames   the same without tkinter: PNG per frame
  python -B z50_remote.py key menu                  press and release MENU
  python -B z50_remote.py key up ok --hold 120      a chord: both keys down, then both up
  python -B z50_remote.py dial main 3               three clicks of the main dial to the right
  python -B z50_remote.py raw 1=8000 --hold 80      any bits of key-state words 0..2 (WORD=MASK)
  python -B z50_remote.py tap 28 148                touch the screen at x=28 y=148 (720x480)
  python -B z50_remote.py touches --last 10         the last touches: place and gesture
  python -B z50_remote.py touches --follow          print touches as they happen
  python -B z50_remote.py swipe 560 330 70 400      slide a finger left (--flick: a quick flick)
  python -B z50_remote.py pinch 360 240 100 400     two fingers from 100 to 400 px apart (zoom in)
  python -B z50_remote.py tap 360 240 --hold 1500   a long press (touch-repeat events while held)
  python -B z50_remote.py shell                     one connection, many commands (stdin or --script)

Layers: 0 = the interface overlay the camera draws (menus, NKA applications), 1 = its alpha,
2 = the live-view luma, 3 = its chroma. A screenshot takes the overlay over the live view.

Keys are the camera's own key state: the firmware sets (press) or clears (release) the requested
bits of the live state 0xc25565e8 - what NKA applications read - and hands the codec's own message
to the stock key service, so the camera menu reacts exactly as to the real buttons. On the camera
(2026-11-16) this opened and closed the menu.
"""
import argparse
import math
import shlex
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools/z50_usb')
from z50_ptp import WpdCamera, PtpError, PTP_OK

FEE2, FEE5, FEE6, FEE7, FEE8 = 0xFEE2, 0xFEE5, 0xFEE6, 0xFEE7, 0xFEE8
# the 0x94FD begin slot of the operation table tells which build is on the camera
SLOT_FD_BEGIN = 0x11387FF0
BUILDS = {0x11E18E01: 'S153-TCH (EG1630WM)', 0x11E18BC5: 'S152-RMT revision 2 (EG1630WL)',
          0x11E18BC9: 'S152-RMT revision 1 (EG1630WK)', 0x11E18609: 'S148-USBW (EG1630WI)'}
S152_SLOT = 0x11E18BC5
S153_SLOT = 0x11E18E01                              # WM: WL + FEE9 touch through the service
FEE9 = 0xFEE9
LCD_SRC_POS = 0x20144600                            # live layer position on the screen: y << 16 | x
QUOTES = ('"', "'")
PRESS, RELEASE = 1, 2
FEE3, FEE4 = 0xFEE3, 0xFEE4

# Touch panel (camera 2026-11-16, docs/04-USB-RU.md section 8.8). The touch-panel service (TPIS)
# publishes a 0x3C-byte event to its subscribers; the single one is the interface listener.
TOUCH_OBJ = 0xC1F94E88                  # service object; +0x70 = subscriber 1
TOUCH_LISTENER_SLOT = TOUCH_OBJ + 0x70
TOUCH_LISTENER = 0x10058D97             # stock subscriber (Thumb), takes r0 = event
TOUCH_EVENT = 0xC1F94F04                # the service's own "current event" output buffer
TOUCH_STATE = 0xC18171A0                # +5 ring count, +6 ring start
TOUCH_RING, TOUCH_RING_LEN = 0xC1F95130, 100
TOUCH_W, TOUCH_H = 720, 480
TOUCH_COUNTER = 0xC1F95018              # the service's touch number (+1 after each release)
TOUCH_VIA_SERVICE = {}                  # id(cam) -> True when WM's FEE9 is there
GESTURES = ('none', 'touch', 'slide', 'flick', 'repeat', 'slide-hold', '1-point', '2-point',
            'pinch', 'cancel', 'error')
DIRECTIONS = ('', 'right', 'down-right', 'down', 'down-left', 'left', 'up-left', 'up', 'up-right',
              'in', 'out')
RMT_MAGIC = 0x32535755                              # 'UWS2', the S148/S152 identity word
OK = 0x2001
MAX_SLICE = 0x8000
OSD_COLOR, OSD_ALPHA, SRC_Y, SRC_UV = 0, 1, 2, 3
STEPS = (1, 2, 4, 8)

# name -> (key-state word, mask). The bits of the arrows, OK and MENU are camera-verified
# (docs/KEYMAP-Z50-RU.md); apps/test_remote.py runs the stock codec to confirm every mask here
# sits where the raw MCU frame offset - 8 puts it.
KEYS = {
    'up': (0, 0x20), 'down': (0, 0x10), 'left': (0, 0x40), 'right': (0, 0x80),
    'ok': (1, 0x1), 'menu': (1, 0x8000), 'fn1': (0, 0x4000), 'fn2': (2, 0x4000),
    'i': (1, 0x400), 'ael': (0, 0x2000), 'iso': (1, 0x20000000), 'expcomp': (0, 0x400),
    'delete': (1, 0x4000), 'rec': (1, 0x2000), 'half': (0, 0x80000000), 'shutter': (0, 0x40000000),
}
# bit position of the signed delta in param5: byte 1 -> state word 4 = MAIN (rear) dial,
# byte 2 -> word 5 = SUB (front) dial; camera 2026-11-16: main moved 1/30 -> 1/40, sub F1.8 -> F2 in M
DIALS = {'main': 8, 'sub': 16}
GUARDED = {'delete', 'shutter', 'rec'}              # these act on the card or take a picture


class RemoteError(RuntimeError):
    pass


# ---------------------------------------------------------------- transport
def _params(resp, what):
    code, params = resp
    if code != PTP_OK:
        raise PtpError(code, params)
    if not params:
        raise RemoteError(f'{what}: empty response')
    if params[0] != OK:
        hint = {0xA001: ' (movie gate: put the camera in movie mode)',
                0x201D: ' (bad parameter)', 0x2007: ' (the camera refused to send the data)'}
        raise RemoteError(f'{what}: status 0x{params[0]:04X}' + hint.get(params[0], ''))
    return params


def require_build(cam):
    """Refuse anything but revision 2: revision 1 aborts every FEE5/FEE6/FEE8 transaction."""
    slot = _params(cam.send(0x94FD, (FEE2, SLOT_FD_BEGIN, 0, 0, 0)), 'FEE2 operation slot')[1]
    TOUCH_VIA_SERVICE[id(cam)] = slot == S153_SLOT
    if slot not in (S152_SLOT, S153_SLOT):
        name = BUILDS.get(slot, f'an unknown build (0x94FD slot {slot:#010x})')
        hint = (' - it answers through the wrong transport object; flash EG1630WL'
                if slot == 0x11E18BC9 else ' - flash apps/out/usbw/EG1630WL.BIN')
        raise RemoteError(f'the camera runs {name}{hint}')
    return slot


def info_word(cam, index):
    return _params(cam.send(0x94FD, (FEE6, index, 0, 0, 0)), f'FEE6 {index}')[1:]


def geometry(cam):
    """The live display geometry, straight out of the controller registers."""
    osd = info_word(cam, 0)
    osd_planes = info_word(cam, 1)
    src = info_word(cam, 2)
    src_planes = info_word(cam, 3)
    g = dict(osd_enabled=bool(osd[0] & 1), osd_format=osd[1],
             osd_w=osd[2] & 0xFFFF, osd_h=(osd[2] >> 16) & 0xFFFF, osd_color_stride=osd[3] & 0xFFFF,
             osd_color=osd_planes[0], osd_alpha=osd_planes[1], osd_alpha_stride=osd_planes[2] & 0xFFFF,
             src_enabled=bool(src[0] & 1), src_format=src[1],
             src_w=src[2] & 0xFFFF, src_h=(src[2] >> 16) & 0xFFFF, src_bank=(src[3] >> 8) & 3,
             src_y=src_planes[0], src_uv=src_planes[1],
             src_y_stride=src_planes[2] & 0xFFFF, src_uv_stride=src_planes[3] & 0xFFFF)
    g['src_uv_h'] = g['src_h'] // 2 if (g['src_format'] & 0xFF) == 4 else g['src_h']
    # where the live layer sits on the screen: LCD +0x0600 = y << 16 | x (camera 2026-11-16:
    # 0x00260000 = 38 rows down for the 720x404 live view on the 720x480 screen); centred if unreadable
    try:
        position = struct.unpack('<I', read_ram(cam, LCD_SRC_POS, 4))[0]
        g['src_x0'], g['src_y0'] = position & 0xFFFF, position >> 16
    except (RemoteError, PtpError):
        g['src_x0'] = max(0, (g['osd_w'] - g['src_w']) // 2)
        g['src_y0'] = max(0, (g['osd_h'] - g['src_h']) // 2)
    return g


def plane_shape(g, selector):
    """(rows, groups, bytes per group) of one plane, as the firmware computes them."""
    if selector == OSD_COLOR:
        return g['osd_h'], g['osd_w'] // 2, 4
    if selector == OSD_ALPHA:
        return g['osd_h'], g['osd_w'], 1
    if selector == SRC_Y:
        return g['src_h'], g['src_w'], 1
    if selector == SRC_UV:
        return g['src_uv_h'], g['src_w'] // 2, 2
    raise RemoteError(f'unknown plane {selector}')


def read_slice(cam, selector, first, rows, col_step, row_step):
    request = selector | (col_step << 8) | (row_step << 16)
    data, resp = cam.read(0x94FF, (FEE5, request, first, rows, 0))
    params = _params(resp, f'FEE5 plane {selector} row {first}')
    if len(data) != params[1]:
        raise RemoteError(f'FEE5: {len(data)} bytes arrived, {params[1]} announced')
    return data, params[2], params[3], params[4]    # groups per row, rows, bytes per group


def read_plane(cam, g, selector, col_step=1, row_step=1, progress=None):
    """-> (bytes, groups per row, rows, bytes per group), in as few requests as the 32 KiB cap allows."""
    rows, groups, group = plane_shape(g, selector)
    out_groups = -(-groups // col_step)
    per_row = out_groups * group
    chunk = max(1, MAX_SLICE // per_row) * row_step
    blob, out_rows = b'', 0
    for first in range(0, rows, chunk):
        part, got_groups, got_rows, got_group = read_slice(
            cam, selector, first, min(chunk, rows - first), col_step, row_step)
        if got_groups != out_groups or got_group != group:
            raise RemoteError('the plane changed shape between requests')
        blob += part
        out_rows += got_rows
        if progress:
            progress(min(first + chunk, rows), rows)
    return blob, out_groups, out_rows, group


# ---------------------------------------------------------------- pictures
def yuv_pixel(y, u, v):
    """BT.601 studio range, as the camera's YCbCr planes are."""
    c, d, e = y - 16, u - 128, v - 128
    return (clamp((298 * c + 409 * e + 128) >> 8), clamp((298 * c - 100 * d - 208 * e + 128) >> 8),
            clamp((298 * c + 516 * d + 128) >> 8))


def yuv422_to_rgb(blob, groups, rows):
    """The overlay colour plane: one group is [Y0, Y1, U, V] for two neighbouring pixels."""
    out = bytearray(groups * 2 * rows * 3)
    at = 0
    for i in range(groups * rows):
        y0, y1, u, v = blob[4 * i], blob[4 * i + 1], blob[4 * i + 2], blob[4 * i + 3]
        for y in (y0, y1):
            out[at:at + 3] = bytes(yuv_pixel(y, u, v))
            at += 3
    return bytes(out), groups * 2, rows


def clamp(value):
    return 0 if value < 0 else (255 if value > 255 else value)


def grey_to_rgb(blob, width, rows):
    out = bytearray(width * rows * 3)
    for i in range(width * rows):
        out[3 * i] = out[3 * i + 1] = out[3 * i + 2] = blob[i]
    return bytes(out), width, rows


class Live:
    """The live view in colour: luma read at (step, step), chroma (NV12: one U,V pair per 2x2
    pixels, NV16: per 2x1) read at half that step, so every kept luma sample has its own chroma."""

    def __init__(self, cam, g, step, progress=None):
        self.g, self.step = g, step
        self.y, self.yw, self.yrows, _ = read_plane(cam, g, SRC_Y, step, step, progress)
        self.nv12 = g['src_uv_h'] != g['src_h']
        self.ccol = max(1, step // 2)
        self.crow = max(1, step // 2) if self.nv12 else step
        self.uv, self.uvw, self.uvrows, _ = read_plane(cam, g, SRC_UV, self.ccol, self.crow, progress)

    def rgb(self, px, row):
        """Colour of the live pixel at real column px, real row; None outside the layer."""
        if not (0 <= px < self.g['src_w'] and 0 <= row < self.g['src_h']):
            return None
        yi = min(self.yrows - 1, row // self.step) * self.yw + min(self.yw - 1, px // self.step)
        crow = (row // 2 if self.nv12 else row) // self.crow
        ci = (min(self.uvrows - 1, crow) * self.uvw + min(self.uvw - 1, (px // 2) // self.ccol)) * 2
        return yuv_pixel(self.y[yi], self.uv[ci], self.uv[ci + 1])

    def image(self):
        width, rows = self.yw, self.yrows
        out = bytearray(width * rows * 3)
        for r in range(rows):
            for c in range(width):
                at = (r * width + c) * 3
                out[at:at + 3] = bytes(self.rgb(c * self.step, r * self.step))
        return bytes(out), width, rows


def screen_rgb(cam, g, layer='both', step=1, progress=None):
    """-> (rgb bytes, width, height). 'both' puts the overlay over the colour live view by its alpha,
    with the live layer at its place on the screen (g['src_x0'], g['src_y0']); black around it.

    Every plane is read with the same step. The overlay colour plane comes in pixel PAIRS, so an
    output pixel is pair j, half h; its real column is 2*j*step + h, and the alpha and live samples
    are taken at that real column."""
    if layer == 'live':
        return Live(cam, g, step, progress).image()

    colour, pairs, rows, _ = read_plane(cam, g, OSD_COLOR, step, step, progress)
    rgb, width, height = yuv422_to_rgb(colour, pairs, rows)
    if layer == 'osd':
        return rgb, width, height

    alpha, aw, arows, _ = read_plane(cam, g, OSD_ALPHA, step, step, progress)
    live = Live(cam, g, step, progress) if g['src_enabled'] else None
    out = bytearray(rgb)
    for y in range(min(rows, arows)):
        row = y * step
        for x in range(width):
            px = 2 * (x // 2) * step + (x & 1)
            a = alpha[y * aw + min(aw - 1, px // step)]
            if a == 255:
                continue
            under = live.rgb(px - g['src_x0'], row - g['src_y0']) if live else None
            under = under or (0, 0, 0)
            at = (y * width + x) * 3
            for channel in range(3):
                out[at + channel] = (out[at + channel] * a + under[channel] * (255 - a)) // 255
    return bytes(out), width, height


def save_png(path, rgb, width, height):
    try:
        from PIL import Image
    except ImportError:
        raise RemoteError('Pillow is needed to write a PNG (pip install pillow)')
    Image.frombytes('RGB', (width, height), rgb).save(path)


# ---------------------------------------------------------------- keys
def read_ram(cam, addr, length):
    """Small reads through FEE2 (four words per request), the S70R path."""
    out = b''
    for off in range(0, length, 16):
        out += struct.pack('<4I', *_params(cam.send(0x94FD, (FEE2, addr + off, 0, 0, 0)), 'FEE2')[1:5])
    return out[:length]


def decode_touch(e):
    """One 0x3C-byte touch event -> dict."""
    number, = struct.unpack_from('<I', e, 4)
    x, y = struct.unpack_from('<HH', e, 0x12)
    x2, y2 = struct.unpack_from('<HH', e, 0x1A)
    stamp, x0, y0 = struct.unpack_from('<IHH', e, 0x24)
    return dict(number=number, down=bool(e[8]), gesture=GESTURES[e[9]] if e[9] < len(GESTURES) else e[9],
                direction=DIRECTIONS[e[10]] if e[10] < len(DIRECTIONS) else e[10],
                pressure=struct.unpack_from('<H', e, 0x10)[0], x=x, y=y,
                second=(x2, y2) if e[9] in (7, 8) else None, start=(x0, y0), ms=stamp)


def touch_text(t):
    text = (f"#{t['number']:<4} {'down' if t['down'] else 'up  '} {t['gesture']:<10} "
            f"({t['x']:3d},{t['y']:3d})")
    if t['direction']:
        text += f" {t['direction']} from ({t['start'][0]},{t['start'][1]})"
    if t['second']:
        text += f" second finger ({t['second'][0]},{t['second'][1]})"
    return text + f"  t={t['ms']} ms"


def touch_ring(cam):
    """The service keeps its last 100 events in a ring; returns them oldest first."""
    state = read_ram(cam, TOUCH_STATE, 16)
    count, start = struct.unpack_from('<bb', state, 5)
    data, resp = cam.read(0x94FF, (0xFEE0, TOUCH_RING, 0x3C * TOUCH_RING_LEN, 0, 0))
    _params(resp, 'FEE0 touch ring')
    order = range(start, start + count) if count >= TOUCH_RING_LEN else range(count)
    return [decode_touch(data[(i % TOUCH_RING_LEN) * 0x3C:(i % TOUCH_RING_LEN) * 0x3C + 0x3C])
            for i in order]


def make_event(down, gesture, point, start, prev=None, direction=0, distance=0, steps=0,
               second=None, second_start=None, spread=0, stamp=0, number=0):
    """One 0x3C-byte touch event in the layout the service produces (docs/04-USB-RU.md 8.8)."""
    e = bytearray(0x3C)
    fingers = 2 if second else 1
    struct.pack_into('<I', e, 4, number)
    e[8], e[9], e[10] = int(down), gesture, direction
    e[11] = fingers if down else fingers - 1
    struct.pack_into('<H', e, 0x0C, spread)
    struct.pack_into('<HHH', e, 0x10, 0x60 if down else 0, *point)
    if second:
        struct.pack_into('<HHHH', e, 0x16, 1, 0x60 if down else 0, *second)
        struct.pack_into('<HH', e, 0x2C, *(second_start or second))
    struct.pack_into('<IIHH', e, 0x20, distance, stamp, *start)
    struct.pack_into('<HH', e, 0x30, *(prev or (0, 0)))
    struct.pack_into('<I', e, 0x38, steps)
    return bytes(e)


def check_point(x, y):
    if not (0 <= x < TOUCH_W and 0 <= y < TOUCH_H):
        raise RemoteError(f'({x},{y}) is outside the {TOUCH_W}x{TOUCH_H} touch panel')


class Touch:
    """Sends events: on WM through FEE9 (the service's own publisher: lock, every subscriber, log),
    on WL through FEE4 straight to the single stock subscriber (no lock, not logged)."""

    def __init__(self, cam):
        self.cam = cam
        self.service = TOUCH_VIA_SERVICE.get(id(cam), False)
        if not self.service:
            listener = struct.unpack('<I', read_ram(cam, TOUCH_LISTENER_SLOT, 4))[0]
            if listener != TOUCH_LISTENER:
                raise RemoteError(f'touch subscriber is {listener:#010x}, expected {TOUCH_LISTENER:#010x}')
        current = read_ram(cam, TOUCH_EVENT, 0x3C)
        self.number = struct.unpack('<I', read_ram(cam, TOUCH_COUNTER, 4))[0]
        self.stamp0 = struct.unpack_from('<I', current, 0x24)[0] + 5000
        self.t0 = time.time()

    def stamp(self):
        return self.stamp0 + int((time.time() - self.t0) * 1000)

    def send(self, **fields):
        e = make_event(stamp=self.stamp(), number=self.number, **fields)
        _params(self.cam.write(0x94FE, (FEE3, TOUCH_EVENT, 0x3C, 0, 0), e), 'FEE3 touch event')
        if self.service:
            p = _params(self.cam.send(0x94FD, (FEE9, 0, 0, 0, 0)), 'FEE9 touch')
            number = p[1]
        else:
            _params(self.cam.send(0x94FD, (FEE4, TOUCH_LISTENER, TOUCH_EVENT, 0, 0)), 'FEE4 touch subscriber')
            number = self.number
        if not fields['down']:
            self.number += 1
        return number


def direction_of(dx, dy):
    """1 right, 2 down-right, 3 down, 4 down-left, 5 left, 6 up-left, 7 up, 8 up-right (y down)."""
    if not dx and not dy:
        return 0
    sector = int(round(math.degrees(math.atan2(dy, dx)) / 45.0)) % 8
    return (1, 2, 3, 4, 5, 6, 7, 8)[sector]


def tap(cam, x, y, hold_ms=100):
    """Pressed, (touch-repeat events every 500 ms while held), released - the 'touch' gesture."""
    check_point(x, y)
    t = Touch(cam)
    number = t.send(down=1, gesture=1, point=(x, y), start=(x, y))
    held = 0
    while held + 500 <= hold_ms:
        time.sleep(0.5)
        held += 500
        t.send(down=1, gesture=4, point=(x, y), start=(x, y))          # TouchRepeat
    time.sleep(max(0, hold_ms - held) / 1000.0)
    t.send(down=0, gesture=1, point=(x, y), start=(x, y))
    return number


def swipe(cam, x1, y1, x2, y2, ms=300, steps=4, flick=False):
    """touch -> slide x steps -> released as a flick (fast) or a slide, as recorded on the camera."""
    check_point(x1, y1)
    check_point(x2, y2)
    steps = max(1, steps)
    t = Touch(cam)
    direction = direction_of(x2 - x1, y2 - y1)
    number = t.send(down=1, gesture=1, point=(x1, y1), start=(x1, y1))
    prev = (x1, y1)
    for k in range(1, steps + 1):
        time.sleep(ms / 1000.0 / steps)
        point = (x1 + (x2 - x1) * k // steps, y1 + (y2 - y1) * k // steps)
        distance = int(math.hypot(point[0] - x1, point[1] - y1))
        t.send(down=1, gesture=2, direction=direction, point=point, start=(x1, y1), prev=prev,
               distance=distance, steps=k)
        prev = point
    t.send(down=0, gesture=3 if flick else 2, direction=direction, point=(x2, y2), start=(x1, y1),
           prev=(x2, y2))
    return number, direction


def pinch(cam, cx, cy, d1, d2, ms=400, steps=4):
    """Two fingers on a horizontal line through (cx, cy), from d1 to d2 pixels apart:
    d2 > d1 spreads them (zoom in, direction 10 'out'), d2 < d1 closes them (9 'in')."""
    ends = [(cx - d // 2, cy, cx + d // 2, cy) for d in (d1, d2)]
    for x1, y1, x2, y2 in ends:
        check_point(x1, y1)
        check_point(x2, y2)
    steps = max(1, steps)
    t = Touch(cam)
    direction = 10 if d2 > d1 else 9
    a0, b0 = (cx - d1 // 2, cy), (cx + d1 // 2, cy)
    number = t.send(down=1, gesture=1, point=a0, start=a0)
    for k in range(1, steps + 1):
        time.sleep(ms / 1000.0 / steps)
        d = d1 + (d2 - d1) * k // steps
        t.send(down=1, gesture=8, direction=direction, point=(cx - d // 2, cy), start=a0,
               second=(cx + d // 2, cy), second_start=b0, spread=d, steps=k)
    t.send(down=0, gesture=8, point=(cx - d2 // 2, cy), start=a0, second=(cx + d2 // 2, cy),
           second_start=b0, distance=abs(d2 - d1))
    return number, direction


def key_masks(names):
    """names -> the masks of key-state words 0, 1, 2 (any number of keys: a chord)."""
    masks = [0, 0, 0]
    for n in names:
        word, mask = KEYS[n]
        masks[word] |= mask
    return masks


def key_request(cam, masks, op, deltas=0):
    """One FEE8: op PRESS sets the bits (and the dial deltas), RELEASE clears them."""
    params = _params(cam.send(0x94FD, (FEE8, masks[0], masks[1], masks[2], op | deltas)), 'FEE8')
    return params[1], params[2], params[3]          # key-state words 0, 1, 2 afterwards


def press(cam, names, hold_ms=100):
    masks = key_masks(names)
    before = key_request(cam, masks, PRESS)
    time.sleep(hold_ms / 1000.0)
    after = key_request(cam, masks, RELEASE)
    return before, after


def dial(cam, which, clicks, hold_ms=40):
    delta = (0xFF if clicks < 0 else 1) << DIALS[which]     # a signed delta per event
    for _ in range(abs(clicks)):
        key_request(cam, [0, 0, 0], PRESS, delta)
        time.sleep(hold_ms / 1000.0)
        key_request(cam, [0, 0, 0], RELEASE)
    return abs(clicks)


# ---------------------------------------------------------------- commands
def cmd_info(cam, a):
    device = cam.device_info()
    print('model:', device.get('model'), ' fw:', device.get('version'))
    try:
        params = _params(cam.send(0x94FD, (FEE7, 0, 0, 0, 0)), 'FEE7')
        print(f'build: magic {params[1]:#010x} gate {params[2]} version {params[3]}'
              + ('  (S148/S152 service channel)' if params[1] == RMT_MAGIC else ''))
    except (PtpError, RemoteError) as e:
        print('build:', e)
    g = geometry(cam)
    print(f"overlay: {'on' if g['osd_enabled'] else 'off'} {g['osd_w']}x{g['osd_h']} "
          f"format {g['osd_format']:#x} colour {g['osd_color']:#010x} stride {g['osd_color_stride']} "
          f"alpha {g['osd_alpha']:#010x} stride {g['osd_alpha_stride']}")
    print(f"live:    {'on' if g['src_enabled'] else 'off'} {g['src_w']}x{g['src_h']} "
          f"format {g['src_format']:#x} bank {g['src_bank']} Y {g['src_y']:#010x} "
          f"stride {g['src_y_stride']} UV {g['src_uv']:#010x} rows {g['src_uv_h']}")
    for name, selector in (('overlay colour', OSD_COLOR), ('overlay alpha', OSD_ALPHA),
                           ('live Y', SRC_Y), ('live UV', SRC_UV)):
        rows, groups, group = plane_shape(g, selector)
        total = rows * groups * group
        print(f'  plane {selector} {name}: {total} bytes, '
              f'{-(-total // MAX_SLICE)} requests at step 1')


def cmd_screenshot(cam, a):
    g = geometry(cam)
    if not g['osd_enabled'] and a.layer != 'live':
        raise RemoteError('the overlay layer is off: nothing is being drawn on the screen')
    started = time.time()

    def progress(done, total):
        if not a.quiet:
            print(f'\r  {100 * done // total}%', end='', file=sys.stderr, flush=True)

    rgb, width, height = screen_rgb(cam, g, a.layer, a.step, progress)
    if not a.quiet:
        print('\r', end='', file=sys.stderr)
    save_png(a.out, rgb, width, height)
    print(f'{a.out}: {width}x{height} ({a.layer}, step {a.step}) in {time.time() - started:.1f} s')


def cmd_watch(cam, a):
    g = geometry(cam)
    if a.out_dir:
        folder = Path(a.out_dir)
        folder.mkdir(parents=True, exist_ok=True)
        for frame in range(a.frames):
            rgb, width, height = screen_rgb(cam, g, a.layer, a.step)
            path = folder / f'screen-{frame:04d}.png'
            save_png(path, rgb, width, height)
            print(f'{path}: {width}x{height}')
            time.sleep(a.interval)
        return
    run_window(cam, g, a)


def run_window(cam, g, a):
    import tkinter as tk
    try:
        from PIL import Image, ImageTk
    except ImportError:
        raise RemoteError('Pillow is needed for the window (pip install pillow), '
                          'or use --out-dir to write PNG files instead')
    bindings = {'Up': ('up',), 'Down': ('down',), 'Left': ('left',), 'Right': ('right',),
                'Return': ('ok',), 'm': ('menu',), 'i': ('i',), 'f': ('fn1',), 'g': ('fn2',),
                'a': ('ael',), 's': ('iso',), 'e': ('expcomp',), 'h': ('half',)}
    root = tk.Tk()
    root.title('Nikon Z50 remote')
    label = tk.Label(root)
    label.pack()
    status = tk.StringVar(value='keys: arrows, Enter = OK, m = MENU, i, f/g = Fn1/Fn2, a = AE-L, '
                                's = ISO, e = exposure, h = half press, PgUp/PgDn = main dial, '
                                'Home/End = sub dial, mouse click = touch')
    tk.Label(root, textvariable=status, anchor='w', justify='left', wraplength=760).pack(fill='x')
    state = {'busy': False, 'photo': None}

    def refresh():
        if not state['busy']:
            state['busy'] = True
            try:
                rgb, width, height = screen_rgb(cam, g, a.layer, a.step)
                image = Image.frombytes('RGB', (width, height), rgb)
                if a.zoom != 1:
                    image = image.resize((width * a.zoom, height * a.zoom), Image.NEAREST)
                state['photo'] = ImageTk.PhotoImage(image)
                state['size'] = image.size
                label.configure(image=state['photo'])
            except (RemoteError, PtpError) as e:
                status.set(str(e))
            finally:
                state['busy'] = False
        root.after(int(a.interval * 1000), refresh)

    def on_key(event, names):
        try:
            words = press(cam, names, a.hold)
            status.set(f"{'+'.join(names)}: key state " + ' '.join(f'{x:#010x}' for x in words[0]))
        except (RemoteError, PtpError) as e:
            status.set(str(e))

    def on_dial(event, which, clicks):
        try:
            dial(cam, which, clicks)
            status.set(f'{which} dial {clicks:+d}')
        except (RemoteError, PtpError) as e:
            status.set(str(e))

    for sequence, names in bindings.items():
        root.bind(f'<{sequence}>' if len(sequence) > 1 else sequence,
                  lambda e, n=names: on_key(e, n))
    def on_click(event):
        if not state.get('size'):
            return
        width, height = state['size']
        x, y = event.x * TOUCH_W // width, event.y * TOUCH_H // height
        try:
            tap(cam, x, y, a.hold)
            status.set(f'tap ({x},{y})')
        except (RemoteError, PtpError) as e:
            status.set(str(e))

    label.bind('<Button-1>', on_click)
    root.bind('<Prior>', lambda e: on_dial(e, 'main', 1))
    root.bind('<Next>', lambda e: on_dial(e, 'main', -1))
    root.bind('<Home>', lambda e: on_dial(e, 'sub', 1))
    root.bind('<End>', lambda e: on_dial(e, 'sub', -1))
    root.after(10, refresh)
    root.mainloop()


def cmd_key(cam, a):
    unknown = [n for n in a.names if n not in KEYS]
    if unknown:
        raise RemoteError(f'unknown keys {unknown}; known: {", ".join(sorted(KEYS))}')
    risky = [n for n in a.names if n in GUARDED]
    if risky and not a.yes:
        raise RemoteError(f'{", ".join(risky)} acts on the camera (a picture, a recording or a '
                          f'deletion); add --yes to do it')
    before, after = press(cam, a.names, a.hold)
    print(f"{'+'.join(a.names)}: pressed " + ' '.join(f'{x:#010x}' for x in before)
          + ' -> released ' + ' '.join(f'{x:#010x}' for x in after))


def cmd_dial(cam, a):
    done = dial(cam, a.which, a.clicks)
    print(f'{a.which} dial: {done} clicks {"right" if a.clicks > 0 else "left"}')


def cmd_raw(cam, a):
    masks = [0, 0, 0]
    for item in a.bits:
        word, _, mask = item.partition('=')
        if word not in ('0', '1', '2') or not mask:
            raise RemoteError(f'{item}: expected WORD=MASK with WORD 0, 1 or 2 and MASK in hex')
        masks[int(word)] |= int(mask, 16)
    before = key_request(cam, masks, PRESS)
    time.sleep(a.hold / 1000.0)
    after = key_request(cam, masks, RELEASE)
    print(f'raw {a.bits}: ' + ' '.join(f'{x:#010x}' for x in before) + ' -> '
          + ' '.join(f'{x:#010x}' for x in after))


def cmd_tap(cam, a):
    number = tap(cam, a.x, a.y, a.hold)
    via = 'FEE9, through the touch service' if TOUCH_VIA_SERVICE.get(id(cam)) else 'FEE4, to the subscriber'
    print(f'tap ({a.x},{a.y}) as touch #{number} ({via})')


def cmd_swipe(cam, a):
    number, direction = swipe(cam, a.x1, a.y1, a.x2, a.y2, a.ms, a.steps, a.flick)
    print(f"{'flick' if a.flick else 'swipe'} ({a.x1},{a.y1}) -> ({a.x2},{a.y2}) "
          f'{DIRECTIONS[direction]} as touch #{number}')


def cmd_pinch(cam, a):
    number, direction = pinch(cam, a.x, a.y, a.start, a.end, a.ms, a.steps)
    print(f'pinch at ({a.x},{a.y}) {a.start} -> {a.end} px ({DIRECTIONS[direction]}) as touch #{number}')


def cmd_shell(cam, a):
    """Many commands over one connection: one per line, '#' comments, 'sleep SECONDS', 'quit'."""
    parser = make_parser()
    lines = open(a.script, encoding='utf-8') if a.script else sys.stdin
    interactive = not a.script and sys.stdin.isatty()
    if interactive:
        print('z50> ', end='', flush=True)
    for line in lines:
        # posix=False keeps the backslashes of Windows paths; quotes around a word are dropped
        words = [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in QUOTES else w
                 for w in shlex.split(line, comments=True, posix=False)]
        if words and words[0] in ('quit', 'exit'):
            break
        if words and words[0] == 'sleep':
            time.sleep(float(words[1]))
        elif words and words[0] != 'shell':
            try:
                sub = parser.parse_args(words)
                started = time.time()
                sub.fn(cam, sub)
                if a.timing:
                    print(f'  ({time.time() - started:.2f} s)')
            except (RemoteError, PtpError) as e:
                print(f'error: {e}')
                if not interactive and not a.keep_going:
                    raise
            except SystemExit:                      # argparse already said what was wrong
                if not interactive and not a.keep_going:
                    raise RemoteError(f'bad command: {line.strip()}')
        if interactive:
            print('z50> ', end='', flush=True)


def cmd_touches(cam, a):
    seen = set()
    for t in touch_ring(cam)[-a.last:]:
        seen.add((t['number'], t['down'], t['gesture'], t['x'], t['y']))
        print(touch_text(t))
    while a.follow:
        t = decode_touch(read_ram(cam, TOUCH_EVENT, 0x3C))
        key = (t['number'], t['down'], t['gesture'], t['x'], t['y'])
        if key not in seen:
            seen.add(key)
            print(touch_text(t), flush=True)
        time.sleep(0.05)


def cmd_plane(cam, a):
    g = geometry(cam)
    blob, groups, rows, group = read_plane(cam, g, a.selector, a.step, a.step)
    Path(a.out).write_bytes(blob)
    print(f'{a.out}: {len(blob)} bytes, {groups} groups x {rows} rows x {group} bytes')


def make_parser():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    step = dict(type=int, choices=STEPS, default=1)

    sub.add_parser('info').set_defaults(fn=cmd_info)

    s = sub.add_parser('screenshot')
    s.add_argument('out')
    s.add_argument('--layer', choices=('osd', 'live', 'both'), default='both')
    s.add_argument('--step', **step)
    s.add_argument('--quiet', action='store_true')
    s.set_defaults(fn=cmd_screenshot)

    w = sub.add_parser('watch')
    w.add_argument('--layer', choices=('osd', 'live', 'both'), default='osd')
    w.add_argument('--step', **dict(step, default=4))
    w.add_argument('--interval', type=float, default=1.0)
    w.add_argument('--zoom', type=int, default=1)
    w.add_argument('--hold', type=int, default=100, help='key hold in ms')
    w.add_argument('--out-dir', help='write PNG frames instead of opening a window')
    w.add_argument('--frames', type=int, default=20, help='frames to write with --out-dir')
    w.set_defaults(fn=cmd_watch)

    k = sub.add_parser('key')
    k.add_argument('names', nargs='+', help=', '.join(sorted(KEYS)))
    k.add_argument('--hold', type=int, default=100)
    k.add_argument('--yes', action='store_true')
    k.set_defaults(fn=cmd_key)

    d = sub.add_parser('dial')
    d.add_argument('which', choices=sorted(DIALS))
    d.add_argument('clicks', type=int)
    d.set_defaults(fn=cmd_dial)

    r = sub.add_parser('raw')
    r.add_argument('bits', nargs='+', help='WORD=MASK, WORD 0..2 of the key state, MASK in hex')
    r.add_argument('--hold', type=int, default=100)
    r.set_defaults(fn=cmd_raw)

    tp = sub.add_parser('tap', help='touch the screen at X Y (0..719, 0..479)')
    tp.add_argument('x', type=int)
    tp.add_argument('y', type=int)
    tp.add_argument('--hold', type=int, default=100, help='ms; from 500 on, touch-repeat events')
    tp.set_defaults(fn=cmd_tap)

    sw = sub.add_parser('swipe', help='slide a finger from X1 Y1 to X2 Y2')
    for name in ('x1', 'y1', 'x2', 'y2'):
        sw.add_argument(name, type=int)
    sw.add_argument('--ms', type=int, default=300)
    sw.add_argument('--steps', type=int, default=4)
    sw.add_argument('--flick', action='store_true', help='release as a flick (a quick swipe)')
    sw.set_defaults(fn=cmd_swipe)

    pi = sub.add_parser('pinch', help='two fingers around X Y from START to END px apart')
    for name in ('x', 'y', 'start', 'end'):
        pi.add_argument(name, type=int)
    pi.add_argument('--ms', type=int, default=400)
    pi.add_argument('--steps', type=int, default=4)
    pi.set_defaults(fn=cmd_pinch)

    sh = sub.add_parser('shell', help='one connection, many commands (stdin or --script)')
    sh.add_argument('--script')
    sh.add_argument('--keep-going', action='store_true')
    sh.add_argument('--timing', action='store_true')
    sh.set_defaults(fn=cmd_shell)

    th = sub.add_parser('touches', help='the last touches, or follow them as they happen')
    th.add_argument('--last', type=int, default=20)
    th.add_argument('--follow', action='store_true')
    th.set_defaults(fn=cmd_touches)

    pl = sub.add_parser('plane', help='one raw plane to a file, for analysis')
    pl.add_argument('selector', type=int, choices=(0, 1, 2, 3))
    pl.add_argument('out')
    pl.add_argument('--step', **step)
    pl.set_defaults(fn=cmd_plane)

    return p


def main():
    a = make_parser().parse_args()
    with WpdCamera() as cam:
        try:
            require_build(cam)
            a.fn(cam, a)
        except (RemoteError, PtpError) as e:
            raise SystemExit(str(e))


if __name__ == '__main__':
    main()
