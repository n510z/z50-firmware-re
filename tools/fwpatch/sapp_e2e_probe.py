"""End-to-end SAPP check: broken WN in NOR, CPUs start in the SAPP payload at its load address."""
import sys, json, struct, argparse
from pathlib import Path
EMU = Path(r'Z:\proshivka\emulator\emulator')
sys.path.insert(0, str(EMU))
import session_z50
from session_z50 import Session

p = argparse.ArgumentParser()
p.add_argument('--sapp', type=Path, required=True)
p.add_argument('--firmware', type=Path, default=Path(r'Z:\proshivka\mv10\apps\out\usbw\EG1630WN.BIN'))
p.add_argument('--wm', type=Path, default=Path(r'Z:\proshivka\mv10\apps\out\usbw\EG1630WM.BIN'))
p.add_argument('--prefix', default='sapp-e2e')
p.add_argument('--seconds', type=int, default=300)
p.add_argument('--observe', type=int, default=20)
p.add_argument('--one-core', action='store_true', help='core 1 starts in firmware, not in the stub')
p.add_argument('--stop', type=lambda v: int(v, 0), default=0x100531bc)
a = p.parse_args()

sapp = a.sapp.read_bytes()
assert sapp[-16:-12] == b'SAPP'
load = struct.unpack_from('<I', sapp, len(sapp) - 12)[0]
payload = Path(__file__).with_name(a.prefix + '-payload.bin')
payload.write_bytes(sapp[:-16])

real_popen = session_z50.subprocess.Popen
def popen(args, **kw):
    out, n = [], 0
    for x in args:
        if x.startswith('loader,addr=0x10020000'):
            n += 1
            if not (a.one_core and 'cpu-num=1' in x):
                x = x.replace('0x10020000', hex(load))
        out.append(x)
    out += ['-device', f'loader,file={payload},addr={hex(load)},force-raw=on']
    print('QEMU', out, flush=True)
    return real_popen(out, **kw)
session_z50.subprocess.Popen = popen

HOOKS = [(249648, 8), (251104, 8), (499400, 8), (247976, 8), (250166, 10), (235534, 10), (306004, 8),
         (309838, 10), (309700, 8), (2268330, 10), (2281056, 8), (2002178, 10), (3601212, 8), (3432236, 8),
         (3223232, 8), (3222448, 8), (232456, 8), (3457098, 10)]
wm = a.wm.read_bytes()
rep = dict(sapp=str(a.sapp), load=hex(load))
s = Session(a.prefix, firmware=a.firmware, sd_image=session_z50.ROOT / 'emulator/.local/sd-lab.img')
try:
    try:
        def cap(r, regs):
            d = {}
            for name, addr, n in (('va_hook', 0x1005cf30, 8), ('ram_hook', 0xCC45cf30, 8), ('static_pt100', 0xCC430400, 4),
                                  ('va_pt100', 0x10030400, 4), ('dyn_pt100', 0xC29A4400, 4), ('dyn_pt107', 0xC29A441c, 4)):
                try: d[name] = r.memory(addr, n).hex()
                except Exception as e: d[name] = 'ERR ' + str(e)[:40]
            print('HIT', regs['r15'], 'lr', regs['r14'], 'r0', regs['r0'], 'r1', regs['r1'], 'r2', regs['r2'], d, flush=True)
            return d
        s.run_to(a.stop, seconds=a.seconds, capture=cap,
                 observe=(0x10020000, 0x10020284, 0x1002d6c0, 0x101aa960, 0x101aaa88, 0x101aaac0, 0x101aa8d4, 0x101aaaa4, 0x101aa98e))
        rep['checkpoint_reached'] = True
        s.run_for(a.observe)
        rep['observed_after_checkpoint_s'] = a.observe
    except Exception as e:
        rep['checkpoint_reached'] = False
        rep['error'] = str(e)
    try:
        rep['registers'] = {k: v for k, v in s.remote.registers().items() if k in ('r15', 'r14', 'r13', 'cpsr')}
        bad = []
        for off, n in HOOKS:
            got = s.remote.memory(0x10020000 + off, n)
            if got != wm[off:off + n]:
                bad.append(hex(0x10020000 + off))
        rep['hook_sites_not_restored'] = bad
        rep['hooks_clean_in_running_code'] = not bad
    except Exception as e:
        rep['inspect_error'] = str(e)
finally:
    s.close()
log = (s.out / 'devices.log').read_text(encoding='utf-8', errors='replace')
rep['devices_log_tail'] = log[-600:]
rep['unmodeled_or_errors'] = [l for l in log.splitlines() if 'UNMODELED' in l or 'rror' in l or 'abort' in l.lower()][:20]
rep['out'] = str(s.out)
print(json.dumps(rep, indent=1))
