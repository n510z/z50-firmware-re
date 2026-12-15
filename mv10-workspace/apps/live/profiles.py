# SPDX-License-Identifier: GPL-3.0-or-later
"""Cascade profiles for Z50 LIVE, built from the real image bytes (S144 + stock C2.60), checked before use.

Goal: real 3:2 3840 x 2560, square pixels, Nikon's own 7/5 filter on both axes:
  sensor 5600 x 3780 (open-gate window of S131/S144) -T1 7/5-> 4000 wide -T2 7/5-> up to 2700 rows
  -> ISP row 5 crop 3976 x 2652 (offset 6/8) -> isotropic 3840/3976 -> 3840 x 2560 -> encoder.
Run in the camera's Open Gate frame size (ACT 0xD0395EC4 = 'OGT1'): only there does the sensor read 3780 rows.
Plain 4K in S144 uses the stock records (7/5, input 3174 rows, 4000 x 2268).

  c0   T1/T2 type 8 = Nikon 7/5 records with input 3780 (output 4000 x 2268 as now). Data only: proves the
       record override path and the filter in this mode (expect a vertical crop of the open gate, square pixels).
  c1   c0 + T2 output H (default 2688; H * 7/5 <= 3780) + resizer buffer descriptor 6000/4000/H (flag 8)
       + frame-size literal 0x101247AC = 6000 * H + ISP row 5 input H. Crop and output stay 2236 -> 2160:
       expect the resizer line counter at H and a normal 2160 clip (top 2236 of H rows).
Later cascades (row 5 crop 2652, size table 3840 x 2560, encoder 3840 x 2560 + ref frames, bigger encoder
input buffers) are added once c1 is proven on the camera.
"""
import struct
from pathlib import Path

import livecore as lc

BASE = 0x10020000
S144 = Path(r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN')
STOCK = Path(r'Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin')
T1_STOCK8, T1_LEN = 0x1136D14C, 0x178
T2_STOCK8, T2_LEN = 0x1136E0C8, 0x94
FRAME_LIT, FRAME_STOCK = 0x101247AC, 0xCFA440      # 0x1012464A: resizer frame bytes (stride 6000 x 2268)
ROW5 = 0xC18FA850                                  # RAM copy of ISP row 5: inW, inH, offX, offY, cropW, cropH, outW, outH
ROW5_STOCK = (4000, 2268, 6, 8, 3976, 2236, 3976, 2236)
SENSOR_ROWS = 3780
STRIDE, WIDTH = 6000, 4000                         # Bayer 12 bit: 4000 * 1.5


def _img(path):
    data = path.read_bytes()
    return lambda a, n: data[a - BASE:a - BASE + n]


def t1_record(in_h=SENSOR_ROWS):
    rec = bytearray(_img(STOCK)(T1_STOCK8, T1_LEN))
    if struct.unpack_from('<H', rec, 0x170)[0] != 4000 or rec[0x174:0x177] != bytes.fromhex('0a080e'):
        raise ValueError('stock T1 type-8 record is not the 7/5 -> 4000 record')
    struct.pack_into('<H', rec, 0, in_h)
    return bytes(rec)


def t2_record(in_h=SENSOR_ROWS, out_h=2268):
    rec = bytearray(_img(STOCK)(T2_STOCK8, T2_LEN))
    num, den = rec[0x7A], rec[0x7E]
    if (num, den) != (7, 5) or rec[4:8] != bytes.fromhex('01050002') or struct.unpack_from('<H', rec, 0x1A)[0] != 4000:
        raise ValueError('stock T2 type-8 record is not the 7/5 -> 4000 record')
    if out_h * num > in_h * den:
        raise ValueError(f'T2 would read past the input: {out_h} * 7/5 > {in_h}')
    struct.pack_into('<H', rec, 0x16, in_h)
    struct.pack_into('<H', rec, 0x6C, out_h)
    return bytes(rec)


def check_image():
    s, t = _img(S144), _img(STOCK)
    if struct.unpack('<I', s(FRAME_LIT, 4))[0] != FRAME_STOCK:
        raise ValueError('frame-size literal moved')
    if s(T1_STOCK8, T1_LEN) == t(T1_STOCK8, T1_LEN):
        raise ValueError('S144 T1 type 8 expected to be the open-gate record')
    return True


def c0():
    check_image()
    return dict(name='c0', ops=[('prm', lc.PRM['t1'], t1_record(), 't1'),
                                ('prm', lc.PRM['t2'], t2_record(), 't2')],
                expect=dict(line_count=2268, imp_input=(4000, 2268)))


def c1(out_h=2688):
    if out_h % 2 or out_h < 2268:
        raise ValueError('out_h: even, >= 2268')
    frame = STRIDE * out_h
    if frame > 0x11A8000:
        raise ValueError(f'frame {frame:#x} > resizer slot 0x11a8000')
    ops = [('prm', lc.PRM['t1'], t1_record(), 't1'),
           ('prm', lc.PRM['t2'], t2_record(out_h=out_h), 't2'),
           ('prm', lc.PRM['stride'], struct.pack('<3H', STRIDE, WIDTH, out_h), 'buffer'),
           ('lit', FRAME_LIT, frame, FRAME_STOCK, 'resizer frame bytes 0x101247AC'),
           ('ram', ROW5 + 4, out_h, ROW5_STOCK[1], 'ISP row 5 input H')]
    return dict(name=f'c1-{out_h}', ops=ops, expect=dict(line_count=out_h, imp_input=(4000, out_h)))


PROFILES = dict(c0=c0, c1=c1)
