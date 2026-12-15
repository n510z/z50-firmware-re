"""READ-ONLY probe: where does the vertical range of the PDAF-row correction come from (docs/25 par. 3), and which
sensor request runs right after a movie stop (docs/25 par. 2). Written 2026-11-20, NOT yet run on the camera.

Nothing is written to the camera: only FEE2 reads (RAM and 0x2006xxxx registers), PTP GetObjectHandles/Info,
and for --rec a plain take (SetDevicePropValue 0xD1F0 = 1, StartMovieRecord 0x920A, StopMovieRecord 0x920B) exactly
as scout_sro_rec.py does. No live patch: the camera must be plain (no c2/z50_live profile, no c2-hold.json, PRM1 off).

What is read (see docs/25 par. 3.4 for why):
  ram      0xC261EB10 +0x130   AF/PdAf parameter struct: +0x5C.. -> regs 0x2006B348..0x2006B3BC (0x1011643A),
                               +0xAC -> 0x10116406 (0x2006B3A8..), filled by 0x100C7380..0x100C7402
           0xC18FAE0C 4        sensor request type (5 = 4K movie, 6 = 1080p; S128 TG hook and 0x11E16714 use it)
           0xD0395EC0 8        ACT latch pair (0x11E16714 copies +0 -> +4 while request != 5)
           0xD0395E00 0x30     last 4K register-0 sensor frame after the built-in rewrite (0x11E13914)
           0xD0395F00 0x80     last register-0 frame patched by the S96 table (0x11E15778), if it was ever armed
           0xD038C8F0 0x20     S96 table counters: P+0x8FC hits, P+0x900 count, P+0x904.. entries
           0x2006123C, 0x20068508   TG rows, RAW window (already read safely many times)
  sdc      0x20068800 0x20     SDC-like words (0x20068808 = 0x3F0, 0x20068814 = 190 OG / 186 stock)
  pdaf     0x2006B300 0x100    PdAf/AF block (writers 0x10116336..0x101165C6); never read on the Z50 before
  pdafa    0x2006A000 0x240    block referenced by 0x10116194 / 0x1011739C; never read before
  --nvram  0xC1889338 0x690    NVRAM item descriptors (docs/21 par. 7), then 0x200 bytes at each RAM pointer of
                               items 0x0C (PixelMappingServ output), 0x23 (its parameters), 0x32 (its source)
Default groups: ram sdc. The register blocks are opt-in (--groups ram pdaf): unknown blocks hung the camera in
S21/S39; the firmware itself uses these addresses, but read one new block per run.

Usage (camera on, USB, S148-USBW, Open Gate or stock 4K selected in the menu by hand):
  python -B pdaf_range_probe.py snap LABEL [--groups ram sdc pdaf] [--rec] [--seconds 2] [--nvram]
        LABEL e.g. og / stock4k ; --rec = plain take, snapshot 1 s into it, then the sensor request, TG rows and
        resizer line counter sampled 0.1 / 0.3 / 0.6 / 1 / 2 / 3 s after the stop
  python -B pdaf_range_probe.py list [--last 12]        # object handles -> name, size, date (for z50_fetch_object.py)
  python -B pdaf_range_probe.py diff A.json B.json      # offline: words that differ between two reports
Reports: reports/pdaf-range-<label>-<time>.json"""
import argparse
import json
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

GROUPS = {
    'ram': [('pdaf_struct', 0xC261EB10, 0x130), ('sensor_request', 0xC18FAE0C, 4), ('act', 0xD0395EC0, 8),
            ('frame_builtin', 0xD0395E00, 0x30), ('frame_table', 0xD0395F00, 0x80), ('s96_table', 0xD038C8F0, 0x20),
            ('tg_rows', 0x2006123C, 4), ('raw_window', 0x20068508, 8)],
    'sdc': [('sdc', 0x20068800, 0x20)],
    'pdaf': [('pdaf_b300', 0x2006B300, 0x100)],
    'pdafa': [('blk_a000', 0x2006A000, 0x240)],
    'grp': [('group_table', 0xC18E8898, 0x40)],       # RAM copy of PixelMappingServ group rects (docs/29 par. 4.1)
}
NVRAM_DESC, NVRAM_N, NVRAM_SZ = 0xC1889338, 0x3C, 28
NVRAM_ITEMS = (0x0C, 0x23, 0x32)
P_MAGIC_ADDR = 0xD038C000


def snap(c, groups):
    out = {}
    for g in groups:
        for name, addr, length in GROUPS[g]:
            try:
                out[name] = dict(addr=hex(addr), words=[hex(w) for w in c.words(addr, length // 4)])
            except Exception as e:                         # noqa: BLE001 - keep going, report the failure
                out[name] = dict(addr=hex(addr), error=str(e))
    return out


def nvram(c):
    raw = c.read(NVRAM_DESC, NVRAM_N * NVRAM_SZ)
    out = dict(desc=raw.hex())
    for item in NVRAM_ITEMS:
        ent = struct.unpack_from('<7I', raw, item * NVRAM_SZ)
        out[f'item_{item:#x}'] = dict(desc=[hex(x) for x in ent])
        for k, p in enumerate(ent):                        # head of every plausible RAM buffer of the item
            if 0xC1800000 <= p < 0xD0000000 and p % 4 == 0:
                try:
                    out[f'item_{item:#x}'][f'buf{k}_{p:#x}'] = c.read(p, 0x200).hex()
                except Exception as e:                     # noqa: BLE001
                    out[f'item_{item:#x}'][f'buf{k}_{p:#x}'] = f'error {e}'
    return out


def cmd_snap(a):
    import livecore as lc
    if lc.load_state().get('applied') or (HERE / 'c2-hold.json').exists():
        sys.exit('a live patch is applied (live-state.json / c2-hold.json): run c2.py restore first')
    rep = dict(label=a.label, groups=a.groups, time=time.strftime('%Y-%m-%dT%H:%M:%S'))
    with lc.WpdCamera() as cam:
        c = lc.Cam(cam)
        rep['identity'] = c.identity()
        rep['d0a0'] = c.prop(0xD0A0)
        if c.word(P_MAGIC_ADDR) == lc.P_MAGIC:
            sys.exit('PRM1 is armed: this probe must run on a plain camera (power cycle or c2.py restore)')
        rep['preview'] = snap(c, a.groups)
        if a.nvram:
            rep['nvram'] = nvram(c)
        if a.rec:
            c.set_prop(0xD1F0, 1)
            rep['start'] = hex(c.cam.send(0x920A)[0])
            t0 = time.monotonic()
            try:
                if rep['start'] == '0x2001':
                    time.sleep(max(0.0, 1.0 - (time.monotonic() - t0)))
                    rep['rec_1s'] = snap(c, a.groups)
                    time.sleep(max(0.0, a.seconds - (time.monotonic() - t0)))
            finally:
                rep['stop'] = hex(c.cam.send(0x920B)[0])
            t1 = time.monotonic()
            req = []
            for t in (0.1, 0.3, 0.6, 1.0, 2.0, 3.0):
                time.sleep(max(0.0, t - (time.monotonic() - t1)))
                req.append((t, hex(c.word(0xC18FAE0C)), hex(c.word(0x2006123C)), hex(c.word(0x20069548))))
            rep['after_stop_request_tg_lines'] = req
            rep['after'] = snap(c, a.groups)
    out = HERE / 'reports' / f'pdaf-range-{a.label}-{time.strftime("%H%M%S")}.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rep, indent=1), encoding='utf8')
    print(out.name, rep.get('start'), rep.get('stop'), rep.get('after_stop_request_tg_lines'))


def cmd_list(a):
    import livecore as lc
    with lc.WpdCamera() as cam:
        data, resp = cam.read(0x1007, (0xFFFFFFFF, 0, 0))
        if resp[0] != 0x2001:
            sys.exit(f'GetObjectHandles {resp[0]:#x}')
        n = struct.unpack_from('<I', data)[0]
        for h in sorted(struct.unpack_from(f'<{n}I', data, 4))[-a.last:]:
            info, r = cam.read(0x1008, (h,))
            if r[0] != 0x2001:
                print(hex(h), 'GetObjectInfo', hex(r[0]))
                continue
            size = struct.unpack_from('<I', info, 8)[0]
            strings, off = [], 52
            for _ in range(3):                           # filename, capture date, modification date
                k = info[off]
                strings.append(info[off + 1:off + 1 + 2 * k].decode('utf-16-le', 'replace').rstrip('\0'))
                off += 1 + 2 * k
            print(hex(h), strings[0], size, strings[1])


def cmd_diff(a):
    A, B = (json.loads(Path(p).read_text()) for p in (a.a, a.b))
    for state in ('preview', 'rec_1s', 'after'):
        if state not in A or state not in B:
            continue
        for name in sorted(set(A[state]) & set(B[state])):
            x, y = A[state][name], B[state][name]
            if 'words' not in x or 'words' not in y:
                continue
            base = int(x['addr'], 16)
            for i, (u, v) in enumerate(zip(x['words'], y['words'])):
                if u != v:
                    iu, iv = int(u, 16), int(v, 16)
                    print(f'{state:8} {name:14} {base + 4 * i:#010x}  {u:>12} {v:>12}   lo/hi {iu & 0xFFFF}/{iu >> 16}'
                          f' -> {iv & 0xFFFF}/{iv >> 16}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('snap')
    s.add_argument('label')
    s.add_argument('--groups', nargs='+', default=['ram', 'sdc'], choices=list(GROUPS))
    s.add_argument('--rec', action='store_true')
    s.add_argument('--seconds', type=float, default=2.0)
    s.add_argument('--nvram', action='store_true')
    l_ = sub.add_parser('list')
    l_.add_argument('--last', type=int, default=12)
    d = sub.add_parser('diff')
    d.add_argument('a')
    d.add_argument('b')
    a = ap.parse_args()
    dict(snap=cmd_snap, list=cmd_list, diff=cmd_diff)[a.cmd](a)


if __name__ == '__main__':
    main()
