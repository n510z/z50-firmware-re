# SPDX-License-Identifier: GPL-3.0-or-later
"""ENCTEST 2 phase A: live H.264 encoder timing probe, uploaded over USB (S148 FEE3/FEE4), no firmware change.

Two RAM data-pointer hooks, no code patch (static map, S144 = stock driver):
  A  cell 0xC1807E6C = register-write function used by the movie encode layer (live value 0x102BF613).
     0x104D6152 (every P frame): write(0xC00, 0x1000) prep, setup 0x102AB4DE, write(0xC00, 0x8000) = KICK.
     0x104D5F92 (IDR/start): write(0xC00, 0x1000), 0x464, then 0x102AB4C0 kicks by +0x440 directly (not seen).
  B  cell 0xC1806E40 = H264EV1 event handler, read by the task loop 0x102BECA4 for every ring entry and
     called as handler(status); status = IRQ 110 word from 0x24070C28 (bit 12 = frame done). Set at record
     start (0 in idle), so B is installed only while recording.
Each stub logs (CNTPCT lo, CNTPCT hi, a, b) and tail-calls the saved original with every register intact.
Tasks run in SVC (HWPROBE CPSR 0x13), so CNTPCT (48 MHz) is readable. install/uninstall swap one aligned word
each (str), original saved before publishing; the probe memory is never freed (a late caller stays valid).

Layout at BASE (malloc'd heap): header 0x40, code 0x40.., log A at 0x400 (MAX_A x 16), log B after it.
"""
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
from video_profiles_lab import assemble, constant

MAGIC = 0x32434E45                      # 'ENC2'
MALLOC, FREE = 0x10172348, 0x1017235A   # malloc(size, pool), free(ptr)
# Phase B: bigger encoder frames in plain 4K. 0x102935DC (4K branch 0x10293768) puts ref frame i at
# cfg[+0x10] + i * step, step = literal 0x10293954 (single reader, 0xBDD800 = 3840 x 2160 x 1.5); camera
# calibration: ref base B = 0xF5553400 (same 2026-11-14 and -15), region 0x17BB000 (2 refs), work buffers
# elsewhere (cfg[+0x18] 0xF6D0E400). Ref 0 grows in place (<= 0x17BB000), ref 1 = B + step lands in our block.
STEP_LIT, STEP_ALIAS, STEP_STOCK = 0x10293954, 0xCC693954, 0xBDD800     # alias = PA view, same cache line (PIPT)
REF_BASE, REF_REGION = 0xF5553400, 0x17BB000
PRM_BASE, PRM_MAGIC, PRM_W, PRM_H = 0xD038C000, 0x314D5250, 0xBE0, 0xBE4  # S105 size hooks (S144)
WIDTH = 3840                            # plain 4K: the width hook keeps 3840 unless ACT == 'OGT1'


def plan_refs(height, block, block_size, base=REF_BASE, width=WIDTH):
    """Ref 1 placement for a WIDTH x height encode. Returns (step, ref1, ref_bytes) or raises ValueError."""
    if height % 16 or not 2160 <= height <= 4096:
        raise ValueError('height: multiple of 16 in 2160..4096')
    ref = width * height * 3 // 2
    if ref > REF_REGION:
        raise ValueError(f'ref {ref:#x} > in-place region {REF_REGION:#x}')
    ref1 = (block + 0xFFF) & ~0xFFF
    if ref1 + ref > block + block_size:
        raise ValueError(f'ref {ref:#x} does not fit the block {block:#x}+{block_size:#x}')
    if not (ref1 + ref <= base or ref1 >= base + REF_REGION):
        raise ValueError('block overlaps the stock ref region')
    return (ref1 - base) & 0xFFFFFFFF, ref1, ref


def prm_block(width, height):
    """PRM1 page as ENCTEST 1 writes it: everything 0 except W/H; magic is written separately, last."""
    page = bytearray(0x1000)
    struct.pack_into('<2I', page, PRM_W, width, height)
    return bytes(page)
# A: the recording path 0x1052CEF0 (camera 2026-11-15: 0x104D6152 is not used while recording) loads its write
# function from 0xC1807E64 (literal 0x1052CF80): write(0xC00, 0x1000), 0x464, 0x102AB4DE, write(0xC00, 0x8000).
# 0xC1807E6C (0x104D6152 / the done handler) only carried 0xC30 acks and 0x464 on the camera.
CELL_A, CELL_B, RING_IDX = 0xC1807E64, 0xC1806E40, 0xC1D44888
MAX_A, MAX_B = 4096, 2048
CODE, LOG_A = 0x40, 0x400
COPY_DESC = 0x3F0                       # {src, dst, count} for the copy routine (inside the code page, after it)
LOG_B = LOG_A + MAX_A * 16
SIZE = LOG_B + MAX_B * 16
# header word offsets
H_MAGIC, H_ARMED, H_ORIG_A, H_ORIG_B, H_NA, H_NB, H_MAXA, H_MAXB = 0, 4, 8, 0xC, 0x10, 0x14, 0x18, 0x1C
H_FRQ, H_PINGS, H_MASK, H_CELL_A, H_CELL_B, H_RING = 0x20, 0x24, 0x28, 0x30, 0x34, 0x38


def header():
    h = bytearray(CODE)
    struct.pack_into('<8I', h, 0, MAGIC, 0, 0, 0, 0, 0, MAX_A, MAX_B)
    struct.pack_into('<3I', h, H_CELL_A, CELL_A, CELL_B, RING_IDX)
    return bytes(h)


def code(base):
    hdr = constant('r4', base)
    lines = {}
    # entry offsets are fixed by padding each routine to a slot
    routines = [
        ('ping', f'''push {{r4, lr}}; {hdr}
            mrc p15, #0, r0, c14, c0, #0; str r0, [r4, #{H_FRQ}];
            ldr r0, [r4, #{H_PINGS}]; adds r0, #1; str r0, [r4, #{H_PINGS}];
            ldr r0, [r4, #{H_MAGIC}]; pop {{r4, pc}}'''),
        ('install', f'''push {{r4, r5, r6, r7, lr}}; {hdr}
            mrc p15, #0, r0, c14, c0, #0; str r0, [r4, #{H_FRQ}]; movs r7, #0;
            movs r0, #1; str r0, [r4, #{H_ARMED}];
            ldr r5, [r4, #{H_CELL_A}]; ldr r6, [r5]; {constant('r0', base + 0x200 | 1)}
            cmp r6, r0; beq a_have; cmp r6, #0; beq a_skip;
            str r6, [r4, #{H_ORIG_A}]; dsb sy; str r0, [r5];
            a_have: orr r7, r7, #1;
            a_skip: ldr r5, [r4, #{H_CELL_B}]; ldr r6, [r5]; {constant('r0', base + 0x280 | 1)}
            cmp r6, r0; beq b_have; cmp r6, #0; beq b_skip;
            str r6, [r4, #{H_ORIG_B}]; dsb sy; str r0, [r5];
            b_have: orr r7, r7, #2;
            b_skip: str r7, [r4, #{H_MASK}]; dsb sy; mov r0, r7; pop {{r4, r5, r6, r7, pc}}'''),
        ('uninstall', f'''push {{r4, r5, r6, r7, lr}}; {hdr}
            movs r7, #0; movs r0, #0; str r0, [r4, #{H_ARMED}];
            ldr r5, [r4, #{H_CELL_A}]; ldr r6, [r5]; {constant('r0', base + 0x200 | 1)}
            cmp r6, r0; bne a_no; ldr r0, [r4, #{H_ORIG_A}]; str r0, [r5]; orr r7, r7, #1;
            a_no: ldr r5, [r4, #{H_CELL_B}]; ldr r6, [r5]; {constant('r0', base + 0x280 | 1)}
            cmp r6, r0; bne b_no; ldr r0, [r4, #{H_ORIG_B}]; str r0, [r5]; orr r7, r7, #2;
            b_no: dsb sy; mov r0, r7; pop {{r4, r5, r6, r7, pc}}'''),
    ]
    stub_a = f'''push.w {{r0, r1, r2, r3, r4, r5, r6, lr}}; {hdr}
        ldr r5, [r4, #{H_NA}]; ldr r6, [r4, #{H_MAXA}]; cmp r5, r6; bhs a_full;
        mrrc p15, #0, r2, r3, c14; {constant('r6', base + LOG_A)} add.w r6, r6, r5, lsl #4;
        str r2, [r6]; str r3, [r6, #4]; str r0, [r6, #8]; str r1, [r6, #12];
        adds r5, #1; str r5, [r4, #{H_NA}];
        a_full: pop.w {{r0, r1, r2, r3, r4, r5, r6, lr}};
        {constant('r12', base)} ldr.w r12, [r12, #{H_ORIG_A}]; bx r12'''
    stub_b = f'''push.w {{r0, r1, r2, r3, r4, r5, r6, lr}}; {hdr}
        ldr r5, [r4, #{H_NB}]; ldr r6, [r4, #{H_MAXB}]; cmp r5, r6; bhs b_full;
        mrrc p15, #0, r2, r3, c14; {constant('r6', base + LOG_B)} add.w r6, r6, r5, lsl #4;
        str r2, [r6]; str r3, [r6, #4]; str r0, [r6, #8];
        ldr r2, [r4, #{H_RING}]; ldr r2, [r2]; str r2, [r6, #12];
        adds r5, #1; str r5, [r4, #{H_NB}];
        b_full: pop.w {{r0, r1, r2, r3, r4, r5, r6, lr}};
        {constant('r12', base)} ldr.w r12, [r12, #{H_ORIG_B}]; bx r12'''
    # malloc(size, pool) for FEE4, which passes only r0 (heap pools: 0 = 16 MiB, 1 = 21 MiB, table 0xC1F96B98)
    wraps = [(f'malloc{k}', f"movs r1, #{k}; {constant('r12', MALLOC | 1)} bx r12") for k in (0, 1)]
    # copy: words from any address (outside the FEE2 read window, e.g. 0xF... ISP buffers) into the probe;
    # descriptor {src, dst, count} at COPY_DESC, returns the count copied
    wraps.append(('copy', f'''push {{r4, lr}}; {constant('r4', base + COPY_DESC)}
        ldr r1, [r4]; ldr r2, [r4, #4]; ldr r3, [r4, #8]; mov r0, r3;
        cp_loop: cbz r3, cp_done; ldr r12, [r1], #4; str r12, [r2], #4; subs r3, #1; b cp_loop;
        cp_done: dsb sy; pop {{r4, pc}}'''))
    slots = {'ping': 0x40, 'install': 0x80, 'uninstall': 0x100, 'stub_a': 0x200, 'stub_b': 0x280,
             'malloc0': 0x380, 'malloc1': 0x390, 'copy': 0x3A0}
    out = bytearray(LOG_A - CODE)
    for name, src in routines + [('stub_a', stub_a), ('stub_b', stub_b)] + wraps:
        at = base + slots[name]
        blob = assemble(src, at)
        nxt = sorted(v for v in slots.values() if v > slots[name])
        limit = (nxt[0] if nxt else LOG_A) - slots[name]
        if len(blob) > limit:
            raise ValueError(f'{name} {len(blob)} bytes > slot {limit}')
        out[slots[name] - CODE:slots[name] - CODE + len(blob)] = blob
    return bytes(out), {k: base + v for k, v in slots.items()}


def build(base):
    """Returns (image of header+code, entry addresses). Logs need no upload: counters start at 0."""
    if base & 0xF:
        raise ValueError('probe base must be 16-aligned')
    body, entries = code(base)
    return header() + body, entries


def resident(read_words, base):
    """True only if the probe image is really at base (read-only check). NEVER FEE4 into a heap address before
    this: after a power cycle the old address holds foreign data and a call there crashes the camera
    (2026-11-15: a stale ping right after a reboot)."""
    img, _ = build(base)
    want = struct.unpack(f'<{len(img) // 4}I', img)
    got = read_words(base, len(want))
    return got[0] == MAGIC and all(g == x for i, (g, x) in enumerate(zip(got, want)) if CODE <= i * 4 < COPY_DESC)


def parse(header_words, log_a, log_b):
    """header_words: 16 words; log_*: raw bytes. Returns dict with decoded records (t as 64-bit ticks)."""
    h = header_words
    rec = lambda raw: [(lo | hi << 32, a, b) for lo, hi, a, b in struct.iter_unpack('<4I', raw)]
    return dict(magic=h[0], armed=h[1], orig_a=h[2], orig_b=h[3], n_a=h[4], n_b=h[5], frq=h[8], pings=h[9],
                mask=h[10], a=rec(log_a), b=rec(log_b))


if __name__ == '__main__':
    img, ent = build(int(sys.argv[1], 16) if len(sys.argv) > 1 else 0xC8000000)
    print(len(img), {k: hex(v) for k, v in ent.items()})
