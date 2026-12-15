# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential execution sweep: which writes depend on the 4K width in table 0x1136b184?

For each candidate function (call-graph neighbourhood of the geometry accessors, from the
Ghidra export) and each random input seed, run the function twice in Unicorn: stock image
and image with the 4K width 3840 -> 3328 at 0x1136b1b4/0x1136b1c0. Arguments point to
scratch structs filled from the seed (bytes drawn from values the firmware uses as mode
codes). Every MMIO write (0x04xxxxxx, 0x2xxxxxxx) and every RAM store is recorded; writes
that differ between the two runs are reported. Unmapped memory is mapped on demand (zero),
svc returns 0, each run is capped. A difference proves data dependence inside this
synthetic context only - it is a pointer for disassembly/camera checks, not a proof of
hardware behaviour.
Usage: python3 diffexec.py EG functions.jsonl outdir [workers]
"""
import json
import multiprocessing as mp
import os
import random
import struct
import sys
import time

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_WRITE, \
    UC_HOOK_MEM_UNMAPPED, UC_HOOK_INTR, UC_PROT_ALL
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, \
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

BASE = 0x10020000
ACCESSORS = [0x101e60e4, 0x101e6104, 0x101e610e, 0x101e6118, 0x101e6122, 0x101e612c, 0x101e6136,
             0x101e6140, 0x101e614a, 0x101e6154, 0x101e615e, 0x101e6172, 0x101e617a, 0x101e618e,
             0x101e619a, 0x101e61f0, 0x101e6246, 0x101e62fa, 0x101e6306]
PATCH = [(0x1136b1b4, 3840, 3328), (0x1136b1c0, 3840, 3328)]
SCRATCH = 0xd8000000        # 16 structs x 0x4000
STACK = 0xd7f00000
RET = 0xd7e00000
SEEDS = int(os.environ.get('DIFF_SEEDS', '48'))
SKIP_FUNCS = int(os.environ.get('DIFF_SKIP_FUNCS', '0'))   # resume: first N candidates already swept
INSN_CAP = 100000
TIME_CAP_US = 1000000       # wall-clock guard; a run stopped by it is not compared (non-deterministic)
PAGE_CAP = 512              # on-demand zero pages per run (memset over a random length otherwise
                            # maps thousands of pages and Unicorn's region list makes it quadratic)
BYTES = [0, 0, 0, 1, 1, 2, 2, 3, 4, 5, 6, 8, 0x12, 0x1b, 0x20, 0xff]
GPRS = [UC_ARM_REG_R0 + i for i in range(13)]

IMAGES = {}


def load(path):
    img = bytearray(open(path, 'rb').read())
    patched = bytearray(img)
    for at, old, new in PATCH:
        assert struct.unpack_from('<H', img, at - BASE)[0] == old
        struct.pack_into('<H', patched, at - BASE, new)
    scatter = []
    for off in range(0x14000, 0x14100, 0x10):
        s, d, n, f = struct.unpack_from('<4I', img, off)
        if f != 0x1002006c:
            break
        scatter.append((s, d, n))
    return bytes(img), bytes(patched), scatter


class Machine:
    """One Unicorn per worker process; after each run only dirty pages are restored."""
    def __init__(self, image, scatter):
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.image = image
        u.mem_map(0x10000000, 0x02000000); u.mem_write(BASE, image)
        self.snap = {}                      # page -> original bytes (None = on-demand zero page)
        self.fixed = []
        for s, d, n in scatter:
            lo = d & ~0xfff; hi = (d + n + 0xfff) & ~0xfff
            try:
                u.mem_map(lo, hi - lo); self.fixed.append((lo, hi))
            except UcError:
                pass
            u.mem_write(d, image[s - BASE:s - BASE + n])
        u.mem_map(STACK - 0x80000, 0x100000); u.mem_map(RET, 0x1000)
        u.mem_write(RET, b'\x00\xbf' * 8)
        u.mem_map(SCRATCH, 0x40000)
        self.fixed += [(STACK - 0x80000, STACK + 0x80000), (SCRATCH, SCRATCH + 0x40000), (0x10000000, 0x12000000)]
        self.dirty = set(); self.ondemand = set(); self.writes = []
        u.hook_add(UC_HOOK_MEM_UNMAPPED, self.unmapped)
        u.hook_add(UC_HOOK_MEM_WRITE, self.wr)
        u.hook_add(UC_HOOK_INTR, self.svc)

    def unmapped(self, uc, access, addr, size, value, _):
        page = addr & ~0xfff
        if len(self.ondemand) >= PAGE_CAP:
            return False
        try:
            uc.mem_map(page, 0x1000)
        except UcError:
            return False
        self.ondemand.add(page)
        return True

    def wr(self, uc, access, addr, size, value, _):
        page = addr & ~0xfff
        for p in {page, (addr + size - 1) & ~0xfff}:
            if p not in self.dirty and p not in self.ondemand:
                try:
                    self.snap[p] = bytes(uc.mem_read(p, 0x1000)); self.dirty.add(p)
                except UcError:
                    pass
        if (0x04000000 <= addr < 0x05000000) or (0x20000000 <= addr < 0x30000000) or \
           (0xc0000000 <= addr < 0xd7e00000) or (SCRATCH <= addr < SCRATCH + 0x40000):
            self.writes.append((addr, size, value & ((1 << (8 * size)) - 1)))

    def svc(self, uc, intno, _):
        if intno != 2:          # not svc (udf/bkpt/abort/wfi...): stop, resuming may loop forever
            self.trap = intno; uc.emu_stop(); return
        uc.reg_write(UC_ARM_REG_R0, 0)

    def reset(self):
        for p in self.dirty:
            self.u.mem_write(p, self.snap[p])
        for p in self.ondemand:
            self.u.mem_unmap(p, 0x1000)
        self.dirty.clear(); self.ondemand.clear(); self.snap.clear(); self.writes = []

    def set_variant(self, patched):
        for at, old, new in PATCH:
            self.u.mem_write(at, struct.pack('<H', new if patched else old))


MACHINE = {}
FILLS = {}


def emulate(image, scatter, func, seed, patched=False):
    m = MACHINE.get('m')
    if m is None:
        m = MACHINE['m'] = Machine(image, scatter)
    m.set_variant(patched)
    u = m.u
    rnd = random.Random(seed)
    arg_rnd = random.Random(seed * 7919 + 1)   # independent of the fill cache
    fill = FILLS.get(seed)
    if fill is None:
        FILLS.clear(); fill = FILLS[seed] = bytes(rnd.choices(BYTES, k=0x40000))
    u.mem_write(SCRATCH, fill)
    for reg in GPRS:            # r4-r12 must not leak from the previous run
        u.reg_write(reg, 0)
    for i, reg in enumerate((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)):
        u.reg_write(reg, SCRATCH + 0x4000 * (i + arg_rnd.randrange(0, 12)) + 0x40 * arg_rnd.randrange(0, 4))
    u.reg_write(UC_ARM_REG_SP, STACK); u.reg_write(UC_ARM_REG_LR, RET | 1)
    status = 'ok'
    m.trap = None
    t0 = time.monotonic()
    try:
        u.emu_start(func | 1, RET, timeout=TIME_CAP_US, count=INSN_CAP)
        if m.trap is not None:
            status = f'trap:{m.trap}'
        elif u.reg_read(UC_ARM_REG_PC) & ~1 != RET:
            status = 'timeout' if time.monotonic() - t0 >= TIME_CAP_US / 1e6 * 0.95 else 'cap'
    except UcError as e:
        status = 'err:' + str(e)[:40]
    writes = m.writes
    m.reset()
    return writes, status


def work(args):
    func, seed = args
    stock, _, scatter = IMAGES['v']
    a, sa = emulate(stock, scatter, func, seed, False)
    b, sb = emulate(stock, scatter, func, seed, True)
    if a == b or 'timeout' in (sa, sb):
        return None
    c, sc = emulate(stock, scatter, func, seed, False)   # determinism control: stock twice
    if c != a:
        return dict(func=hex(func), seed=seed, nondeterministic=True)
    diff = []
    la, lb = len(a), len(b)
    for i in range(min(la, lb)):
        if a[i] != b[i]:
            diff.append(dict(i=i, addr=hex(a[i][0]), size=a[i][1], stock=a[i][2], patched=b[i][2],
                             addr_patched=hex(b[i][0])))
            if len(diff) >= 24:
                break
    vals = {3840, 3328, 0xf00, 0xd00, 2160 * 3840, 2160 * 3328}
    mmio = [d for d in diff if (0x20000000 <= int(d['addr'], 16) < 0x30000000) or (0x04000000 <= int(d['addr'], 16) < 0x05000000)]
    return dict(func=hex(func), seed=seed, status=[sa, sb], writes=[la, lb], first_diffs=diff,
                mmio_diffs=mmio, size_values=[d for d in diff if d['stock'] in vals or d['patched'] in vals])


def candidates(functions_jsonl):
    F = {}
    for l in open(functions_jsonl):
        f = json.loads(l); F[f['entry']] = f
    callers = {e: set(f['callers']) for e, f in F.items()}
    # upward 3 levels from accessors, then downward 2 levels from that set
    cur = set(ACCESSORS); up = set(cur)
    for _ in range(3):
        cur = {c for x in cur for c in callers.get(x, ())} - up; up |= cur
    down = set(up); cur = set(up)
    for _ in range(2):
        cur = {c for x in cur for c in F.get(x, {}).get('callees', [])} - down; down |= cur
    return sorted(e for e in down if 0x10020000 <= e < 0x10560000 and F.get(e, {}).get('size', 0) > 4)


HANG_S = 20     # a task running longer than this is killed by the supervisor (Unicorn's own timeout
                # does not fire in some native loops; seen on the server: all workers stuck)


def worker(wid, taskq, resq, cur):
    while True:
        item = taskq.get()
        if item is None:
            return
        idx, task = item
        cur[2 * wid] = idx; cur[2 * wid + 1] = int(time.time())
        r = work(task)
        cur[2 * wid + 1] = 0            # only killed while non-zero, i.e. never inside queue calls
        resq.put((idx, r))


def main():
    eg, fj, outdir = sys.argv[1:4]
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else os.cpu_count()
    os.makedirs(outdir, exist_ok=True)
    IMAGES['v'] = load(eg)              # inherited by forked workers
    funcs = candidates(fj)[SKIP_FUNCS:]
    tasks = [(f, s) for f in funcs for s in range(SEEDS)]
    random.Random(1).shuffle(tasks)     # spread slow functions over all workers
    t0 = time.time(); done = 0; hits = 0; nondet = 0; hung = 0; last = 0
    status = os.path.join(outdir, 'status.json')
    name = os.environ.get('DIFF_OUT', 'diffexec.jsonl')
    ctx = mp.get_context('fork')
    taskq, resq = ctx.Queue(), ctx.Queue()
    cur = ctx.Array('q', 2 * workers, lock=False)
    for i, t in enumerate(tasks):
        taskq.put((i, t))
    for _ in range(workers):
        taskq.put(None)
    procs = [ctx.Process(target=worker, args=(w, taskq, resq, cur), daemon=True) for w in range(workers)]
    for p in procs:
        p.start()
    with open(os.path.join(outdir, name), 'w') as out, \
         open(os.path.join(outdir, 'hangs.jsonl'), 'w') as hout:
        while done < len(tasks):
            try:
                _, r = resq.get(timeout=2)
                done += 1
                if r and r.get('nondeterministic'):
                    nondet += 1
                elif r:
                    hits += 1; out.write(json.dumps(r) + '\n'); out.flush()
            except Exception:
                pass
            now = time.time()
            for w, p in enumerate(procs):
                st = cur[2 * w + 1]
                if st and now - st > HANG_S:
                    p.kill(); p.join()
                    f, s = tasks[cur[2 * w]]
                    hout.write(json.dumps(dict(func=hex(f), seed=s)) + '\n'); hout.flush()
                    hung += 1; done += 1; cur[2 * w + 1] = 0
                    procs[w] = ctx.Process(target=worker, args=(w, taskq, resq, cur), daemon=True)
                    procs[w].start()
            if now - last > 10 or done == len(tasks):
                last = now
                rate = done / max(1e-3, now - t0)
                open(status, 'w').write(json.dumps(dict(phase='decompile' if done < len(tasks) else 'complete',
                    done=done, total=len(tasks), failed=nondet + hung, hung=hung, nondet=nondet, hits=hits,
                    functions=len(funcs), per_sec=round(rate, 1),
                    eta_min=round((len(tasks) - done) / max(rate, 0.01) / 60, 1))) + '\n')
    for p in procs:
        p.kill()
    open(os.path.join(outdir, 'phase.txt'), 'w').write(f'complete\n{hits} differing runs of {len(tasks)}, {nondet} non-deterministic, {hung} hung\n{int(time.time()*1000)}\n')


if __name__ == '__main__':
    main()
