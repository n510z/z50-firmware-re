"""Read-only, word by word: does the Z50 TOP block have an M10V-like CLKSEL/PLLCNT page at 0x2B201000?
M10V CHIPTOP: CLKSEL1..12 at +0x1000..+0x102C (CLKSEL12 0x..102C: RIBCLK h264 codec clock), PLLCNT1..9 at +0x1030..+0x1050.
The main firmware never touches 0x2B201xxx: a read may hang the bus (battery pull, flash untouched). Each result is appended
to reports/scout-clk.txt BEFORE the next read, so a hang points at the exact address."""
import sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc
import z50_live as zl

LOG = HERE / 'reports' / 'scout-clk.txt'
CONTROL = [0x2B200000, 0x2B20000C, 0x2B200010]            # read fine by HWPROBE 4 and by the firmware
PAGE = [0x2B201000 + 4 * i for i in range(0x64 // 4)]


def log(line):
    with LOG.open('a', encoding='utf-8') as f:
        f.write(line + '\n')
        f.flush()
    print(line, flush=True)


ps = zl.probe_state()
LOG.parent.mkdir(exist_ok=True)
log(f'--- {time.strftime("%Y-%m-%d %H:%M:%S")} scout_clk')
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    for a in CONTROL:
        log(f'control {a:#010x} = {lc.far_words(c, ps, a, 1)[0]:#010x}')
    for a in PAGE:
        log(f'about to read {a:#010x}')
        v = lc.far_words(c, ps, a, 1)[0]
        log(f'page    {a:#010x} = {v:#010x}')
log('done, camera answered every read')
