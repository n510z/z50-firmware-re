# SPDX-License-Identifier: GPL-3.0-or-later
"""Decode LENS177.BIN locally. No camera connection required."""
from collections import Counter
import json
from pathlib import Path
import struct
import sys


def decode(data):
    if len(data) != 44696 or struct.unpack_from('<4s4I', data) != (b'L177', 1, 64, 698, 60):
        raise ValueError('Invalid header or incomplete LENS177.BIN')
    h = 2166136261
    for b in data[:-4]:
        h = ((h ^ b) * 16777619) & 0xffffffff
    if h != int.from_bytes(data[-4:], 'little'):
        raise ValueError('Invalid FNV-1a checksum')
    records = []
    for i in range(64):
        row = data[20+i*698:20+(i+1)*698]
        w, hgt, on, fmt, clear, total = struct.unpack_from('<HH4B', row, 690)
        if not (on == 1 and fmt == 4 and w == 720 and 360 <= hgt <= 480
                and total == 15 and 6 <= clear <= total):
            raise ValueError(f'Missing Live View evidence in sample {i}')
        valid = row[75]
        blocks = {}
        for idx, (name, start, n) in enumerate([
                ('16a',76,4), ('16b',80,4), ('20a',84,258), ('20b',342,258),
                ('20_1a',600,24), ('20_1b',624,24), ('history',648,42)]):
            p = row[start:start+n]
            if valid & (1 << idx):
                if p[0] != 0x55 or sum(p) % 256:
                    raise ValueError(f'Bad packet {name} in sample {i}')
                blocks[name] = p.hex()
        ready, lock, queue = struct.unpack_from('<3I', row, 62)
        records.append(dict(index=i, video=[w,hgt,on,fmt], clear_points=clear, mount=row[:4].hex(), lens=row[4:6].hex(),
                            transport=row[6:14].hex(), lv=row[14:22].hex(),
                            svc15=row[22:62].hex(), state=row[23], ready=ready,
                            lock=lock, queue=queue, capture=row[74], packets=blocks))
    return dict(samples=records, available=Counter(k for r in records for k in r['packets']),
                states=Counter(r['state'] for r in records), ready=Counter(r['ready'] for r in records))


if __name__ == '__main__':
    print(json.dumps(decode(Path(sys.argv[1]).read_bytes()), indent=2))
