"""Full card-path check: the camera's own DSC BootLoader (HWBOOT dump) runs in QEMU from reset with the
service pin held, reads a FAT32 card image and runs SAPP*.BIN; WN is in NOR as on the camera.

Prints the card-LED sequence the loader drives (what the user sees on the camera) and, with --read,
files read back from the card image after the run (a payload's report).
"""
import argparse, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fat32img
EMU = Path(r'Z:\proshivka\emulator\emulator')
sys.path.insert(0, str(EMU))
import session_z50
from session_z50 import Session

HWBOOT = Path(r'Z:\proshivka\mv10\evidence\camera\HWBOOT-4-2026-11-14.BIN')
p = argparse.ArgumentParser()
p.add_argument('--file', action='append', default=[], metavar='NAME=PATH', help='root file on the card image')
p.add_argument('--read', action='append', default=[], metavar='NAME', help='root file to read back after the run')
p.add_argument('--firmware', type=Path, default=Path(r'Z:\proshivka\mv10\apps\out\usbw\EG1630WN.BIN'))
p.add_argument('--prefix', default='loader-e2e')
p.add_argument('--seconds', type=int, default=60)
p.add_argument('--image', type=Path)
p.add_argument('--stop', type=lambda v: int(v, 0), help='stop at this address (hardware breakpoint)')
p.add_argument('--peek', action='append', default=[], metavar='ADDR:LEN', help='read guest memory after the run')
p.add_argument('--check-hooks', action='store_true', help='after the run, the 18 WN hook sites must read WM bytes')
p.add_argument('--sd-trace', action='store_true', help='QEMU sdhci/sdcard trace in devices.log')
p.add_argument('--mmio-trace', action='store_true', help='full MMIO trace in devices.log')
p.add_argument('--core1-hold', action='store_true', help='core 1 spins at 0x6c (b .) instead of running the loader')
a = p.parse_args()

files = []
for f in a.file:
    name, path = f.split('=', 1)
    files.append((name, Path(path).read_bytes()))
image = a.image or Path(__file__).with_name(a.prefix + '-card.img')
fat32img.make_image(image, files)

real_popen = session_z50.subprocess.Popen
def popen(args, **kw):
    args = [x.replace('loader,addr=0x10020000', 'loader,addr=0x12650') if x.startswith('loader,addr=0x10020000') else x
            for x in args]
    if a.core1_hold:
        args = [x.replace('addr=0x12650,cpu-num=1', 'addr=0x6c,cpu-num=1') for x in args]
    print('QEMU', ' '.join(args), flush=True)
    return real_popen(args, **kw)
session_z50.subprocess.Popen = popen

rep = dict(card=[(n, len(d)) for n, d in files])
s = Session(a.prefix, firmware=a.firmware, sd_image=image, sd_writable=True, sd_trace=a.sd_trace,
            device_env=dict({'Z50_BOOTLOADER': str(HWBOOT)}, **({'Z50_MMIO_QUIET': None} if a.mmio_trace else {})))
try:
    try:
        if a.stop:
            s.run_to(a.stop, seconds=a.seconds)
            rep['stopped_at'] = hex(a.stop)
        else:
            s.run_for(a.seconds)
    except Exception as e:
        rep['run_error'] = str(e)
    try:
        rep['registers'] = {k: v for k, v in s.remote.registers().items() if k in ('r15', 'r14', 'r13', 'cpsr')}
    except Exception as e:
        rep['inspect_error'] = str(e)
    for spec in a.peek:
        addr, n = (int(x, 0) for x in spec.split(':'))
        try:
            rep.setdefault('peek', {})[hex(addr)] = s.remote.memory(addr, n).hex()
        except Exception as e:
            rep.setdefault('peek', {})[hex(addr)] = 'ERR ' + str(e)[:60]
    if a.check_hooks:
        HOOKS = [(249648, 8), (251104, 8), (499400, 8), (247976, 8), (250166, 10), (235534, 10), (306004, 8),
                 (309838, 10), (309700, 8), (2268330, 10), (2281056, 8), (2002178, 10), (3601212, 8), (3432236, 8),
                 (3223232, 8), (3222448, 8), (232456, 8), (3457098, 10)]
        wm = Path('Z:/proshivka/mv10/apps/out/usbw/EG1630WM.BIN').read_bytes()
        try:
            bad = [hex(0x10020000 + o) for o, n in HOOKS if s.remote.memory(0x10020000 + o, n) != wm[o:o + n]]
            rep['hook_sites_not_restored'] = bad
            rep['hooks_clean_in_running_code'] = not bad
        except Exception as e:
            rep['hooks_error'] = str(e)
finally:
    s.close()
log = (s.out / 'devices.log').read_text(encoding='utf-8', errors='replace')
led = [l for l in log.splitlines() if l.startswith('Z50_BOOT_GPIO')]
rep['boot_loader_mode'] = any(l.startswith('Z50_BOOTLOADER') for l in log.splitlines())
rep['led_writes'] = len(led)
rep['led_first'] = led[:12]
rep['led_last'] = led[-4:]
rep['unmodeled_or_errors'] = [l for l in log.splitlines() if 'rror' in l or 'abort' in l.lower()][:15]
rep['read_back'] = {}
for name in a.read:
    try:
        rep['read_back'][name] = fat32img.read_file(image, name)[:256].hex()
    except Exception as e:
        rep['read_back'][name] = 'ERR ' + str(e)
rep['out'] = str(s.out)
print(json.dumps(rep, indent=1))
