#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Custom Picture Control files (.NP3) of the Nikon Z50 from the LUTLAB curves.

The layout is the one the firmware C2.60 itself writes (0x101e97ea) and reads (0x101e85a2, 0x101e9664):
"NCP\\0", records  tag(4, big endian) length(4) data,  four zero bytes at the end. With a custom curve the file
is 0x342 bytes: tag 2, length 0x242 = a 0x40 byte head and 257 values of 16 bits, big endian.
The camera lists NIKON\\CUSTOMPC\\PICCONnn.NP3 in  Manage Picture Control > Load/save > Copy to camera.

Not known from the firmware: the scale of the 257 values (RANGE) and the head of the curve block.

Usage: python make_np3.py [folder]      -> PICCON01.NP3 ... in the folder (default ./LUT/NP3)
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import make_luts                                                     # noqa: E402

RANGE = 32767
BASE_STANDARD = 0x00c3
#          0x500 ... 0x1600: value, kind (the kinds are fixed, the firmware refuses any other)
SLIDERS = [(0xff, 1), (0x80, 4), (0x80, 4), (0xff, 4), (0xff, 4), (0x80, 4), (0x80, 4), (0x80, 0), (0x80, 0), (0xff, 4),
           (0x80, 1), (0x80, 1), (0x80, 1), (0x80, 1), (0x80, 1), (0x80, 1), (0x80, 10), (0x80, 4)]
CURVE_HEAD = bytes([0x49, 0x30, 0, 255, 0, 255, 1, 0, 2, 0, 0, 255, 255])


def curve(table, value_range=RANGE):
    """A tone table of LUTLAB (205 knots over the stock curve) -> 257 values over the stock output.
    Integer arithmetic, the same as in lutlab2.c."""
    stock = make_luts.STOCK
    top = stock[204]
    out = []
    k = 0
    for i in range(257):
        target = i * top // 256
        while k < 203 and stock[k + 1] < target:
            k += 1
        span = stock[k + 1] - stock[k]
        y = table[k] if span <= 0 else table[k] + (table[k + 1] - table[k]) * (target - stock[k]) // span
        y = min(max(y, 0), top)
        out.append(y * value_range // top)
    return out


def np3(name, table, value_range=RANGE):
    def record(tag, data):
        return struct.pack('>II', tag, len(data)) + data
    f = b'NCP\0' + record(0x100, b'0300') + record(0x200, name.upper().encode('ascii')[:19].ljust(20, b'\0'))
    f += record(0x300, struct.pack('>H', BASE_STANDARD)) + record(0x400, bytes(2))
    for i, (value, kind) in enumerate(SLIDERS):
        f += record(0x500 + 0x100 * i, bytes([value, kind]))
    assert len(f) == 0xf4
    f += record(2, CURVE_HEAD.ljust(0x40, b'\0') + struct.pack('>257H', *curve(table, value_range))) + bytes(4)
    assert len(f) == 0x342
    return f


def names():
    """The curves in the order of the LUTLAB menu: the built-in ones, then the sample .cube files by name."""
    looks = make_luts.looks()
    out = [(n, make_luts.table(looks[n][1], 1)) for n in looks]
    stock3 = [make_luts.STOCK] * 3
    lut = HERE / 'LUT'
    for path in sorted(lut.glob('*.cube'), key=lambda p: p.name.upper()):
        out.append((path.stem.upper(), make_luts.cube_to_tables(path, stock3)[1]))
    return out


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'LUT' / 'NP3'
    folder.mkdir(parents=True, exist_ok=True)
    for n, (name, table) in enumerate(names(), 1):
        (folder / ('PICCON%02d.NP3' % n)).write_bytes(np3(name, table))
        print('PICCON%02d.NP3  %s' % (n, name))
    table = dict(names())['LOG10']
    (folder / 'PICCON98.NP3').write_bytes(np3('TEST LOG10 X2', table, 65535))
    (folder / 'PICCON99.NP3').write_bytes(np3('TEST LOG10 12BIT', table, 4095))


if __name__ == '__main__':
    main()
