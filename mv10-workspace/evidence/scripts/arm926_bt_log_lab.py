"""Unicorn lab: execute the Z50 ARM926 blob (REALOS + BT stack) and capture its disabled debug log.

The blob (EG image 0x119ec030..0x11c32ef0) runs at 0xC1000000 on the ARM926. All stack messages
go through log(tag, fmt, ...) at 0xc11047ec, which is `bx lr` in the release build. This lab hooks
that address and prints "tag: formatted message".

Everything outside the blob is a guess: unmapped memory is auto-mapped as zero pages and every
MMIO access is recorded, so the first runs show where boot waits for hardware.

Usage:
  python -I arm926_bt_log_lab.py <z50-eg-stock.bin> [--max N] [--out report.json]
         [--poke ADDR=VAL ...] [--start ADDR] [--call FUNC:r0,r1,r2,r3]
"""
import argparse, json, struct, sys, collections
from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_UNMAPPED, \
    UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_PROT_ALL
from unicorn.arm_const import *

B = 0x10020000
BLOB_IMG, BLOB_END, RUN = 0x119ec030, 0x11c32ef0, 0xC1000000
LOG_FN = 0xc11047ec
PAGE = 0x1000
RAM_LO, RAM_HI = 0xC0000000, 0xC2000000   # ARM926 DRAM window (assumption)

def cstr(mu, a, n=200):
    try:
        b = bytes(mu.mem_read(a, n))
    except UcError:
        return f'<bad 0x{a:08x}>'
    return b.split(b'\0')[0].decode('latin1')

def fmt(mu, f, args):
    out, i, ai = [], 0, 0
    while i < len(f):
        c = f[i]
        if c != '%':
            out.append(c); i += 1; continue
        j = i + 1
        while j < len(f) and f[j] in '-+ #0123456789.lhz':
            j += 1
        if j >= len(f):
            break
        conv = f[j]; spec = f[i:j + 1]
        if conv == '%':
            out.append('%')
        else:
            v = args(ai); ai += 1
            pyspec = spec.replace('l', '').replace('h', '').replace('z', '')
            try:
                if conv == 's':
                    out.append(pyspec[:-1].replace('%', '%') % () if False else (('%' + pyspec[1:-1] + 's') % cstr(mu, v)))
                elif conv in 'di':
                    out.append(('%' + pyspec[1:-1] + 'd') % struct.unpack('<i', struct.pack('<I', v))[0])
                elif conv in 'uxXoc':
                    out.append(('%' + pyspec[1:-1] + conv) % (v & 0xFF if conv == 'c' else v))
                elif conv == 'p':
                    out.append(f'0x{v:08x}')
                else:
                    out.append(spec)
            except Exception:
                out.append(spec)
        i = j + 1
    return ''.join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('eg'); ap.add_argument('--max', type=int, default=5_000_000)
    ap.add_argument('--out'); ap.add_argument('--poke', nargs='*', default=[])
    ap.add_argument('--start', default='0xC1000060')
    ap.add_argument('--nop', nargs='*', default=['0xc1000124'], help='ARM words replaced by NOP (default: MMU enable)')
    ap.add_argument('--call', help='FUNC:r0,r1,r2,r3 - call one function and return')
    a = ap.parse_args()
    d = open(a.eg, 'rb').read()
    blob = d[BLOB_IMG - B:BLOB_END - B]
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    try:
        from unicorn.arm_const import UC_CPU_ARM_926
        mu.ctl_set_cpu_model(UC_CPU_ARM_926)
    except Exception as e:
        print('cpu model not set:', e)
    mu.mem_map(RAM_LO, RAM_HI - RAM_LO, UC_PROT_ALL)
    mu.mem_write(RUN, blob)
    mu.mem_map(0, 0x10000, UC_PROT_ALL)          # low vectors / SRAM guess
    mu.mem_write(0, blob[:0x40])
    for x in a.nop:
        mu.mem_write(int(x, 16), struct.pack('<I', 0xE1A00000))
    for p in a.poke:
        k, v = p.split('='); mu.mem_write(int(k, 16), struct.pack('<I', int(v, 16)))

    log, mmio, automap = [], collections.Counter(), []
    hot = collections.Counter()
    pcs = collections.deque(maxlen=4096); stall = {'pc': None}
    n = {'i': 0}

    def on_unmapped(mu, access, addr, size, value, ud):
        base = addr & ~(PAGE - 1)
        try:
            mu.mem_map(base, PAGE, UC_PROT_ALL)
        except UcError:
            return False
        automap.append(base)
        return True

    gicw = {}
    def on_mem(mu, access, addr, size, value, ud):
        if not (RAM_LO <= addr < RAM_HI) and addr >= 0x10000:
            mmio[('W' if access == 17 else 'R', addr & ~3)] += 1
            if access == 17 and 0x04300000 <= addr < 0x04310000:
                gicw.setdefault(addr, []).append(value)

    def on_code(mu, addr, size, ud):
        n['i'] += 1
        if (addr | 1) == (LOG_FN | 1):
            r = [mu.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
            sp = mu.reg_read(UC_ARM_REG_SP)
            def arg(k):
                if k < 2: return r[2 + k]
                return struct.unpack('<I', bytes(mu.mem_read(sp + 4 * (k - 2), 4)))[0]
            tag, f = cstr(mu, r[0], 32), cstr(mu, r[1])
            lr = mu.reg_read(UC_ARM_REG_LR)
            line = f'{tag}: {fmt(mu, f, arg)}'
            log.append({'i': n['i'], 'lr': f'0x{lr:08x}', 'msg': line})
            print(f'[{n["i"]:>9}] {line}   (lr 0x{lr:08x})')
        if n['i'] % 997 == 0:
            hot[addr & ~0xF] += 1
        if n['i'] % 200000 == 0:
            pcs.append(addr)
            if len(pcs) >= 50 and len(set(list(pcs)[-50:])) <= 3 and stall['pc'] is None:
                stall['pc'] = addr

    excs = collections.Counter(); svc_callers = collections.Counter()
    def on_intr(mu, intno, ud):
        if intno == 2:
            svc_callers[(mu.reg_read(UC_ARM_REG_PC), mu.reg_read(UC_ARM_REG_LR))] += 1
        # ARM exception entry done by hand: 1=undef, 2=SVC, 3=prefetch abort, 4=data abort
        vec = {1: (0x04, 0x1B, 4), 2: (0x08, 0x13, 0), 3: (0x0C, 0x17, 4), 4: (0x10, 0x17, 8)}.get(intno)
        pc = mu.reg_read(UC_ARM_REG_PC); cpsr = mu.reg_read(UC_ARM_REG_CPSR)
        excs[(intno, pc)] += 1
        if vec is None:
            mu.emu_stop(); return
        off, mode, lradj = vec
        thumb = cpsr & 0x20
        ret = pc if intno == 2 else pc + lradj   # Unicorn: PC is already past the SVC
        mu.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x3F) | mode | 0x80)
        mu.reg_write(UC_ARM_REG_SPSR, cpsr)
        mu.reg_write(UC_ARM_REG_LR, ret)
        mu.reg_write(UC_ARM_REG_PC, RUN + off)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)
    mu.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, on_mem)
    mu.hook_add(UC_HOOK_CODE, on_code)

    stop = None
    mu.reg_write(UC_ARM_REG_SP, 0xC1FF0000)
    try:
        if a.call:
            f, rs = a.call.split(':'); f = int(f, 16)
            for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), rs.split(',')):
                if v: mu.reg_write(reg, int(v, 16))
            mu.reg_write(UC_ARM_REG_LR, 0xC1FFFF00)
            mu.emu_start(f, 0xC1FFFF00, count=a.max)
        else:
            mu.emu_start(int(a.start, 16), 0xFFFFFFFF, count=a.max)
    except UcError as e:
        stop = str(e)
    pc = mu.reg_read(UC_ARM_REG_PC)
    rep = {'instructions': n['i'], 'final_pc': f'0x{pc:08x}', 'error': stop,
           'stall_pc': f'0x{stall["pc"]:08x}' if stall['pc'] else None,
           'log_lines': len(log), 'log': log,
           'exceptions': [{'intno': k[0], 'pc': f'0x{k[1]:08x}', 'count': c} for k, c in excs.most_common(20)],
           'hot_pc': [{'pc': f'0x{k:08x}', 'samples': c} for k, c in hot.most_common(25)],
           'svc_callers': [{'svc_pc': f'0x{k[0]:08x}', 'lr': f'0x{k[1]:08x}', 'count': c} for k, c in svc_callers.most_common(15)],
           'gic_writes': {f'0x{k:08x}': [f'0x{v:08x}' for v in vs[:8]] for k, vs in sorted(gicw.items())},
           'automapped_pages': [f'0x{x:08x}' for x in automap[:200]],
           'mmio_top': [{'rw': k[0], 'addr': f'0x{k[1]:08x}', 'count': c} for k, c in mmio.most_common(400)]}
    print(json.dumps({k: v for k, v in rep.items() if k not in ('log',)}, indent=1)[:6000])
    if a.out:
        json.dump(rep, open(a.out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)

if __name__ == '__main__':
    main()
