# SPDX-License-Identifier: GPL-3.0-or-later
"""S149-MEM: memory layout for a taller IMP output frame, on top of the exact S148-USBW image.

Camera 2026-11-15 (docs/12-MEMORY-POOLS-RU.md, sections 8-9): a 4K take reserves the whole pool 0x2D
(30 x 0x18D9800 = 782 MB) as ONE region of 60 encoder input frames (0x101272AA(desc, 60), slot 0xC6CC00); a ring of
40 records a clean file. The IMP output pool 0x1B (2 x 3984 x 2240 x 2) is the row limit of the pipeline.

Edits (mode-3 = 4K movie layout only; the picture geometry is NOT changed, the frame stays 2240 rows):

  1  hook at 0x101272AA (10 bytes: ldr.w pc,[pc,#4]; pad; literal) -> trampoline: when the call asks for 60 frames
     of the 4K slot (r1 == 0x3C and byte [r0] == 2) the count becomes RING (data word, default 40); every other
     call (1080p ring, the 18-frame caller) is unchanged. Then the relocated prologue, back to 0x101272B4.
  2  pool 0x2D record 0x1136A94C: 30 -> 24 units (bytes and count)
  3  pool 0x1B record 0x1136A0E8: base 0xF236AC00 -> end of the shortened 0x2D, slot 3984 x 2688 x 2, bytes = 2 slots

The old 0x1B area stays unused. RING is read from the image copy in RAM, so it can be tuned over USB.
Checks: exact S148 sha256, expected old bytes at every edit, CRC-16 == 0, no other body byte changed, the new 0x1B
range inside the old 0x2D range and clear of every other mode-3 pool. Behaviour: test_s149.py (Unicorn).

Usage: python -B build_s149.py [--source EG1630WI.BIN] [--output out/s149/EG1630WJ.BIN]
"""
import argparse
import binascii
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
from video_profiles_lab import assemble, constant

BASE = 0x10020000
SOURCE = HERE.parent / 'out' / 'usbw' / 'EG1630WI.BIN'
SOURCE_SHA = '11e4ec2479de6061ac94127063c8c6be94179c89a8d85e17549bec7c0fddd180'

HOOK = 0x101272AA                                   # 0x101272AA(desc, count): frame region over pool 0x2D / 0x50
HOOK_OLD = bytes.fromhex('2de9ff41' '0746' 'f348' '2d24')   # push.w {r0-r8,lr}; mov r7,r0; ldr r0,=G; movs r4,#0x2d
HOOK_RET = 0x101272B4
FRAME_GLOBALS = 0xC261EF24                          # the literal the replaced `ldr r0,[pc,#0x3cc]` loaded
RING = 40

REC_2D, REC_1B = 0x1136A94C, 0x1136A0E8            # {desc, bytes, slot, count, base, attr}
OLD_2D = (0x68, 0x2E97D000, 0x018D9800, 0x1E, 0x8AF00000, 0x701)
OLD_1B = (0x68, 0x0220B000, 0x01105800, 0x00, 0xF236AC00, 0x700)
UNITS_2D = 24
IMP_ROWS = 2688
SLOT_1B = 3984 * IMP_ROWS * 2
NEW_2D = (0x68, UNITS_2D * OLD_2D[2], OLD_2D[2], UNITS_2D, OLD_2D[4], 0x701)
NEW_1B = (0x68, 2 * SLOT_1B, SLOT_1B, 0, OLD_2D[4] + UNITS_2D * OLD_2D[2], 0x700)
MODE3_TABLE, COMMON_TABLE = 0x1136A118, 0x11369B48


def sha(data):
    return hashlib.sha256(data).hexdigest()


def trampoline(at, ring_at):
    return assemble(f'''
        push.w {{r0,r1,r2,r3,r4,r5,r6,r7,r8,lr}};mov r7,r0;
        cmp r1,#0x3c;bne done;
        ldrb r4,[r7];cmp r4,#2;bne done;
        {constant('r1', ring_at)}ldr r1,[r1];
        done:{constant('r0', FRAME_GLOBALS)}movs r4,#0x2d;
        {constant('r12', HOOK_RET | 1)}bx r12;''', at)


def pools(image, word):
    out = {}
    for table in (COMMON_TABLE, MODE3_TABLE):
        for i in range(0x51):
            p = word(table + 4 * i)
            if p:
                out[i] = struct.unpack_from('<6I', image, p - BASE)
    return out


def build(source):
    if sha(source) != SOURCE_SHA or binascii.crc_hqx(source, 0):
        raise ValueError('Requires the exact S148-USBW image (EG1630WI.BIN)')
    body = bytearray(source[:-2])
    word = lambda a: struct.unpack_from('<I', body, a - BASE)[0]
    edits = []

    def put(address, old, new, note):
        if bytes(body[address - BASE:address - BASE + len(old)]) != old:
            raise ValueError(f'Unexpected bytes at {address:#x} ({note})')
        body[address - BASE:address - BASE + len(new)] = new
        edits.append(dict(address=hex(address), old=old.hex(), new=new.hex(), note=note))

    if word(MODE3_TABLE + 4 * 0x2D) != REC_2D or word(MODE3_TABLE + 4 * 0x1B) != REC_1B:
        raise ValueError('Mode-3 pool table does not point at the expected records')
    append_at = (BASE + len(body) + 3) & ~3
    ring_at, code_at = append_at, append_at + 4
    code = trampoline(code_at, ring_at)
    append = bytes(append_at - (BASE + len(body))) + struct.pack('<I', RING) + code + bytes(-len(code) % 4)

    put(HOOK, HOOK_OLD, bytes.fromhex('dff804f0') + b'\0\0' + struct.pack('<I', code_at | 1),
        'frame-region ring hook: ldr.w pc,[pc,#4]')
    put(REC_2D, struct.pack('<6I', *OLD_2D), struct.pack('<6I', *NEW_2D), 'pool 0x2D: 30 -> 24 units')
    put(REC_1B, struct.pack('<6I', *OLD_1B), struct.pack('<6I', *NEW_1B), 'pool 0x1B: new base, 2688-row slot')

    lo, hi = NEW_1B[4], NEW_1B[4] + NEW_1B[1]
    if not (OLD_2D[4] + NEW_2D[1] <= lo and hi <= OLD_2D[4] + OLD_2D[1]):
        raise ValueError('New 0x1B range is not inside the memory freed from pool 0x2D')
    for pid, (_, size, _, _, base, _) in pools(body, word).items():
        if pid != 0x1B and base < hi and lo < base + size:
            raise ValueError(f'New 0x1B range overlaps pool {pid:#x}')
    if RING * 0xC6CC00 > NEW_2D[1]:
        raise ValueError('Ring does not fit the shortened pool 0x2D')

    body += append
    image = bytes(body) + struct.pack('>H', binascii.crc_hqx(bytes(body), 0))
    if binascii.crc_hqx(image, 0):
        raise ValueError('CRC failed')
    allowed = {int(e['address'], 16) - BASE + i for e in edits for i in range(len(e['new']) // 2)}
    if any(x != y and i not in allowed for i, (x, y) in enumerate(zip(source[:-2], image))):
        raise ValueError('Unexpected binary difference')
    report = dict(
        step='S149-MEM', source='S148-USBW', source_sha256=SOURCE_SHA, sha256=sha(image), size=len(image),
        appended_bytes=len(append), camera_verified=False, edits=edits,
        layout=dict(ring_word=hex(ring_at), trampoline=hex(code_at), hook=hex(HOOK), hook_return=hex(HOOK_RET)),
        ring=RING,
        pool_2d=dict(base=hex(NEW_2D[4]), bytes=hex(NEW_2D[1]), units=UNITS_2D, unit=hex(NEW_2D[2])),
        pool_1b=dict(base=hex(NEW_1B[4]), bytes=hex(NEW_1B[1]), slot=hex(SLOT_1B), rows=IMP_ROWS,
                     old_base=hex(OLD_1B[4]), old_slot=hex(OLD_1B[2])),
        free_after_1b=[hex(hi), hex(OLD_2D[4] + OLD_2D[1])],
        unchanged='picture geometry (IMP frame 3980x2240), every other mode layout, the 1080p ring (60) and the '
                  '18-frame ring; USB service channel as S148',
        rollback='Re-flash S148 (EG1630WI.BIN) or stock; the update path itself is untouched.')
    return image, report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--output', type=Path, default=HERE.parent / 'out' / 's149' / 'EG1630WJ.BIN')
    a = p.parse_args()
    image, report = build(a.source.read_bytes())
    report['source_path'] = str(a.source.resolve())
    a.output.parent.mkdir(parents=True, exist_ok=True)
    if a.output.exists():
        p.error('Refusing to overwrite an existing artifact')
    a.output.write_bytes(image)
    a.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(artifact=str(a.output), sha256=report['sha256'], bytes=len(image),
                          layout=report['layout'], pool_1b=report['pool_1b'], pool_2d=report['pool_2d'])))


if __name__ == '__main__':
    main()
