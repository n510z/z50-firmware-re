# SPDX-License-Identifier: GPL-3.0-or-later
"""Z50 LIVE: change the ISP / IMP / encoder chain of a running camera over USB, revert, measure.

Firmware: S148-USBW on the S144 open-gate image (FEE2 read, FEE3 RAM write, FEE4 call, FEE7 identity).
Nothing touches flash; every change lives in RAM and is gone at power-off.

Change kinds (one journal, exact old values kept for revert):
  prm     the S84..S106 live-parameter block P = 0xD038C000 already in S144: T1/T2 type-8 records (P+0x100 /
          P+0x300), 4K size table (P+0x400/0x404), resizer buffer descriptor (P+8/0xa/0xc), IMP tiles (P+0x28),
          unit 0x2020 record (P+0x420), IMP output rect (P+0x34), quarter widths (P+0x3c), encoder W/H (P+0xbe0/4).
          The page is rebuilt whole: magic 0, all fields 0, values, flags, magic last.
  ram     plain RAM words (ISP row table copy 0xC18FA7B0, row 5 at 0xC18FA850)
  lit     a data word inside the RAM copy of the image (literal pool), written through the physical alias
          VA - 0x10000000 + 0xCC400000 (L1 D-cache is PIPT: same line); no instruction changes, no I-cache work
Probe (ENCTEST 2, heap): encoder timing hook, malloc wrappers; lost at power-off, `setup` after each boot.
"""
import json
import struct
import sys
import time
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'enctest2'))
sys.path.insert(0, 'Z:/proshivka/emulator/tools/z50_usb')
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
from z50_ptp import WpdCamera                      # noqa: E402
import encprobe as ep                              # noqa: E402

FEE2, FEE3, FEE4, FEE7 = 0xFEE2, 0xFEE3, 0xFEE4, 0xFEE7
USBW_MAGIC = 0x32535755
P, P_SIZE, P_MAGIC = 0xD038C000, 0x1000, 0x314D5250
CODE_LO, CODE_HI, ALIAS = 0x10000000, 0x10700000, 0xCC400000
WRITE_LO, WRITE_HI = 0x80000000, 0xD1000000
STATE = HERE / 'live-state.json'
REPORTS = HERE / 'reports'

PRM = dict(flags=4, stride=8, width=0xA, height=0xC, hit_t1=0x14, hit_t2=0x18, hit_size=0x1C, hit_buf=0x20,
           tiles=0x28, tile_width=0x2A, hit_tiles=0x2C, hit_unit=0x30, imp_rect=0x34, hit_imp_rect=0x38,
           quarter=0x3C, hit_quarter=0x40, t1=0x100, t2=0x300, size1=0x400, size2=0x404, unit=0x420,
           enc_w=0xBE0, enc_h=0xBE4)
FLAG = dict(t1=1, t2=2, size=4, buffer=8, tiles=16, unit=32, imp_rect=64, quarter=128)
HITS = dict(t1=0x14, t2=0x18, size=0x1C, buffer=0x20, tiles=0x2C, unit=0x30, imp_rect=0x38, quarter=0x40)

# register groups read during a take (FEE2 windows of S70R/S86: 0x2006xxxx, 0x2038/0x203c, RAM)
GROUPS = {
    'resizer': [('line_count', 0x20069540, 0x10), ('out_cfg', 0x20069200, 0x20), ('frame', 0x20069510, 0x30),
                ('horizontal', 0x20069e70, 0x10), ('vertical', 0x20069ed0, 0x20), ('out_channel', 0x20069a00, 0x80),
                ('isp_status', 0x20068210, 0x10)],
    'imp': [('imp0_size', 0x20380040, 0x10), ('imp0_tiles', 0x203800b0, 0x20), ('imp0_lines', 0x20380360, 4),
            ('imp0_rect', 0x20380400, 0x10), ('imp1_size', 0x203c0040, 0x10), ('imp1_tiles', 0x203c00b0, 0x20),
            ('imp1_lines', 0x203c0360, 4), ('imp1_rect', 0x203c0400, 0x10),
            ('imp_service', 0xc180afc0, 0x60), ('imp_state', 0xc1801ce0, 0x10)],
    'sensor': [('tg', 0x20061230, 0x60), ('raw', 0x20068500, 0x20)],
    'prm': [('prm_head', P, 0x44)],
    'rows': [('isp_row5', 0xC18FA850, 0x20)],
    'encoder': [('movie_cfg', 0xC1D7722C, 0x30), ('enc_ptrs', 0xC180A7E0, 0x20)],
}


class Fail(RuntimeError):
    pass


def alias(addr):
    return addr - CODE_LO + ALIAS if CODE_LO <= addr < CODE_HI else addr


class Cam:
    def __init__(self, cam):
        self.cam = cam

    def _ok(self, resp, what):
        code, p = resp
        if code != 0x2001 or not p or p[0] != 0x2001:
            raise Fail(f'{what}: response {code:#x} {[hex(x) for x in p] if p else p}')
        return p

    def words(self, addr, count):
        out = []
        for i in range(0, count, 4):
            p = self._ok(self.cam.send(0x94FD, (FEE2, addr + 4 * i, 0, 0, 0)), f'FEE2 {addr + 4 * i:#x}')
            out += list(p[1:1 + min(4, count - i)])
        return out

    def word(self, addr):
        return self.words(addr, 1)[0]

    def read(self, addr, length):
        a0 = addr & ~3
        n = (addr + length - a0 + 3) // 4
        raw = b''.join(struct.pack('<I', w) for w in self.words(a0, n))
        return raw[addr - a0:addr - a0 + length]

    def write(self, addr, data):
        if not (WRITE_LO <= addr and addr + len(data) <= WRITE_HI):
            raise Fail(f'write {addr:#x}+{len(data):#x} outside the FEE3 window')
        for off in range(0, len(data), 0x8000):
            part = data[off:off + 0x8000]
            self._ok(self.cam.write(0x94FE, (FEE3, addr + off, len(part), 0, 0), part), f'FEE3 {addr + off:#x}')

    def call(self, func, arg=0):
        return self._ok(self.cam.send(0x94FD, (FEE4, func | 1, arg, 0, 0)), f'FEE4 {func:#x}')[2]

    def identity(self):
        p = self._ok(self.cam.send(0x94FD, (FEE7, 0, 0, 0, 0)), 'FEE7')
        if p[1] != USBW_MAGIC or p[3] < 148:
            raise Fail(f'needs S148-USBW (FEE7 {p[1]:#x} v{p[3]})')
        return dict(version=p[3], movie_gate=p[2])

    def prop(self, code, size=1):
        data, resp = self.cam.read(0x1015, (code,))
        return int.from_bytes(data[:size], 'little') if resp[0] == 0x2001 and data else None

    def set_prop(self, code, value, size=1):
        code_ = self.cam.write(0x1016, (code,), value.to_bytes(size, 'little'))[0]
        if code_ != 0x2001:
            raise Fail(f'SetDevicePropValue {code:#x}={value}: {code_:#x}')

    def snap(self, names):
        out = {}
        for g in names:
            for name, addr, length in GROUPS[g]:
                try:
                    out[name] = [hex(w) for w in self.words(addr, length // 4)]
                except Fail as e:
                    out[name] = str(e)
        return out


# ---------------------------------------------------------------- journal
def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else dict(applied=None)


def save_state(s):
    STATE.write_text(json.dumps(s, indent=1))


def prm_page(profile):
    """Whole PRM1 page for a profile (magic NOT included: written last)."""
    page = bytearray(P_SIZE)
    flags = 0
    for op in profile['ops']:
        if op[0] != 'prm':
            continue
        _, off, data, flag = op
        page[off:off + len(data)] = data
        flags |= FLAG.get(flag, 0) if flag else 0
    struct.pack_into('<I', page, PRM['flags'], flags)
    return bytes(page), flags


def apply(c, profile, *, split_stop=False):
    """Disarm, rebuild P, poke ram/lit words (old values journaled), arm. Raises before arming on any mismatch."""
    if profile.get('name') == 'c2b-s214-4176x2784-25':
        raise Fail('S214 REC disabled after stalled STOP and USB disconnect on Z50')
    s = load_state()
    if s.get('applied'):
        raise Fail(f"profile {s['applied']['name']} is applied: revert first")
    journal = []
    c.write(P, bytes(4))                                   # magic 0: every hook falls back to stock
    page, flags = prm_page(profile)
    for op in profile['ops']:
        kind = op[0]
        if kind == 'prm':
            continue
        _, addr, new, expect, note = op
        old = c.word(addr)
        if expect is not None and old != expect:
            for j in reversed(journal):
                c.write(alias(j['addr']), struct.pack('<I', j['old']))
            raise Fail(f'{note}: {addr:#x} reads {old:#x}, expected {expect:#x}; nothing armed')
        journal.append(dict(kind=kind, addr=addr, old=old, new=new, note=note))
        c.write(alias(addr), struct.pack('<I', new))
        if c.word(addr) != new:
            raise Fail(f'{note}: write to {addr:#x} did not stick')
    armed = any(op[0] == 'prm' for op in profile['ops'])
    if armed:
        c.write(P + 4, page[4:])
        c.write(P, struct.pack('<I', P_MAGIC))
        if c.word(P) != P_MAGIC or c.word(P + 4) != flags:
            raise Fail('PRM1 page did not stick')
    s['applied'] = dict(name=profile['name'], flags=flags, armed=armed, journal=journal,
                        time=datetime.now().isoformat(timespec='seconds'))
    if split_stop:
        s['applied']['split_stop'] = True
    save_state(s)
    return s['applied']


def _restore_words(c, a, force=False, *, resume=False):
    for j in reversed(a['journal']):
        cur = c.word(j['addr'])
        if resume and cur == j['old']:                     # partial revert, including lost USB ACK
            continue
        if cur != j['new'] and not force:
            raise Fail(f"{j['note']}: {j['addr']:#x} = {cur:#x}, neither our {j['new']:#x} (camera rebooted?) "
                       f"- use --force to just forget the journal")
        if cur == j['new']:
            c.write(alias(j['addr']), struct.pack('<I', j['old']))


def revert(c, force=False):
    s = load_state()
    a = s.get('applied')
    c.write(P, bytes(4))
    if not a:
        return 'nothing applied (PRM1 disarmed anyway)'
    if a.get('split_stop'):
        wait_preview(c)
    _restore_words(c, a, force, resume=bool(a.get('split_stop')))
    s['applied'] = None
    save_state(s)
    return f"reverted {a['name']} ({len(a['journal'])} words), PRM1 disarmed"


def _close_take_journal(applied):
    # Only erase our own journal, after STOP has already been dispatched.
    state = load_state()
    if state.get('applied') != applied:
        raise Fail('Take journal changed during recording, refusing to clear it')
    state['applied'] = None
    save_state(state)


def hits(c):
    raw = c.read(P, 0x44)
    word = lambda off: struct.unpack_from('<I', raw, off)[0]
    return dict(magic=hex(word(0)), flags=hex(word(4)), **{k: word(off) for k, off in HITS.items()})


# S196, USBW 148 only. The ISP row and resizer return to preview before STOP.
# The downstream readers can still construct frames while the MOV drains.
PREVIEW_WORDS = (0x101247AC, 0xC18FA854, 0xC18FA864, 0xC18FA86C)
MOVIE_WORDS = (0x10123098, 0x10125408, 0x101264E4, 0x10293954, 0x10125C4C, 0x10126068)
WIDE_WORDS = PREVIEW_WORDS + (0xC18FA858, 0xC18FA860, 0xC18FA868)
FULL_WORDS = WIDE_WORDS + (0xC18FA850,)
PREVIEW_BY_PROFILE = {
    'c2b-2688-2652-3840x2560-s26-i4-p666': PREVIEW_WORDS,
    'c2b-2688-2652-3840x2560-s26-i4-p666-x5': WIDE_WORDS,
    'c2b-2688-2656-3840x2560-s26-i2-p668-x5': WIDE_WORDS,
    'c2b-2688-2660-3840x2560-s26-i2-p670-x3': WIDE_WORDS,
    'c2b-2688-2656-3840x2560-s26-i2-p670-x3': WIDE_WORDS,
}


def _preview_restore(c, before_stop):
    entries = before_stop['journal']
    order = tuple(j['addr'] for j in entries)
    if order not in (WIDE_WORDS, FULL_WORDS):
        return _restore_words(c, before_stop)
    # S197 changes six row fields. Send them in one USB transfer so that
    # restoring a wider input doesn't extend the mixed-geometry interval.
    addr = 0xC18FA850
    expected = [4000,2268,6,8,3976,2236,3976,2236]
    live = expected.copy()
    for j in entries[1:]:
        i = (j['addr'] - addr)//4
        if j['old'] != expected[i]:
            raise Fail('Unexpected saved ISP row')
        live[i] = j['new']
    if c.read(addr,32) != struct.pack('<8I', *live):
        raise Fail('Unexpected active ISP row')
    if order == FULL_WORDS:
        if live != [4200,2816,3,8,4188,2792,4188,2792]:
            raise Fail('Unexpected S214 full input')
        c.write(addr, struct.pack('<8I', *expected))
    else:
        c.write(addr+4, struct.pack('<7I', *expected[1:]))
    _restore_words(c, dict(journal=entries[:1]))


def preview_state(c):
    svc = c.word(0xC18C05F8)
    return dict(mode=svc >> 24, service=(svc >> 8) & 255, prep=(c.word(0xC18C0608) >> 8) & 255,
                ready=c.word(0xC18C0658), rec=c.word(0xC1816A40), lock=c.word(0xC182C8DC),
                error=c.word(0xC24DFB0C), sequence=c.word(0xC1890980))


def wait_preview(c, timeout=6):
    # ready=3 is also seen in prep=6, while recorder workers are closing.
    start = time.monotonic()
    previous = None
    samples = []
    while True:
        state = preview_state(c)
        samples.append(dict(state, ms=round(1000*(time.monotonic()-start))))
        if (state['mode'] == 25 and state['service'] == 9 and state['ready'] == 3
                and not any(state[k] for k in ('prep', 'rec', 'lock', 'error'))):
            seq = state['sequence']
            if previous is not None and 0 < (seq - previous) % (1 << 32) < 0x80000000:
                return samples
            previous = seq
        else:
            previous = None
        if time.monotonic() - start >= timeout:
            raise Fail(f'No confirmed UHD preview after STOP, retaining journal: {state}')
        time.sleep(0.08)


# ---------------------------------------------------------------- take
def record(c, profile, seconds=3.0, at=(0.5, 1.5), groups=('resizer', 'imp', 'prm'), d0a0=None, keep=False,
           probe_state=None, label=None, during=None, *, adjacent_stop=False, split_stop=False,
           resolve_start=None):
    if resolve_start and (not split_stop or at or seconds or probe_state or not during):
        raise ValueError('start reconciliation requires a monitored split STOP')
    if split_stop:
        preview = PREVIEW_BY_PROFILE.get(profile['name']) if profile else None
        if (not adjacent_stop or not preview or d0a0 != 1
                or tuple(op[1] for op in profile['ops'] if op[0] != 'prm') != preview + MOVIE_WORDS):
            raise ValueError('split_stop requires a verified 25p C2b profile')
    if adjacent_stop and (keep or not profile or not profile['name'].startswith('c2b-') or
                          not any(op[0] == 'prm' for op in profile['ops'])):
        raise ValueError('adjacent_stop requires a temporary C2b profile')
    rep = dict(kind='z50_live_take', profile=profile['name'] if profile else None, label=label,
               time=datetime.now().isoformat(timespec='seconds'), steps={}, snaps={})
    rep['identity'] = c.identity()
    if split_stop:
        if rep['identity'] != dict(version=148, movie_gate=1) or c.prop(0xD0A0) != 1:
            raise Fail('S196 requires USBW 148 in UHD25')
        rep['steps']['before_split'] = wait_preview(c)
    rep['steps']['d0a0_before'] = c.prop(0xD0A0)
    if d0a0 is not None:
        c.set_prop(0xD0A0, d0a0)
        time.sleep(2.0)
    rep['steps']['d0a0'] = c.prop(0xD0A0)
    c.set_prop(0xD1F0, 1)
    rep['snaps']['preview'] = c.snap(groups)
    if profile:
        rep['applied'] = apply(c, profile, split_stop=True) if split_stop else apply(c, profile)
        before_stop = rep['applied']
        if split_stop:
            before_stop = dict(before_stop, journal=before_stop['journal'][:len(preview)])
    reverted = False
    revert_start = None
    disarmed_at = None
    send_stop = True
    try:
        timing = probe_state and enc_timing_ready(c, probe_state)
        time.sleep(0.5)
        code = c.cam.send(0x920A)[0]
        rep['steps']['start'] = hex(code)
        if code == 0xA004 and resolve_start:
            # On WT the recorder may already be preparing the first frame.
            # Preserve the actual PTP error. Never retry the REC command.
            resolution = resolve_start(c)
            if resolution not in ('active', 'idle', 'closing'):
                raise Fail('Unknown REC state')
            rep['steps']['start_observed'] = resolution
            send_stop = resolution == 'active'
        elif code != 0x2001:
            raise Fail(f'StartMovieRecord {code:#x} (app open? exit to the normal screen)')
        t0 = time.monotonic()
        if timing:
            time.sleep(0.3)
            rep['steps']['timing_hook'] = c.call(probe_state['install'])
        for t in at:
            time.sleep(max(0.0, t - (time.monotonic() - t0)))
            rep['snaps'][f'rec_{t:g}s'] = c.snap(groups + ('encoder',))
        if during and send_stop:
            rep['during'] = during(c)                      # extra reads of the running take (caller's own)
        time.sleep(max(0.0, seconds - (time.monotonic() - t0)))
        if timing:
            rep['steps']['timing_unhook'] = c.call(probe_state['uninstall'])
        if profile and not keep:
            # Camera 2026-11-15 (c0): T1 is looked up twice per frame for the whole take AND after the stop; with
            # PRM1 still armed at the stop, the preview restart got the 4K T1 record and the resizer hung (block
            # reads one value, line counter 0, A004 afterwards). A long interval from disarm to STOP
            # can also leave a tall take with stock T1 in the final frames (S191 hypothesis).
            rep['hits_before_stop'] = hits(c)
            revert_start = time.monotonic()
            if adjacent_stop:
                # Experimental C2b: restore the same journal in the same reverse order,
                # but keep T1 through the word transfers. No USB or disk I/O between
                # the acknowledged PRM1 clear and the existing EndMovieRec command.
                _preview_restore(c, before_stop)
                c.write(P, bytes(4))
                disarmed_at = time.monotonic()
            else:
                rep['steps']['revert'] = revert(c)
            reverted = True
    finally:
        # An exception while reading the running take used to reach StopMovieRecord
        # with PRM1 still armed. The sensor-table hook then corrupted preview restart.
        # Disarm/revert BEFORE stop on the exceptional path as on the normal path.
        if profile and not keep and not reverted:
            try:
                if revert_start is None:
                    revert_start = time.monotonic()
                if adjacent_stop:
                    # Exceptional path always disarms FIRST. Resume the same
                    # take even if only some of its writes were acknowledged.
                    c.write(P, bytes(4))
                    disarmed_at = time.monotonic()
                    _restore_words(c, before_stop, resume=True)
                    reverted = True
                else:
                    rep['steps']['revert_before_stop'] = revert(c)
            except Exception as e:
                rep['steps']['revert_before_stop_error'] = repr(e)
                # Revert disarms first, but retry the disarm if the transport failed.
                c.write(P, bytes(4))
        try:
            stop_start = time.monotonic()
            rep['steps']['stop'] = hex(c.cam.send(0x920B)[0]) if send_stop else 'not sent'
        except Exception as e:                            # noqa: BLE001
            rep['steps']['stop'] = f'error {e}'
        if revert_start is not None:
            rep['steps']['revert_to_stop_ms'] = round(1000*(stop_start-revert_start), 3)
        if adjacent_stop:
            rep['steps']['adjacent_stop'] = True
            if disarmed_at is not None:
                rep['steps']['disarm_ack_to_stop_ms'] = round(1000*(stop_start-disarmed_at), 3)
        if split_stop:
            rep['steps']['split_stop'] = True
            rep['steps']['preview_return'] = wait_preview(c)
        else:
            time.sleep(1.0)
        try:
            rep['hits'] = hits(c)
            rep['snaps']['after'] = c.snap(groups)
        except Exception as e:
            rep['steps']['after_error'] = repr(e)
        try:
            if adjacent_stop:
                if split_stop:
                    if load_state().get('applied') != rep['applied'] or c.word(P) != 0:
                        raise Fail('Split STOP journal or PRM changed')
                    _restore_words(c, rep['applied'], resume=True)
                    if any(c.word(j['addr']) != j['old'] for j in rep['applied']['journal']):
                        raise Fail('Split STOP readback failed')
                elif not reverted:
                    _restore_words(c, rep['applied'], resume=True)
                _close_take_journal(rep['applied'])
                rep['steps']['revert'] = ('words restored, PRM1 disarmed, journal closed after STOP'
                                          if send_stop else 'restored after rejected start, idle verified')
            elif profile and not keep and load_state().get('applied'):
                rep['steps']['revert_after'] = revert(c)          # take aborted before the planned revert
        except Exception as e:
            rep['steps']['revert_after_error'] = repr(e)
            if adjacent_stop:
                raise
        try:
            if d0a0 is not None:
                c.set_prop(0xD0A0, rep['steps']['d0a0_before'])
        except Exception as e:                            # noqa: BLE001
            rep['steps']['prop_restore_error'] = repr(e)
    if timing:
        rep['timing'] = enc_timing_read(c, probe_state)
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"{datetime.now():%Y%m%d-%H%M%S}-{label or (profile['name'] if profile else 'plain')}.json"
    out.write_text(json.dumps(rep, indent=1))
    rep['file'] = str(out)
    return rep


# ---------------------------------------------------------------- far reads through the probe copy routine
def far_words(c, ps, addr, count):
    """Words from any address (outside the FEE2 window) via the probe's copy routine; ps must hold base + copy."""
    if not ps.get('checked'):
        if not ep.resident(c.words, ps['base']):
            raise Fail('probe not resident: run setup (VDLAB USB screen) first')
        ps['checked'] = True
    dst = ps['base'] + ep.LOG_A
    out = []
    for off in range(0, count, ep.MAX_A * 4):
        n = min(ep.MAX_A * 4, count - off)
        c.write(ps['base'] + ep.COPY_DESC, struct.pack('<3I', addr + 4 * off, dst, n))
        if c.call(ps['copy']) != n:
            raise Fail('copy routine returned a short count')
        out += c.words(dst, n)
    return out


# ---------------------------------------------------------------- encoder timing (ENCTEST 2 probe)
def enc_timing_ready(c, ps):
    try:
        if not ep.resident(c.words, ps['base']):           # read-only check BEFORE any call into the heap
            return False
        return c.call(ps['ping']) == ep.MAGIC and not c.write(ps['base'] + ep.H_NA, bytes(8))
    except Fail:
        return False


def enc_timing_read(c, ps):
    base = ps['base']
    h = c.words(base, 16)
    nb = min(h[5], ep.MAX_B)
    raw = c.read(base + ep.LOG_B, nb * 16) if nb else b''
    b = [(lo | hi << 32, s, i) for lo, hi, s, i in struct.iter_unpack('<4I', raw)]
    dones = [t for t, s, _ in b if s & 0x1000]
    ev = [t for t, s, _ in b if s & 0x30000]
    ms = lambda x: x * 1000.0 / 48e6
    enc = sorted(ms(next(d for d in dones if d > t) - t) for t in ev if any(d > t for d in dones))
    gaps = sorted(ms(y - x) for x, y in zip(dones, dones[1:]))
    med = lambda v: v[len(v) // 2] if v else None
    return dict(frames=len(dones), encode_ms_median=med(enc), encode_ms_max=enc[-1] if enc else None,
                frame_ms_median=med(gaps), late=sum(1 for g in gaps if med(gaps) and g > 1.5 * med(gaps)))
