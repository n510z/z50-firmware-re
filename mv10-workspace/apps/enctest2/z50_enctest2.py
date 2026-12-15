# SPDX-License-Identifier: GPL-3.0-or-later
"""ENCTEST 2 phase A over USB (S148 FEE3/FEE4): per-frame H.264 encode time of a real recording.

  python -B z50_enctest2.py setup            # heap block via VDLAB mailbox wrapper, upload probe, ping
  python -B z50_enctest2.py run --seconds 3  # USB record, hooks in, hooks out, stop, read logs, report
  python -B z50_enctest2.py analyze REPORT.json

setup needs the VDLAB 2 app on its USB screen (its mailbox data area hosts a 12-byte malloc(size, 0)
wrapper, FEE4 passes only r0). The probe block is never freed; its address is kept in the state file.
Nothing in flash changes; hooks are two RAM pointer words, restored by `run` (and gone at power-off).
"""
import argparse
import json
import statistics
import struct
import sys
import time
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, 'Z:/proshivka/emulator/tools/z50_usb')
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
from z50_ptp import WpdCamera
from video_profiles_lab import assemble, constant
import encprobe as ep

FEE2, FEE3, FEE4, FEE7 = 0xFEE2, 0xFEE3, 0xFEE4, 0xFEE7
USBW_MAGIC, BR_CELL, BR_MAGIC = 0x32535755, 0xD0395EEC, 0x314C4456
MALLOC = 0x10172348
WRAP_OFF = 0x540                                    # inside the mailbox data area (+0x38 .. +0x638)
ENC_PARAMS_PTR, ENC_CTX_PTR = 0xC180A7E8, 0xC180A7F0
MOVIE_CFG = 0xC1D7722C                              # 0x102935DC: sb; [sb+0x10] ref base, [sb+0x18] work base
STATE = HERE / 'enctest2-state.json'
REPORTS = HERE / 'reports'


class Fail(RuntimeError):
    pass


def ok(resp, what):
    code, p = resp
    if code != 0x2001 or not p or p[0] != 0x2001:
        raise Fail(f'{what}: response {code:#x} params {[hex(x) for x in p] if p else p}')
    return p


def words(cam, addr, count):
    out = []
    for i in range(0, count, 4):
        p = ok(cam.send(0x94FD, (FEE2, addr + 4 * i, 0, 0, 0)), f'FEE2 {addr + 4 * i:#x}')
        out += list(p[1:1 + min(4, count - i)])
    return out


def write(cam, addr, data):
    for off in range(0, len(data), 0x8000):
        part = data[off:off + 0x8000]
        ok(cam.write(0x94FE, (FEE3, addr + off, len(part), 0, 0), part), f'FEE3 {addr + off:#x}')


def call(cam, func, arg=0):
    return ok(cam.send(0x94FD, (FEE4, func | 1, arg, 0, 0)), f'FEE4 {func:#x}')[2]


def identity(cam):
    p = ok(cam.send(0x94FD, (FEE7, 0, 0, 0, 0)), 'FEE7')
    if p[1] != USBW_MAGIC or p[3] < 148:
        raise Fail(f'needs S148-USBW (FEE7 magic {p[1]:#x} version {p[3]})')
    if p[2] != 1:
        raise Fail('movie gate is 0: switch the camera to movie mode')


def prop(cam, code, size):
    data, resp = cam.read(0x1015, (code,))
    return int.from_bytes(data[:size], 'little') if resp[0] == 0x2001 and data else None


def cmd_setup(cam, a):
    identity(cam)
    cell = words(cam, BR_CELL, 1)[0]
    if not 0x80000000 <= cell < 0xD1000000 or words(cam, cell, 1)[0] != BR_MAGIC:
        raise Fail('VDLAB 2 bridge not armed: open its USB screen on the camera')
    wrap = cell + WRAP_OFF
    write(cam, wrap, assemble(f"movs r1,#0;{constant('r12', MALLOC | 1)}bx r12", wrap))
    base = call(cam, wrap, ep.SIZE + 0x10)
    if not 0x80000000 <= base < 0xD1000000:
        raise Fail(f'malloc({ep.SIZE:#x}) returned {base:#x}')
    base = (base + 0xF) & ~0xF
    img, ent = ep.build(base)
    write(cam, base, img)
    back = b''.join(struct.pack('<I', w) for w in words(cam, base, len(img) // 4))
    if back != img:
        raise Fail('probe readback differs')
    magic = call(cam, ent['ping'])
    frq = words(cam, base + ep.H_FRQ, 1)[0]
    if magic != ep.MAGIC:
        raise Fail(f'ping returned {magic:#x}')
    STATE.write_text(json.dumps(dict(base=hex(base), entries={k: hex(v) for k, v in ent.items()}, frq=frq,
                                     time=datetime.now().isoformat(timespec='seconds')), indent=2))
    print(f'probe at {base:#x} ({ep.SIZE} B), ping OK, CNTFRQ {frq} Hz; state {STATE}')


def load_state():
    if not STATE.exists():
        raise Fail('run setup first')
    s = json.loads(STATE.read_text())
    return int(s['base'], 16), {k: int(v, 16) for k, v in s['entries'].items()}


def state_update(**kw):
    s = json.loads(STATE.read_text())
    s.update(kw)
    STATE.write_text(json.dumps(s, indent=2))
    return s


def cmd_reload(cam, a):
    """Rewrite the probe at its base (old routines byte-identical, new wrappers at never-executed addresses)."""
    base, _ = load_state()
    identity(cam)
    if words(cam, base, 1)[0] != ep.MAGIC:
        raise Fail('no probe header at the saved base (power cycled?): run setup')
    img, ent = ep.build(base)
    write(cam, base, img)
    back = b''.join(struct.pack('<I', w) for w in words(cam, base, len(img) // 4))
    if back != img or call(cam, ent['ping']) != ep.MAGIC:
        raise Fail('reload: readback/ping failed')
    state_update(entries={k: hex(v) for k, v in ent.items()})
    print('probe reloaded at', hex(base), {k: hex(v) for k, v in ent.items()})


def cmd_alloc(cam, a):
    """Largest block of heap pool a.pool (1 MiB .. 21 MiB, 256 KiB steps) for reference frame 1."""
    base, ent = load_state()
    s = json.loads(STATE.read_text())
    if s.get('ref_block'):
        raise Fail(f"a block is already held: {s['ref_block']} (free it first)")
    identity(cam)
    fn = ent[f'malloc{a.pool}']
    for size in range(21 << 20, 1 << 20, -(256 << 10)):
        ptr = call(cam, fn, size)
        if ptr:
            state_update(ref_block=dict(ptr=hex(ptr), size=hex(size), pool=a.pool))
            print(f'pool {a.pool}: {size / 1048576:.2f} MiB at {ptr:#x}; max height '
                  f'{max(h for h in range(2160, 4097, 16) if _fits(h, ptr, size))}')
            return
    raise Fail('no block >= 1 MiB')


def _fits(h, ptr, size):
    try:
        ep.plan_refs(h, ptr, size)
        return True
    except ValueError:
        return False


def cmd_free(cam, a):
    s = json.loads(STATE.read_text())
    blk = s.get('ref_block')
    if not blk:
        raise Fail('no block held')
    restore_refs(cam)
    call(cam, ep.FREE, int(blk['ptr'], 16))
    state_update(ref_block=None)
    print('freed', blk)


def apply_refs(cam, height):
    s = json.loads(STATE.read_text())
    blk = s.get('ref_block')
    if not blk:
        raise Fail('run alloc first')
    step, ref1, ref = ep.plan_refs(height, int(blk['ptr'], 16), int(blk['size'], 16))
    write(cam, ep.PRM_BASE, bytes(4))                                     # disarm first
    write(cam, ep.PRM_BASE + 4, ep.prm_block(ep.WIDTH, height)[4:])
    write(cam, ep.PRM_BASE, struct.pack('<I', ep.PRM_MAGIC))              # magic last
    write(cam, ep.STEP_ALIAS, struct.pack('<I', step))
    got = words(cam, ep.STEP_LIT, 1)[0]
    if got != step:
        restore_refs(cam)
        raise Fail(f'step literal reads {got:#x} after write {step:#x}')
    return dict(height=height, step=hex(step), ref1=hex(ref1), ref_bytes=hex(ref))


def restore_refs(cam):
    write(cam, ep.STEP_ALIAS, struct.pack('<I', ep.STEP_STOCK))
    write(cam, ep.PRM_BASE, bytes(4))
    ok_step = words(cam, ep.STEP_LIT, 1)[0] == ep.STEP_STOCK
    ok_prm = words(cam, ep.PRM_BASE, 1)[0] == 0
    if not (ok_step and ok_prm):
        raise Fail(f'RESTORE FAILED step {ok_step} prm {ok_prm}: power-cycle the camera')
    return True


def cmd_restore(cam, a):
    restore_refs(cam)
    print('step literal 0xBDD800, PRM1 disarmed')


def find_size(param_words):
    """W x H halfword pair in the AVC parameter object (live 4K: W 0x0F00, H 0x0870 adjacent)."""
    hw = []
    for w in param_words:
        hw += [w & 0xFFFF, w >> 16]
    for i in range(len(hw) - 1):
        wd, ht = hw[i], hw[i + 1]
        if 640 <= wd <= 8192 and 360 <= ht <= 8192 and wd % 16 == 0 and wd > ht and ht % 8 == 0:
            return wd, ht, i * 2
    return None


def cmd_run(cam, a):
    base, ent = load_state()
    identity(cam)
    if not ep.resident(lambda a, n: words(cam, a, n), base) or call(cam, ent['ping']) != ep.MAGIC:
        raise Fail('probe not in camera memory (power cycled? run setup again)')
    write(cam, base + ep.H_NA, bytes(8))                       # clear counters
    write(cam, base + ep.H_CELL_A, struct.pack('<3I', ep.CELL_A, ep.CELL_B, ep.RING_IDX))
    report = dict(kind='enctest2_phase_a', base=hex(base), label=a.label, steps={})
    report['steps']['d0a0_before'] = prop(cam, 0xD0A0, 1)
    if a.d0a0 is not None:
        ok((cam.write(0x1016, (0xD0A0,), bytes([a.d0a0]))[0], (0x2001,)), f'D0A0={a.d0a0}')
        time.sleep(2.0)                                         # mode switch re-inits the pipeline
    report['steps']['d0a0'] = prop(cam, 0xD0A0, 1)
    report['steps']['d1a6'] = prop(cam, 0xD1A6, 1)
    ok((cam.write(0x1016, (0xD1F0,), b'\x01')[0], (0x2001,)), 'D1F0=1')
    if a.height:
        if report['steps']['d0a0'] not in (0, 1, 2):
            raise Fail('--height needs a plain 4K size (D0A0 0/1/2)')
        report['refs'] = apply_refs(cam, a.height)
        print('applied', report['refs'])
    time.sleep(0.5)
    code = cam.send(0x920A)[0]
    report['steps']['start'] = hex(code)
    if code != 0x2001:
        if a.height:
            restore_refs(cam)
        raise Fail(f'StartMovieRecord {code:#x} (exit the app to the normal screen and retry)')
    try:
        time.sleep(1.0)
        report['steps']['install_mask'] = call(cam, ent['install'])
        report['movie_cfg'] = [hex(w) for w in words(cam, MOVIE_CFG, 12)]   # +0x10 ref base, +0x18 work base
        ctx = words(cam, ENC_CTX_PTR, 1)[0]
        report['ctx_ptr'] = hex(ctx)
        if 0x80000000 <= ctx < 0xD1000000:
            cw = words(cam, ctx, 20)
            report['ctx_words'] = [hex(w) for w in cw]
            if 0x80000000 <= cw[2] < 0xD1000000:
                report['ctx2_target'] = [hex(w) for w in words(cam, cw[2], 8)]          # ref frame pair
                if a.height:
                    want = [hex(ep.REF_BASE), report['refs']['ref1']]
                    report['refs']['live_ok'] = report['ctx2_target'][:2] == want
                    print('refs live', report['ctx2_target'][:2], 'expected', want)
        ptr = words(cam, ENC_PARAMS_PTR, 1)[0]
        report['params_ptr'] = hex(ptr)
        if 0x80000000 <= ptr < 0xD1000000:
            pw = words(cam, ptr, 0x68)
            report['params_words'] = [hex(w) for w in pw]
            size = find_size(pw)
            report['size'] = size and dict(w=size[0], h=size[1], offset=hex(size[2]))
        time.sleep(a.seconds)
        report['steps']['uninstall_mask'] = call(cam, ent['uninstall'])
        if a.height:
            # the step literal and PRM1 sizes are read only when the session is built at the start; restoring them
            # BEFORE the stop keeps the preview restart on stock values (camera 2026-11-15, LIVE c0 lesson)
            report['steps']['restored'] = restore_refs(cam)
    finally:
        report['steps']['stop'] = hex(cam.send(0x920B)[0])
        if a.height and not report['steps'].get('restored'):
            time.sleep(1.0)
            report['steps']['restored'] = restore_refs(cam)
        if a.d0a0 is not None and a.restore:
            time.sleep(1.5)
            report['steps']['d0a0_restore'] = hex(cam.write(0x1016, (0xD0A0,), bytes([report['steps']['d0a0_before']]))[0])
    h = words(cam, base, 16)
    na, nb = min(h[4], ep.MAX_A), min(h[5], ep.MAX_B)
    pack = lambda ws: b''.join(struct.pack('<I', w) for w in ws)
    log_a = pack(words(cam, base + ep.LOG_A, na * 4)) if na else b''
    log_b = pack(words(cam, base + ep.LOG_B, nb * 4)) if nb else b''
    d = ep.parse(h, log_a, log_b)
    report.update(header=[hex(w) for w in h], frq=d['frq'], a=[list(r) for r in d['a']], b=[list(r) for r in d['b']])
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f'{datetime.now():%Y%m%d-%H%M%S}-{a.label}.json'
    out.write_text(json.dumps(report, indent=1))
    print('report', out)
    analyze(report)


def analyze(r):
    frq = r['frq'] or 48_000_000
    ms = lambda ticks: ticks * 1000.0 / frq
    a = [tuple(x) for x in r['a']]
    b = [tuple(x) for x in r['b']]
    print(f"steps {r['steps']}  size {r.get('size')}  records A {len(a)} B {len(b)}")
    offs = {}
    for _, off, val in a:
        offs.setdefault(hex(off), set()).add(hex(val))
    print('A writes by offset:', {k: sorted(v)[:6] for k, v in offs.items()})
    stat = {}
    for _, s, _ in b:
        stat[hex(s)] = stat.get(hex(s), 0) + 1
    print('B statuses:', stat)
    dones = [t for t, s, _ in b if s & 0x1000]
    kicks = [(t, val) for t, off, val in a if off == 0xC00]
    enc, gaps = [], []
    starts = [t for t, val in kicks if val == 0x8000]
    for i, t in enumerate(starts):
        nxt = next((d for d in dones if d > t), None)
        if nxt is not None and (i + 1 >= len(starts) or nxt < starts[i + 1]):
            enc.append(ms(nxt - t))
    gaps = [ms(y - x) for x, y in zip(dones, dones[1:])]
    out = dict(frames=len(enc))
    if enc:
        out.update(enc_ms_median=round(statistics.median(enc), 3), enc_ms_p95=round(sorted(enc)[int(len(enc) * 0.95) - 1], 3),
                   enc_ms_max=round(max(enc), 3), enc_ms_min=round(min(enc), 3))
    if gaps:
        out['frame_interval_ms_median'] = round(statistics.median(gaps), 3)
        out['frame_interval_ms_min_max'] = [round(min(gaps), 3), round(max(gaps), 3)]
        med = statistics.median(gaps)
        out['late_frames'] = sum(1 for g in gaps if g > 1.5 * med)
    # 0x10000 / 0x20000 come every 3rd frame (input ring of 3 buffers): time to the next / since the last done
    ev = [t for t, s, _ in b if s & 0x30000]
    to_next = [ms(next(d for d in dones if d > t) - t) for t in ev if any(d > t for d in dones)]
    since = [ms(t - max(d for d in dones if d < t)) for t in ev if any(d < t for d in dones)]
    if to_next:
        out['event_to_next_done_ms'] = [round(min(to_next), 3), round(statistics.median(to_next), 3), round(max(to_next), 3)]
        out['last_done_to_event_ms'] = [round(min(since), 3), round(statistics.median(since), 3), round(max(since), 3)]
    size = r.get('size')
    if enc and size:
        mb = (size['w'] // 16) * ((size['h'] + 15) // 16)
        med = statistics.median(enc) / 1000.0
        worst = max(enc) / 1000.0
        out.update(macroblocks=mb, mb_per_s_median=round(mb / med), mb_per_s_worst=round(mb / worst),
                   fps_ceiling_median=round(1 / med, 1), fps_ceiling_worst=round(1 / worst, 1))
    r['analysis'] = out
    print(json.dumps(out, indent=1))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('setup')
    r = sub.add_parser('run')
    r.add_argument('--seconds', type=float, default=3.0)
    r.add_argument('--label', default='rec')
    r.add_argument('--d0a0', type=int, help='movie size/fps code for this run (0 4K30, 1 4K25, 2 4K24, 7 1080p30)')
    r.add_argument('--no-restore', dest='restore', action='store_false')
    r.add_argument('--height', type=int, help='phase B: encode 3840 x HEIGHT (ref 1 in the alloc block)')
    al = sub.add_parser('alloc')
    al.add_argument('--pool', type=int, choices=(0, 1), default=1)
    for name in ('reload', 'free', 'restore'):
        sub.add_parser(name)
    an = sub.add_parser('analyze')
    an.add_argument('report', type=Path)
    a = p.parse_args()
    if a.cmd == 'analyze':
        analyze(json.loads(a.report.read_text()))
        return
    with WpdCamera() as cam:
        try:
            {'setup': cmd_setup, 'run': cmd_run, 'reload': cmd_reload, 'alloc': cmd_alloc, 'free': cmd_free,
             'restore': cmd_restore}[a.cmd](cam, a)
        except Fail as e:
            raise SystemExit(f'ENCTEST2: {e}')


if __name__ == '__main__':
    main()
