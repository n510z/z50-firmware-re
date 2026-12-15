"""Cascade C2 on top of the live S149 layout (live_layout.py must have run: pool 0x1B = 2 x 3984 x 2688 x 2).

  a   c1 (T1/T2 7/5, resizer 4000 x RH) + ISP row 5 crop/out H + a RAM copy of the post-ISP geometry table
      (flash 0x113691E0..0x11369700; code literals 0x10123098 / 0x10125408 / 0x101264E4 -> copy) whose 4K rows carry
      IMP buffer 3980 x (CH+4), crop 3976 x CH, half 3980 x (CH+4)/2. Encoder and file size stay as they are:
      expect the full sensor height squeezed into the usual clip (proves IMP output above 2240 rows).
  b1  a + scaler output 3840 x H: central size table (PRM flag 4, both accessors) + encoder input frame geometry:
      plane height H+16 in the frame descriptor 0x101271C4 (`movw r2,#0x880` -> code word 0x10127224), ring slot
      literal 0x10127690, geometry pair (3984, 2176). Encoder still crops its usual 3216 x 2160: expect the top-left
      part of a 3840 x H frame, square pixels.
  b   b1 + encoder 3840 x H (PRM P+0xBE0/4) + reference frames (step literal 0x10293954: ref 0 grows in place,
      ref 1 in the free memory after the live pool 0x1B).
The frame descriptor is built for every frame, so the code word, the slot literal and the table stay until the
take has stopped (`hold`, kept in c2-hold.json; `c2.py restore` puts them back after a crash of this script).
Usage: c2.py a|b1|b [--rh 2688] [--ch 2652] [--h 2560] [--seconds 3] [--d0a0 N] [--dry]   /   c2.py restore"""
import argparse, json, struct, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc
import profiles as pf
import pdaf_fields

BASE = 0x10020000
IMG = pf.S144.read_bytes()
GEO_LO, GEO_HI, GEO_4K = 0x113691E0, 0x11369700, 0x1136941C
GEO_RAM = 0xD038E200                               # scratch page of live_layout.py (+0 pool table, +0x150 records)
GEO_LITS = (0x10123098, 0x10125408, 0x101264E4)
# Noise-reduction pyramid heights (docs/12 par. 12.3, docs/25 par. 7): table 0x11369084 (h<<16|w, 5 entries per
# mode group, quarter then eighth) is read by the builders 0x10125AA4 / 0x10125E30 through these two literals.
# The 4K group declares 1000x567 / 500x284 (= 2268 resizer rows); the tall frame needs ~2644 rows.
# Pool 34 (ch2 pyramid) slot 0x351A00 holds quarter 4512 B/row + eighth 1504 B/row -> at most 661/330 rows.
PYR_LO, PYR_HI, PYR_RAM = 0x11369084, 0x11369174, 0xD038E800
PYR_LITS = (0x10125C4C, 0x10126068)
PYR_Q4K, PYR_E4K, PYR_SLOT = 0x113690E8, 0x11369160, 0x351A00
lc.GROUPS['imp'] += [('imp0_out', 0x203803D0, 0x20), ('imp1_out', 0x203C03D0, 0x20)]

ENC_STRIDE = 3984                                  # 0x101271C4: movw r0,#0xf90
DESC_SITE, DESC_STOCK = 0x10127224, 0x84220280     # hw2 of `movw r2,#0x880` + `strh r2,[r4,#0x20]`
SLOT_LIT, SLOT_STOCK = 0x10127690, 0xC6CC00        # 0x1012731E: ring slot of the 4K frame region
RING_SITE = 0x100AE42C                             # movs r1,#count (byte 2 of the word)
STEP_LIT, STEP_STOCK = 0x10293954, 0xBDD800
REF_BASE, REF_REGION = 0xF5553400, 0x17BB000       # ENCTEST 2: ref 0 (constant), room once ref 1 has moved out
RUNTIME, REGIONS = 0xC1F1DBE4, 0xC1F20934
ENC_PARAMS_PTR, ENC_CTX_PTR = 0xC180A7E8, 0xC180A7F0
HOLD = HERE / 'c2-hold.json'
ok = lambda a: 0x80000000 <= a < 0xD1000000


IMP_XY = 0x11369494 + 20                           # S123: IMP_RECT rows (3980, 2240) x 5, then (10, 14) x 5
# (crop H, IMP Y, pyramid quarter H) -> (ISP X, crop W, IMP X).
# S199 keeps Field's width and pyramid, with four fewer rows at the bottom.
WIDE_PRESETS = {
    (2652, 4, 666): (5, 3980, 8),
    (2656, 2, 668): (5, 3980, 8),
    (2660, 2, 670): (3, 3988, 4),
    (2656, 2, 670): (3, 3988, 4),
}
WIDE_NAMES = {f'c2b-2688-{ch}-3840x2560-s26-i{y}-p{q}': values
              for (ch, y, q), values in WIDE_PRESETS.items()}


def geometry(ch, plane=None, impy=None, *, wide=False, q=None):
    """table copy: every (3980,2240) / (3976,2236) / (3980,1120) pair in the 4K rows -> the taller frame;
    with plane also the scaler output plane (3984,2176) -> (3984,plane)."""
    blob = bytearray(IMG[GEO_LO - BASE:GEO_HI - BASE])
    crop, impx = 3976, 10
    if wide:
        if q is None:  # Keep the original W4, W2 and Field defaults for offline callers.
            q = {2652: 666, 2656: 668, 2660: 670}.get(ch)
        if plane != 2576 or (ch, impy, q) not in WIDE_PRESETS:
            raise ValueError('Unexpected wide geometry')
        _, crop, impx = WIDE_PRESETS[ch, impy, q]
        if ((crop+4+15)&~15)*(ch+4)*2 > 0x146D000:
            raise ValueError('Wide IMP stride exceeds S149 slot')
    swap = {(3980, 2240): (crop+4, ch + 4), (3976, 2236): (crop, ch),
            (3980, 1120): (crop+4, (ch + 4) // 2)}
    want = 5 + 5 + 5 + 3 + 3
    if plane:
        swap[(ENC_STRIDE, 2176)] = (ENC_STRIDE, plane)
        want += 2
    n = 0
    for off in range(GEO_4K + 0x78 - GEO_LO, GEO_4K + 0x140 - GEO_LO, 4):
        pair = struct.unpack_from('<2H', blob, off)
        if pair in swap:
            struct.pack_into('<2H', blob, off, *swap[pair])
            n += 1
    if n != want:
        raise ValueError(f'geometry table: {n} pairs changed, expected {want}')
    if impy is not None:                               # IMP output window origin: 5 x (w, h), then 5 x (x, y)
        for off in range(IMP_XY - GEO_LO, IMP_XY - GEO_LO + 20, 4):
            if struct.unpack_from('<2H', blob, off) != (10, 14):
                raise ValueError('IMP window origin is not (10, 14)')
            struct.pack_into('<2H', blob, off, impx, impy)
    return bytes(blob)


def expanded_slot(c, q=666):
    tools = str(HERE.parents[2] / 'open+lut' / 's174-tools')
    if tools not in sys.path:
        sys.path.insert(0, tools)
    from s195_switch import check_layout
    if c.identity() != dict(version=148, movie_gate=1) or c.prop(0xd1a6)!=1:
        raise ValueError('S195 requires USBW 148 in movie mode')
    return check_layout(c, 3, True, q)['region'][3]


def pyramid(q, *, camera=None):
    """RAM copy of the pyramid size table with the 4K group set to 1000 x q / 500 x q//2."""
    e = q // 2
    slot = expanded_slot(camera, q) if q in (666,668,670) and camera is not None else PYR_SLOT
    if not 567 <= q <= 672 or 4512 * q + 1504 * e > slot:
        raise ValueError(f'--pyr {q}: 567..661 (quarter 4512*q + eighth 1504*q/2 must fit slot {PYR_SLOT:#x})')
    blob = bytearray(IMG[PYR_LO - BASE:PYR_HI - BASE])
    for base, old, new in ((PYR_Q4K, (1000, 567), (1000, q)), (PYR_E4K, (500, 284), (500, e))):
        for k in range(5):
            off = base - PYR_LO + 4 * k
            if struct.unpack_from('<2H', blob, off) != old:
                raise ValueError(f'pyramid table {base + 4 * k:#x} is not {old}')
            struct.pack_into('<2H', blob, off, *new)
    return bytes(blob)


def profile_a(rh, ch):
    if ch % 4 or ch + 4 + 14 > rh or 3984 * (ch + 4) * 2 > 0x146D000:
        raise ValueError('crop H: multiple of 4, CH + 18 <= RH, IMP frame within the 2688-row slot')
    p = pf.c1(rh)
    p['name'] = f'c2a-{rh}-{ch}'
    p['ops'] += [('ram', pf.ROW5 + 0x14, ch, pf.ROW5_STOCK[5], 'ISP row 5 crop H'),
                 ('ram', pf.ROW5 + 0x1C, ch, pf.ROW5_STOCK[7], 'ISP row 5 out H')]
    p['ops'] += [('lit', a, GEO_RAM + GEO_4K - GEO_LO, GEO_4K, f'geometry table literal {a:#x}') for a in GEO_LITS]
    return p


def widen(p):
    """Expand row 5 only. Keep the same 4000-pixel T1 and 3840-pixel H.264."""
    if p['name'] not in WIDE_NAMES:
        raise ValueError('Unrecognized wide preset')
    x, width, _ = WIDE_NAMES[p['name']]
    index = next(i for i, op in enumerate(p['ops']) if op[1] == GEO_LITS[0])
    p['ops'][index:index] = [('ram', pf.ROW5 + 4*i, value, pf.ROW5_STOCK[i], 'ISP row 5 '+note)
                             for i, value, note in ((2,x,'offX'), (4,width,'crop W'), (6,width,'out W'))]
    p['name'] += f'-x{x}'


def frame_plan(h):
    """Encoder input frame for H rows the way 0x101271C4 lays it out: Y at the slot, C at stride * (plane + 4)."""
    if h % 16 or not 2160 < h <= 2880:
        raise ValueError('H: multiple of 16, 2176..2880')
    plane = h + 16
    if plane >> 11 != 1:
        raise ValueError('plane height must keep the movw i bit (0x800..0xFFF)')
    hw2 = ((plane >> 8) & 7) << 12 | 2 << 8 | plane & 0xFF          # movw r2,#plane second halfword
    slot = (ENC_STRIDE * (plane + 4) * 3 // 2 + 0x3FF) & ~0x3FF      # stock: 3984 * 2180 * 1.5 -> 0xC6CC00
    return dict(plane=plane, word=(DESC_STOCK & 0xFFFF0000) | hw2, slot=slot,
                c_off=(ENC_STRIDE * (plane + 4) + 0xFF) & ~0xFF)


def profile_b(rh, ch, h, encoder, ref1, scaler=True, w=3840):
    if w % 16 or not 3840 <= w <= 3968:
        raise ValueError('W: multiple of 16, 3840..3968 (ISP row 5 crop is 3976, stride 3984)')
    p = profile_a(rh, ch)
    p['name'] = f"c2{'b' if scaler else 'e'}{'' if encoder else '1'}-{rh}-{ch}-{w}x{h}"
    size = struct.pack('<2H', w, h)
    if scaler:
        p['ops'] += [('prm', lc.PRM['size1'], size, 'size'), ('prm', lc.PRM['size2'], size, 'size')]
    if encoder:
        ref = w * h * 3 // 2
        if ref > REF_REGION or ref1 % 0x1000:
            raise ValueError('reference frame does not fit the in-place region')
        p['ops'] += [('prm', lc.PRM['enc_w'], struct.pack('<2I', w, h), None),
                     ('lit', STEP_LIT, (ref1 - REF_BASE) & 0xFFFFFFFF, STEP_STOCK, 'encoder ref step 0x10293954')]
    return p


def evict(c, addr):
    """push the patched code line out of the L1 D-cache (way 8 KiB) so that instruction fetch sees it"""
    for _ in range(3):
        for k in range(1, 25):
            c.words(lc.alias(addr) + k * 0x2000, 4)


# Stop path, pool 0x2E frame (0x100B2F40 / 0x100B2E1E): the frame class is chosen by `cmp.w #0xf00` on the width
# (else 1080p class -> camera 2026-11-15: W 3968 records, then the stop hangs) and `cmp.w #0x870` on the height.
# Thumb-2 immediates 0xF00 / 0x870 = byte << 4 (imm8 = byte & 0x7F in the low byte of the second halfword).
CLASS_SITES = ((0x100B2E44, 0x46B16F70, 0, 'w'), (0x100B2F5C, 0x6F70F5B1, 16, 'w'), (0x100B2E5C, 0x6F07F5B0, 16, 'h'))


def class_ops(w, h):
    ops = []
    for addr, stock, shift, which in CLASS_SITES:
        if struct.unpack_from('<I', IMG, addr - BASE)[0] != stock:
            raise ValueError(f'class compare at {addr:#x} moved')
        v = w if which == 'w' else h
        if v % 16 or not 0x800 <= v < 0x1000:
            raise ValueError('size not encodable as a shifted byte')
        ops.append((addr, stock, stock & ~(0x7F << shift) | ((v >> 4) & 0x7F) << shift))
    return ops


def hold_apply(c, plan, ring=None, size=None):
    if HOLD.exists():
        raise lc.Fail('c2-hold.json exists: run `c2.py restore` first')
    ops = [(DESC_SITE, DESC_STOCK, plan['word']), (SLOT_LIT, SLOT_STOCK, plan['slot'])]
    if size:
        ops += class_ops(*size)
    if ring:                                                       # movs r1,#count: read once at record start
        cur = c.word(lc.alias(RING_SITE))
        ops.append((RING_SITE, cur, (cur & ~0xFF0000) | ring << 16))
    for addr, old, _ in ops:
        got = c.word(lc.alias(addr))
        if got != old:
            raise lc.Fail(f'{addr:#x} reads {got:#x}, expected {old:#x}')
    HOLD.write_text(json.dumps([dict(addr=a, old=o, new=n) for a, o, n in ops]))
    for addr, _, new in ops:
        c.write(lc.alias(addr), struct.pack('<I', new))
    for addr in {a & ~0x3F for a, _, _ in ops}:
        evict(c, addr)


def hold_revert(c):
    if not HOLD.exists():
        return 'nothing held'
    for j in json.loads(HOLD.read_text()):
        c.write(lc.alias(j['addr']), struct.pack('<I', j['old']))
        if c.word(lc.alias(j['addr'])) != j['old']:
            raise lc.Fail(f"restore of {j['addr']:#x} did not stick")
    for addr in {j['addr'] & ~0x3F for j in json.loads(HOLD.read_text())}:
        evict(c, addr)
    HOLD.unlink()
    return 'code word + slot literal restored'


def during(c):
    """reads of the running take: frame region of pool 0x2D, encoder context (input frames, refs), coded size"""
    out = {}
    e = c.words(REGIONS + 0x2D * 56, 14)
    out['regions_2d'] = [[hex(x) for x in c.words(p, 6)] for p in e[1:11] if ok(p)]
    out['movie_cfg'] = [hex(w) for w in c.words(0xC1D7722C, 12)]
    ctx = c.word(ENC_CTX_PTR)
    if ok(ctx):
        cw = c.words(ctx, 16)
        out['ctx'] = [hex(w) for w in cw]
        if ok(cw[2]):
            out['refs'] = [hex(w) for w in c.words(cw[2], 4)]
        for k in (3, 5):
            if ok(cw[k]):
                out[f'input{k}'] = [hex(w) for w in c.words(cw[k], 0x58 // 4)]
    ptr = c.word(ENC_PARAMS_PTR)
    if ok(ptr):
        hw = [x for w in c.words(ptr, 0x68) for x in (w & 0xFFFF, w >> 16)]
        out['coded'] = next(((a, b) for a, b in zip(hw, hw[1:])
                             if 640 <= a <= 8192 and 360 <= b <= 8192 and a % 16 == 0 and a > b and b % 8 == 0), None)
    # final scaler: RAM image of its registers (0x1012a2d6 writes 0xc18b6630) and the command list of unit 0x2020
    out['scaler_img'] = [hex(w) for w in c.words(0xC18B6600, 0x100 // 4)]
    out['unit2020'] = [hex(w) for w in c.words(0xC920B200, 0x300 // 4)]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stage', choices=['a', 'b1', 'b', 'e', 'restore'])
    ap.add_argument('--ref1', type=lambda s: int(s, 0), help='address of encoder reference frame 1 (default: '
                    'right after the live pool 0x1B; 0xF236B000 = the vacated stock pool 0x1B)')
    ap.add_argument('--rh', type=int, default=2688)
    ap.add_argument('--ch', type=int)
    ap.add_argument('--h', type=int, default=2560)
    ap.add_argument('--w', type=int, default=3840, help='scaler / encoder width (central size table), up to 3968')
    ap.add_argument('--class', dest='klass', action='store_true',
                    help='stop path: treat W x H as the 4K frame class (needed for W != 3840)')
    ap.add_argument('--ring', type=int, help='frame ring length for this take (default: as live_layout left it)')
    ap.add_argument('--start', type=int, help='sensor window start row (firmware default 2; 26 removes the PDAF stripes)')
    ap.add_argument('--preset', choices=['verified-tall', 's194-25p'],
                    help='verified-tall: 2640 at 24/25p. s194-25p: 2624, IMP Y4, 660, adjacent STOP')
    ap.add_argument('--pdaf-field', action='append', type=pdaf_fields.parse_field, default=[],
                    metavar='OFFSET:SIZE:VALUE', help='experimental S101 structure override; repeat up to 8 times')
    ap.add_argument('--offy', type=int, help='ISP row 5 crop offset Y in half rows (stock 8)')
    ap.add_argument('--impy', type=int, help='IMP output window first row (stock 14): lower = picture taken higher')
    ap.add_argument('--seconds', type=float, default=3.0)
    ap.add_argument('--d0a0', type=int, help='movie size/fps code for the take (0 4K30, 1 4K25, 2 4K24)')
    ap.add_argument('--pyr', type=int, help='noise pyramid quarter height for the take (stock 567; 660 covers ch 2640)')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--adjacent-stop', action='store_true',
                    help='experimental C2b: restore journal words first and clear PRM1 immediately before STOP')
    ap.add_argument('--split-stop', action='store_true',
                    help='S196: retain movie tables until UHD preview resumes (S195 666 only)')
    ap.add_argument('--wide', action='store_true', help='W4, W2, Field or Guard trial with split STOP')
    a = ap.parse_args()
    if a.wide:
        if a.stage != 'b' or a.preset or (a.ch, a.impy, a.pyr) not in WIDE_PRESETS:
            ap.error('--wide requires W4 (2652/4/666), W2 (2656/2/668), Field (2660/2/670) or Guard (2656/2/670)')
        a.split_stop = True
    if a.split_stop:
        if not a.wide and (a.pyr != 666 or a.ch not in (None, 2652) or a.preset):
            ap.error('--split-stop requires the S195 666 trial with CH 2652')
        a.adjacent_stop = True
    if a.adjacent_stop and a.stage != 'b':
        ap.error('--adjacent-stop requires stage b')
    if a.preset == 's194-25p':
        if (a.stage != 'b' or a.w != 3840 or a.h != 2560 or a.rh != 2688 or a.klass
                or a.ring is not None or a.offy is not None or a.pdaf_field):
            ap.error('s194-25p requires stage b, 3840x2560, rh 2688 and no overrides')
        for name, value in [('start',26), ('ch',2624), ('pyr',660), ('impy',4),
                            ('d0a0',1), ('ref1',0xf236b000)]:
            if getattr(a,name) not in (None,value):
                ap.error(f's194-25p requires --{name} {value}')
            setattr(a,name,value)
        a.adjacent_stop = True
    elif a.preset:
        if a.stage != 'b' or a.w != 3840 or a.h != 2560 or a.rh != 2688:
            ap.error('verified-tall requires stage b, 3840x2560, rh 2688')
        for name, value in [('start', 26), ('ch', 2640), ('pyr', 660)]:
            old = getattr(a, name)
            if old is not None and old != value:
                ap.error(f'verified-tall requires --{name} {value}; omit --preset for experiments')
            setattr(a, name, value)
        if a.d0a0 not in (None, 1, 2) or a.offy is not None or a.impy is not None or a.pdaf_field:
            ap.error('verified-tall: only 24/25p, no offset or experimental PdAf overrides')
        a.d0a0 = 2 if a.d0a0 is None else a.d0a0
        a.ref1 = 0xF236B000 if a.ref1 is None else a.ref1
    a.ch = 2652 if a.ch is None else a.ch
    pdaf_ops = pdaf_fields.operations(a.pdaf_field)
    if a.stage == 'restore':
        with lc.WpdCamera() as cam:
            c = lc.Cam(cam)
            c.identity()
            print(lc.revert(c, force=True), '/', hold_revert(c))
        return
    plan = frame_plan(a.h) if a.stage in ('b1', 'b') else None      # e: encoder + refs only (ENCTEST 2 ladder)
    if a.impy is not None and not (2 <= a.impy <= 14 and a.impy % 2 == 0):
        ap.error('--impy: even, 2..14')
    large = a.pyr in (666,668,670)
    if large and (a.stage != 'b' or (a.w, a.h, a.rh) != (3840,2560,2688)
                  or a.start!=26 or (not a.wide and (a.pyr!=666 or a.impy!=4 or a.ch not in (2640,2648,2652)))
                  or a.offy is not None or a.klass or a.ring is not None or pdaf_ops
                  or a.d0a0!=1 or a.ref1!=0xf236b000 or not a.adjacent_stop):
        ap.error('Large pyramid requires the 25p trial with a separate encoder reference')
    geo = geometry(a.ch, plan and plan['plane'], a.impy, wide=a.wide, q=a.pyr)
    pyr = pyramid(a.pyr) if a.pyr is not None and not large else None
    def build(ref1):
        p = profile_a(a.rh, a.ch) if a.stage == 'a' else \
            profile_b(a.rh, a.ch, a.h, a.stage != 'b1', ref1, scaler=a.stage != 'e', w=a.w)
        if a.start is not None:
            # S96 sensor patch table (P+0x900 count, P+0x904 {register, halfword index, value, 0}): register 0 frame,
            # halfwords 13/14 = window start, 15/16 = rows. Measured boundary: 3439.5 < L < 3451 (docs/29 §10).
            if a.start % 2 or not 0 <= a.start <= 38 or (a.start + 475) % 12 != 9:
                raise ValueError('--start: even, (start + 475) % 12 == 9 -> 2, 14, 26, 38')
            ent = [(0, 13, a.start & 0xFF), (0, 14, a.start >> 8), (0, 15, 3780 & 0xFF), (0, 16, 3780 >> 8)]
            p['ops'] += [('prm', 0x904, b''.join(struct.pack('<4H', r, i, v, 0) for r, i, v in ent), None),
                         ('prm', 0x900, struct.pack('<I', len(ent)), None)]
            p['name'] += f'-s{a.start}'
        if a.offy is not None:
            if not 1 <= a.offy <= 8 or 2 * a.offy + a.ch + 2 > a.rh:
                raise ValueError('--offy: 1..8')
            p['ops'] += [('ram', pf.ROW5 + 0xC, a.offy, pf.ROW5_STOCK[3], 'ISP row 5 offY')]
            p['name'] += f'-y{a.offy}'
        if a.impy is not None:
            p['name'] += f'-i{a.impy}'
        if a.pyr is not None:
            p['ops'] += [('lit', l, PYR_RAM, PYR_LO, f'pyramid table literal {l:#x}') for l in PYR_LITS]
            p['name'] += f'-p{a.pyr}'
        if pdaf_ops:
            p['ops'] += pdaf_ops
            p['name'] += '-pdaf-' + '-'.join(f'{o:x}_{v:x}' for o, _, v in a.pdaf_field)
        if a.wide:
            widen(p)
        return p
    if a.dry:
        prof = build(a.ref1 or 0xB2C3E000)
        for op in prof['ops']:
            print(op[0], hex(op[1]), op[-1] if op[0] != 'prm' else f'{len(op[2])} bytes flag {op[3]}',
                  hex(op[2]) if op[0] != 'prm' else op[2][:8].hex())
        print('plan', plan and {k: hex(v) for k, v in plan.items()})
        return
    with lc.WpdCamera() as cam:
        c = lc.Cam(cam)
        c.identity()
        if pdaf_ops:
            # Check both the trampoline and its implementation against the selected S144 bytes.
            site = 0x1011643A
            target = struct.unpack_from('<I', IMG, site + 6 - BASE)[0] & ~1
            if not BASE <= target < BASE + len(IMG) - 192:
                raise lc.Fail('PdAf hook target outside selected image')
            for addr, length in ((site, 10), (target, 192)):
                if c.read(addr, length) != IMG[addr - BASE:addr - BASE + length]:
                    raise lc.Fail(f'PdAf hook mismatch at {addr:#x}; nothing applied')
        if c.word(0xD0395EC4) != 0x3154474F:
            sys.exit('select the Open Gate frame size first')
        # camera 2026-11-15: ACT forced to OGT1 by hand while the sensor still read 3174 rows -> garbage + crash
        if c.word(0x2006123C) != pf.SENSOR_ROWS:
            sys.exit(f'sensor reads {c.word(0x2006123C)} rows, not {pf.SENSOR_ROWS}: select Open Gate in the menu')
        b1, d2 = c.words(RUNTIME + 0x1B * 0x68, 4), c.words(RUNTIME + 0x2D * 0x68, 4)
        if b1[3] != 0x146D000:
            sys.exit(f'pool 0x1B slot {b1[3]:#x}: run live_layout.py first')
        ref1 = a.ref1 or b1[1] + b1[2]                             # default: first byte after the live pool 0x1B
        if a.ref1 and not (0xF236B000 <= ref1 and ref1 + a.w * a.h * 3 // 2 <= 0xF4575C00):
            sys.exit('--ref1: only inside the vacated stock pool 0x1B (0xF236B000..0xF4575C00)')
        if large:
            pyr = pyramid(a.pyr, camera=c)
        if not a.ref1 and plan:
            tag = c.word(0xc261ef5c)
            if tag:
                if tag >> 16 != 0x122 or (tag & 0xffff) >= 10:
                    sys.exit('unknown pyramid region')
                ptr = c.word(0xc1f210a8 + 4 * (tag & 0xffff))
                if not ok(ptr) or ptr % 4:
                    sys.exit('missing pyramid region')
                handle, addr, length = c.words(ptr,3)
                if handle != tag or (addr < ref1+a.w*a.h*3//2 and ref1 < addr+length):
                    sys.exit('cannot reserve encoder reference over pyramid region')
        if plan:
            ring = a.ring or c.word(lc.alias(RING_SITE)) >> 16 & 0xFF
            if not 30 <= ring <= 60 or ring * plan['slot'] > d2[2] or d2[1] + d2[2] > b1[1]:
                sys.exit(f"ring {ring} x {plan['slot']:#x} does not fit pool 0x2D {d2[2]:#x}")
            if ref1 % 0x1000 or (not a.ref1 and ref1 + 3840 * a.h * 3 // 2 > 0xB987D000):
                sys.exit(f'no room for reference frame 1 at {ref1:#x}')
            print(f"ring {ring} x {plan['slot']:#x}, plane {plan['plane']}, C at +{plan['c_off']:#x}, ref1 {ref1:#x}")
        prof = build(ref1)
        cur = c.words(GEO_RAM, len(geo) // 4)
        if sum(bin(x ^ 0x55555555).count('1') for x in cur) > 10 * len(cur) and \
                struct.pack(f'<{len(cur)}I', *cur)[:GEO_4K - GEO_LO] != geo[:GEO_4K - GEO_LO]:
            sys.exit(f'scratch {GEO_RAM:#x} is in use')
        c.write(GEO_RAM, geo)
        if a.wide and c.read(GEO_RAM,len(geo)) != geo:
            sys.exit('S197 geometry readback failed')
        if pyr:
            c.write(PYR_RAM, pyr)
            if c.read(PYR_RAM, len(pyr)) != pyr:
                sys.exit('pyramid table copy did not verify')
        if plan:
            hold_apply(c, plan, a.ring, (a.w, a.h) if a.klass else None)
        try:
            def take_during(camera):
                result = during(camera) if a.stage != 'a' else {}
                if pdaf_ops:
                    result['pdaf'] = dict(fields=a.pdaf_field,
                        hits=camera.word(lc.P + pdaf_fields.HITS),
                        original=camera.read(0xC261EB6C, 0x80).hex(),
                        patched=camera.read(lc.P + pdaf_fields.COPY, 0x80).hex(),
                        registers=camera.read(0x2006B348, 0x78).hex())
                return result
            if large:
                expanded_slot(c, a.pyr)
            rep = lc.record(c, prof, seconds=a.seconds, at=(0.5, 1.5), groups=('resizer', 'imp', 'prm', 'rows'),
                            d0a0=a.d0a0, during=take_during, adjacent_stop=a.adjacent_stop,
                            split_stop=a.split_stop)
        finally:
            if plan:
                if a.split_stop and lc.load_state().get('applied'):
                    lc.wait_preview(c)
                time.sleep(1.0)
                print(hold_revert(c))
    s = rep['snaps']
    print(json.dumps(rep['steps']))
    for name in ('preview', 'rec_0.5s', 'rec_1.5s', 'after'):
        sn = s.get(name, {})
        pick = {k: sn[k] for k in ('line_count', 'imp0_size', 'imp0_lines', 'imp0_rect', 'imp0_out', 'imp1_out',
                                   'isp_row5', 'isp_status') if k in sn}
        print(name, json.dumps(pick))
    print('during', json.dumps(rep.get('during'), indent=1))
    print('hits', rep.get('hits_before_stop'), '\n', rep['file'])


if __name__ == '__main__':
    main()
