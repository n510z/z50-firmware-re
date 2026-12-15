# SPDX-License-Identifier: GPL-3.0-or-later
"""Decode LENS176.BIN locally. No camera connection required."""
from collections import Counter
import json
from pathlib import Path
import struct
import sys


def decode(data):
    if len(data) != 44184 or struct.unpack_from('<4s4I', data) != (b'L176', 1, 64, 690, 60):
        raise ValueError('Invalid header or incomplete LENS176.BIN')
    h = 2166136261
    for b in data[:-4]:
        h = ((h ^ b) * 16777619) & 0xffffffff
    if h != int.from_bytes(data[-4:], 'little'):
        raise ValueError('Invalid FNV-1a checksum')
    records = []
    for i in range(64):
        row = data[20+i*690:20+(i+1)*690]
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
        records.append(dict(index=i, mount=row[:4].hex(), lens=row[4:6].hex(),
                            transport=row[6:14].hex(), lv=row[14:22].hex(),
                            svc15=row[22:62].hex(), state=row[23], ready=ready,
                            lock=lock, queue=queue, capture=row[74], packets=blocks))
    return dict(samples=records, available=Counter(k for r in records for k in r['packets']),
                states=Counter(r['state'] for r in records), ready=Counter(r['ready'] for r in records))


if __name__ == '__main__':
    print(json.dumps(decode(Path(sys.argv[1]).read_bytes()), indent=2))
