# SPDX-License-Identifier: GPL-3.0-or-later
"""Z50 LIVE: change and measure the ISP / IMP / encoder chain over USB (S148-USBW on S144). No flash writes.

  python -B z50_live.py status                       # firmware, mode, Open Gate?, PRM1, applied profile, probe
  python -B z50_live.py show c1 --h 2688             # what a profile would change
  python -B z50_live.py apply c1 --h 2688            # arm it now (journal kept for revert)
  python -B z50_live.py revert [--force]             # put every word back, disarm PRM1
  python -B z50_live.py hits                         # which live parameters the firmware actually consumed
  python -B z50_live.py snap resizer imp sensor      # read register groups now
  python -B z50_live.py record c1 --h 2688 --seconds 3 [--at 0.5 1.5] [--timing] [--keep] [--d0a0 N]
  python -B z50_live.py record plain --seconds 3     # reference take, nothing changed
  python -B z50_live.py peek ADDR [COUNT]  |  poke ADDR VALUE --yes
  python -B z50_live.py setup                        # ENCTEST 2 probe (encoder timing), VDLAB 2 USB screen open

Cascades and the target are described in profiles.py. Every take writes reports/<time>-<label>.json.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc                               # noqa: E402
import profiles as pf                               # noqa: E402

ACT, OGT1 = 0xD0395EC4, 0x3154474F
ENC2_STATE = HERE.parent / 'enctest2' / 'enctest2-state.json'


def probe_state():
    if not ENC2_STATE.exists():
        return None
    s = json.loads(ENC2_STATE.read_text())
    e = {k: int(v, 16) for k, v in s['entries'].items()}
    return dict(base=int(s['base'], 16), ping=e['ping'], install=e['install'], uninstall=e['uninstall'],
                copy=e.get('copy'), malloc1=e.get('malloc1'))


def build_profile(a):
    if a.profile == 'plain':
        return None
    fn = pf.PROFILES[a.profile]
    return fn(a.h) if a.h and a.profile != 'c0' else fn()


def describe(p):
    if not p:
        return 'plain (no change)'
    page, flags = lc.prm_page(p)
    lines = [f"profile {p['name']}: PRM1 flags {flags:#x}"]
    for op in p['ops']:
        if op[0] == 'prm':
            lines.append(f'  prm  P+{op[1]:#05x} {len(op[2]):4d} B  flag {op[3]}')
        else:
            lines.append(f'  {op[0]:4s} {op[1]:#010x} {op[3]:#x} -> {op[2]:#x}  {op[4]}')
    lines.append(f"  expect {p.get('expect')}")
    return '\n'.join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('status'); sub.add_parser('hits'); sub.add_parser('setup')
    for name in ('show', 'apply', 'record'):
        s = sub.add_parser(name)
        s.add_argument('profile', choices=sorted(pf.PROFILES) + ['plain'])
        s.add_argument('--h', type=int, help='T2 output rows for c1 (even, H * 7/5 <= 3780)')
        if name == 'record':
            s.add_argument('--seconds', type=float, default=3.0)
            s.add_argument('--at', type=float, nargs='+', default=[0.5, 1.5])
            s.add_argument('--groups', nargs='+', default=['resizer', 'imp', 'prm', 'rows'], choices=sorted(lc.GROUPS))
            s.add_argument('--timing', action='store_true', help='encoder timing hook (needs setup this boot)')
            s.add_argument('--keep', action='store_true', help='leave the profile applied after the take')
            s.add_argument('--d0a0', type=int)
            s.add_argument('--allow-not-og', action='store_true')
    r = sub.add_parser('revert'); r.add_argument('--force', action='store_true')
    sn = sub.add_parser('snap'); sn.add_argument('groups', nargs='+', choices=sorted(lc.GROUPS))
    pk = sub.add_parser('peek'); pk.add_argument('addr', type=lambda x: int(x, 16)); pk.add_argument('count', type=int, nargs='?', default=4)
    po = sub.add_parser('poke'); po.add_argument('addr', type=lambda x: int(x, 16)); po.add_argument('value', type=lambda x: int(x, 16))
    po.add_argument('--yes', action='store_true')
    a = p.parse_args()

    if a.cmd == 'show':
        print(describe(build_profile(a)))
        return
    if a.cmd == 'setup':
        sys.path.insert(0, str(HERE.parent / 'enctest2'))
        import z50_enctest2 as e2
        sys.argv = ['z50_enctest2.py', 'setup']
        e2.main()
        return
    with lc.WpdCamera() as cam:
        c = lc.Cam(cam)
        try:
            if a.cmd == 'status':
                st = lc.load_state()
                ident = c.identity()
                act = c.word(ACT)
                ps = probe_state()
                probe = 'none'
                if ps:
                    probe = ('resident' if lc.ep.resident(c.words, ps['base'])
                             else 'gone (power cycled): run setup before --timing')
                print(json.dumps(dict(firmware=ident, d0a0=c.prop(0xD0A0), movie=c.prop(0xD1A6),
                                      open_gate=act == OGT1, act=hex(act), prm=lc.hits(c),
                                      applied=st.get('applied') and st['applied']['name'], probe=probe), indent=1))
            elif a.cmd == 'hits':
                print(json.dumps(lc.hits(c), indent=1))
            elif a.cmd == 'apply':
                prof = build_profile(a)
                print(describe(prof))
                print(json.dumps(lc.apply(c, prof), indent=1))
            elif a.cmd == 'revert':
                print(lc.revert(c, a.force))
            elif a.cmd == 'snap':
                print(json.dumps(c.snap(a.groups), indent=1))
            elif a.cmd == 'peek':
                ws = c.words(a.addr, a.count)
                for i in range(0, len(ws), 4):
                    print(f'{a.addr + 4 * i:08x}: ' + ' '.join(f'{w:08x}' for w in ws[i:i + 4]))
            elif a.cmd == 'poke':
                if not a.yes:
                    raise lc.Fail(f'would write {a.value:#x} to {a.addr:#x}; add --yes')
                old = c.word(a.addr)
                c.write(lc.alias(a.addr), struct.pack('<I', a.value))
                print(f'{a.addr:#x}: {old:#x} -> {c.word(a.addr):#x}')
            elif a.cmd == 'record':
                prof = build_profile(a)
                if prof and c.word(ACT) != OGT1 and not a.allow_not_og:
                    raise lc.Fail('cascades need the Open Gate frame size (menu); --allow-not-og to override')
                print(describe(prof))
                rep = lc.record(c, prof, a.seconds, tuple(a.at), tuple(a.groups), a.d0a0, a.keep,
                                probe_state() if a.timing else None, label=prof and prof['name'])
                summary(rep, prof)
        except lc.Fail as e:
            raise SystemExit(f'LIVE: {e}')


def summary(rep, prof):
    print('report', rep['file'])
    print('steps', rep['steps'])
    print('hits', rep.get('hits'))
    for stage, s in rep['snaps'].items():
        lc_ = s.get('line_count')
        imp = s.get('imp0_size'), s.get('imp1_size')
        row5 = s.get('isp_row5')
        print(f'  {stage:10s} line_count {lc_}  imp0/1 size {imp}  row5 {row5}')
    if 'timing' in rep:
        print('encoder', rep['timing'])
    if prof:
        print('expect', prof.get('expect'))


if __name__ == '__main__':
    main()
