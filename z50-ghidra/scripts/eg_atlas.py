# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a whole-image atlas of a decoded Z50 EG: calls, functions, literals, constants, strings.

Static, deterministic, no decompiler. Thumb-2 patterns are decoded at every halfword of
the code region (detected by BL density), so the atlas is a candidate index, not a proof:
data inside code can produce spurious hits and indirect calls (blx rX, function-pointer
tables) are only visible as literal values. Confirm anything you patch by disassembly,
native execution (Unicorn/QEMU) or a camera log.

Tables in the SQLite output (one database per EG SHA-256):
  calls(site, target, kind)           bl / blx / b.w tail branches into function entries
  functions(addr, prologue, callers)  BL targets (+ prologue kind: push/stmdb/none)
  literals(site, lit_addr, value)     pc-relative loads (ldr rX,[pc,#]) and their words
  adr(site, value)                    adr / add rX,pc,# address computations
  imm(site, kind, value)              movw/movt immediates and resolved movw+movt pairs
  strings(addr, text)                 ASCII strings >= 6 chars
  meta(key, value)
Every site is attributed to its function by the nearest preceding entry (column func).
Query with scripts/eg_query.py.
"""
import argparse
import hashlib
import json
import sqlite3
import struct
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = 0x10020000
BLOCK = 0x10000


def halfwords(data):
    n = len(data) // 2
    return np.frombuffer(data[:n*2], dtype='<u2').astype(np.uint32)


def decode_bl(h1, h2, addr):
    """Vectorised Thumb-2 BL/BLX imm (h1=F000.., h2 = D000 BL / C000 BLX)."""
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = 1 - (j1 ^ s)
    i2 = 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3ff) << 12) | ((h2 & 0x7ff) << 1)
    off = off.astype(np.int64) - (s.astype(np.int64) << 25)
    target = addr.astype(np.int64) + 4 + off
    blx = (h2 & 0x1000) == 0
    target = np.where(blx, target & ~3, target)
    return target, blx


def decode_bw(h1, h2, addr):
    """Thumb-2 B.W T4 (h1 F000.., h2 9000 pattern)."""
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = 1 - (j1 ^ s)
    i2 = 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3ff) << 12) | ((h2 & 0x7ff) << 1)
    off = off.astype(np.int64) - (s.astype(np.int64) << 25)
    return addr.astype(np.int64) + 4 + off


def movw_imm(h1, h2):
    return ((h1 & 0xf) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xff)


def build(image, out_path, code_end=None):
    t0 = time.time()
    hw = halfwords(image)
    n = len(hw)
    addr = BASE + np.arange(n, dtype=np.int64) * 2
    h1, h2 = hw[:-1], np.append(hw[1:], 0)[:-1]
    a = addr[:-1]
    size = len(image)

    # --- BL/BLX everywhere, then code region from BL density -------------------
    is_bl = ((h1 & 0xf800) == 0xf000) & (((h2 & 0xd000) == 0xd000) | ((h2 & 0xd001) == 0xc000))
    tgt, blx = decode_bl(h1, h2, a)
    in_img = (tgt >= BASE) & (tgt < BASE + size)
    bl_idx = np.nonzero(is_bl & in_img)[0]
    # Code blocks: >= 6 'bx lr' (0x4770) per 64 KiB; random data almost never has it.
    # BL density does not separate code from data (random words match ~1/256).
    nblk = size // BLOCK + 1
    bxlr = np.bincount(((addr[hw == 0x4770] - BASE) // BLOCK).astype(np.int64), minlength=nblk)
    flag = bxlr >= 6
    first = int(np.argmax(flag))
    flag[:first] = True                      # kernel/ARM start before the first dense block
    if code_end is not None:
        flag[(code_end - BASE) // BLOCK:] = False
    code_end = BASE + (int(np.nonzero(flag)[0].max()) + 1) * BLOCK
    is_code = lambda x: flag[np.clip((x - BASE) // BLOCK, 0, nblk - 1).astype(np.int64)] & (x >= BASE) & (x < BASE + size)
    code = is_code(a)
    regions, start = [], None
    for i, f in enumerate(list(flag) + [False]):
        if f and start is None: start = i
        if not f and start is not None: regions.append((hex(BASE+start*BLOCK), hex(BASE+i*BLOCK))); start = None
    # Targets must also lie in code; two consecutive BL halves are not both counted.
    sel = is_bl & in_img & code & is_code(tgt)
    bl_sites = a[sel]; bl_targets = tgt[sel]; bl_kind = np.where(blx[sel], 'blx', 'bl')

    # --- function entries: BL targets (thumb: odd-free, even address) ----------
    entries, counts = np.unique(bl_targets, return_counts=True)
    def prologue(x):
        o = int(x) - BASE
        if o < 0 or o + 4 > size:
            return 'none'
        w = struct.unpack_from('<H', image, o)[0]
        if (w & 0xff00) in (0xb500, 0xb400) or (w & 0xfe00) == 0xb400:
            return 'push'
        if w == 0xe92d:
            return 'push.w'
        if struct.unpack_from('<I', image, o & ~3)[0] >> 16 == 0xe92d:
            return 'arm-stmdb'
        return 'none'
    funcs = [(int(e), prologue(e), int(c)) for e, c in zip(entries, counts)]
    entry_arr = np.array([f[0] for f in funcs], dtype=np.int64)

    def owner(sites):
        i = np.searchsorted(entry_arr, sites, side='right') - 1
        return np.where(i >= 0, entry_arr[np.maximum(i, 0)], 0)

    # --- B.W tail calls into known entries --------------------------------------
    is_bw = ((h1 & 0xf800) == 0xf000) & ((h2 & 0xd000) == 0x9000) & code
    bw_t = decode_bw(h1, h2, a)
    entry_set = set(entry_arr.tolist())
    bw_idx = np.nonzero(is_bw)[0]
    bw = [(int(a[i]), int(bw_t[i])) for i in bw_idx if int(bw_t[i]) in entry_set]

    # --- literals: ldr rX,[pc,#imm8*4] and ldr.w rX,[pc,#+-imm12] ---------------
    lit = []
    m16 = ((h1 & 0xf800) == 0x4800) & code
    for i in np.nonzero(m16)[0]:
        site = int(a[i]); la = ((site + 4) & ~3) + (int(h1[i]) & 0xff) * 4
        if BASE <= la < BASE + size - 3:
            lit.append((site, la, struct.unpack_from('<I', image, la - BASE)[0]))
    m32 = ((h1 == 0xf8df) | (h1 == 0xf85f)) & code
    for i in np.nonzero(m32)[0]:
        site = int(a[i]); imm = int(h2[i]) & 0xfff
        la = ((site + 4) & ~3) + (imm if int(h1[i]) == 0xf8df else -imm)
        if BASE <= la < BASE + size - 3:
            lit.append((site, la, struct.unpack_from('<I', image, la - BASE)[0]))

    # --- adr (T1 add rX,pc,#imm8*4 / T3 addw rX,pc,#imm12) -----------------------
    adr = []
    for i in np.nonzero(((h1 & 0xf800) == 0xa000) & code)[0]:
        site = int(a[i]); adr.append((site, ((site + 4) & ~3) + (int(h1[i]) & 0xff) * 4))
    m_adr32 = (((h1 & 0xfbff) == 0xf20f) | ((h1 & 0xfbff) == 0xf2af)) & ((h2 & 0x8000) == 0) & code
    for i in np.nonzero(m_adr32)[0]:
        site = int(a[i]); imm = ((int(h1[i]) >> 10) & 1) << 11 | ((int(h2[i]) >> 12) & 7) << 8 | (int(h2[i]) & 0xff)
        sub = (int(h1[i]) & 0xfbff) == 0xf2af
        adr.append((site, ((site + 4) & ~3) + (-imm if sub else imm)))

    # --- movw / movt, paired when movt of the same register follows within 8 insns ---
    is_movw = ((h1 & 0xfbf0) == 0xf240) & ((h2 & 0x8000) == 0) & code
    is_movt = ((h1 & 0xfbf0) == 0xf2c0) & ((h2 & 0x8000) == 0) & code
    imm = []
    movw_i = np.nonzero(is_movw)[0]
    movt_pos = {}
    for i in np.nonzero(is_movt)[0]:
        movt_pos.setdefault(int(h2[i] >> 8) & 0xf, []).append(int(i))
    for k in movt_pos:
        movt_pos[k] = np.array(movt_pos[k])
    for i in movw_i:
        v = int(movw_imm(h1[i], h2[i])); site = int(a[i]); rd = (int(h2[i]) >> 8) & 0xf
        imm.append((site, 'movw', v))
        p = movt_pos.get(rd)
        if p is not None:
            j = np.searchsorted(p, i + 2)
            if j < len(p) and p[j] - i <= 16:
                hi = int(movw_imm(h1[p[j]], h2[p[j]]))
                imm.append((site, 'movw+movt', (hi << 16) | v))
    for i in np.nonzero(is_movt)[0]:
        imm.append((int(a[i]), 'movt', int(movw_imm(h1[i], h2[i]))))

    # --- strings -----------------------------------------------------------------
    strings = []
    arr = np.frombuffer(image, dtype=np.uint8)
    printable = (arr >= 0x20) & (arr < 0x7f)
    edges = np.diff(np.concatenate(([0], printable.view(np.int8), [0])))
    starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]
    for s, e in zip(starts, ends):
        if e - s >= 6 and e < len(image) and image[e] == 0:
            strings.append((BASE + int(s), image[s:e].decode('ascii')))

    # --- write -------------------------------------------------------------------
    if out_path.exists():
        out_path.unlink()
    db = sqlite3.connect(out_path)
    db.executescript('''
        create table meta(key text primary key, value text);
        create table functions(addr integer primary key, prologue text, callers integer);
        create table calls(site integer, target integer, kind text, func integer);
        create table literals(site integer, lit_addr integer, value integer, func integer);
        create table adr(site integer, value integer, func integer);
        create table imm(site integer, kind text, value integer, func integer);
        create table strings(addr integer primary key, text text);''')
    db.executemany('insert into functions values(?,?,?)', funcs)
    own = lambda rows, col=0: owner(np.array([r[col] for r in rows], dtype=np.int64)) if rows else []
    calls = [(int(s), int(t), str(k)) for s, t, k in zip(bl_sites, bl_targets, bl_kind)] + [(s, t, 'b.w') for s, t in bw]
    for name, rows in (('calls', calls), ('literals', lit), ('adr', adr), ('imm', imm)):
        o = own(rows)
        db.executemany(f'insert into {name} values({",".join("?"*(len(rows[0])+1))})',
                       [tuple(r) + (int(f),) for r, f in zip(rows, o)] if rows else [])
    db.executemany('insert into strings values(?,?)', strings)
    for idx in ('calls(target)', 'calls(func)', 'literals(value)', 'literals(func)', 'literals(lit_addr)',
                'imm(value)', 'imm(func)', 'adr(value)', 'adr(func)'):
        db.execute(f'create index i_{idx.replace("(", "_").replace(")", "")} on {idx}')
    sha = hashlib.sha256(image).hexdigest()
    meta = dict(sha256=sha, size=size, base=hex(BASE), code_regions=regions, functions=len(funcs),
                calls=len(calls), literals=len(lit), adr=len(adr), imm=len(imm), strings=len(strings),
                seconds=round(time.time() - t0, 1),
                scope='static linear-sweep Thumb-2 index; candidates, not proofs; indirect calls not resolved')
    db.executemany('insert into meta values(?,?)', [(k, str(v)) for k, v in meta.items()])
    db.executescript('create table reg_writers(peripheral text, kind text, func integer);'
                     'create table diag_ranges(lo integer, hi integer, source text);')
    register_source = ROOT/'reports/z50-reg-writers.json'
    if register_source.exists():
        document = json.loads(register_source.read_text(encoding='utf-8'))
        for peripheral, record in document.get('peripherals', {}).items():
            for kind in ('writers', 'candidates'):
                db.executemany('insert into reg_writers values(?,?,?)',
                               [(peripheral, kind, int(value)) for value in record.get(kind, [])])
        db.executemany('insert into diag_ranges values(?,?,?)',
                       [(int(lo,0),int(hi,0),source) for lo,hi,source in document.get('diag_ranges',[])])
    db.commit(); db.close()
    return meta


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--firmware', type=Path, default=ROOT/'firmware/extracted/z50-eg-stock.bin')
    p.add_argument('--output', type=Path)
    p.add_argument('--code-end', type=lambda s: int(s, 0))
    a = p.parse_args()
    image = a.firmware.read_bytes()
    out = a.output or ROOT/'reports/eg-atlas'/(hashlib.sha256(image).hexdigest()[:12]+'.sqlite')
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = build(image, out, a.code_end)
    meta['firmware'] = str(a.firmware); meta['database'] = str(out)
    out.with_suffix('.json').write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(meta))


if __name__ == '__main__':
    main()
