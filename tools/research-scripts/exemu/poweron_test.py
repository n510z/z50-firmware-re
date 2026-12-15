#!/usr/bin/env python3
# Drive the EX1630 firmware to RTOS idle, then synthetically invoke the PowMgCyc
# power-on (0x0802E0DC) and power-off (0x0802E1D0) handlers to capture GPIO writes.
import sys, os, time, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_ex1630 as R
from unicorn import *
from unicorn.arm_const import *

OUT = os.path.dirname(os.path.abspath(__file__))

def proof_strings(ram):
    names = [b'PowMgCyc', b'SwMngCyc', b'BatCm', b'McuMgCyc', b'SbMng', b'WatchDog',
             b'RtcMgCyc', b'ShterAlm', b'LnPrtAl', b'SwichCy1', b'cyclichandler', b'memorypool']
    found = {}
    for n in names:
        i = ram.find(n)
        found[n.decode()] = hex(0x20000000 + i) if i >= 0 else None
    return found

def invoke(e, addr, r0, scratch_sp=0x2003FE00, tramp=0x2003FF00, max_slices=24, slice_count=500_000, tick_irq=None):
    uc = e.uc
    uc.mem_write(tramp, b'\xfe\xe7')            # 1: b .
    mark = len(e.gpio_trace)
    calls_mark = len(e.call_log)
    # snapshot
    regs = {n: uc.reg_read(getattr(sys.modules['unicorn.arm_const'], n))
            for n in ['UC_ARM_REG_R0','UC_ARM_REG_R1','UC_ARM_REG_R2','UC_ARM_REG_R3',
                      'UC_ARM_REG_R12','UC_ARM_REG_SP','UC_ARM_REG_LR','UC_ARM_REG_PC','UC_ARM_REG_XPSR']}
    uc.reg_write(UC_ARM_REG_SP, scratch_sp)
    uc.reg_write(UC_ARM_REG_LR, tramp | 1)
    uc.reg_write(UC_ARM_REG_R0, r0)
    start = addr | 1
    done = False
    for i in range(max_slices):
        if tick_irq is not None and i % 1 == 0:
            e.pend_irq(tick_irq, 'TICK')
        try:
            uc.emu_start(start, 0, timeout=30_000_000, count=slice_count)
        except UcError as ex:
            pc = e.pc()
            if 0xFFFFFFF0 <= pc <= 0xFFFFFFFE:
                e.do_exception_return(pc | 1)
                start = e.pc() | 1
                continue
            print('  invoke %08x err %s at pc=%08x' % (addr, ex, pc))
            break
        pc = e.pc()
        if 0xFFFFFFF0 <= pc <= 0xFFFFFFFE:
            e.do_exception_return(pc | 1); start = e.pc() | 1; continue
        if e.pending_irqs and not e.in_irq:
            e.inject_irq(); start = e.pc() | 1; continue
        if pc == tramp:
            done = True
            break
        start = pc | 1
    # restore
    for n, v in regs.items():
        uc.reg_write(getattr(sys.modules['unicorn.arm_const'], n), v)
    e.in_irq = False
    return done, e.gpio_trace[mark:], e.call_log[calls_mark:]

def fmt_gpio(entries):
    out = []
    for n, pc, t in entries:
        out.append('%10d pc=%08x %s' % (n, pc, t))
    return out

def main():
    t0 = time.time()
    e = R.Emu()
    print('phase 1: boot without ticks...', flush=True)
    err = e.run(max_slices=40, slice_count=2_000_000, wall_limit_s=600, tick_irq=None)
    print('phase 1 halt:', e.halt_reason, 'blocks:', len(e.blocks), 'irqs:', len(e.irq_log),
          'gpio:', len(e.gpio_trace), 'time %.0fs' % (time.time()-t0), flush=True)
    # Patch (emulator only): make the two busy-wait loops in 0x0802E05C exit instantly
    # (system time never advances without timer IRQs; we only want the GPIO ordering).
    for a in (0x0802E090, 0x0802E0A2):
        e.uc.mem_write(a, b'\x00\xbf\x00\xbf')   # nop;nop  (kill 'blo' back-branch)
    e.uc.ctl_flush_tb()
    ram = bytes(e.uc.mem_read(0x20000000, 0x40000))
    open(os.path.join(OUT, 'ram-dump.bin'), 'wb').write(ram)
    proof = proof_strings(ram)
    print('module-name proof:', proof)
    with open(os.path.join(OUT, 'boot-gpio.log'), 'w') as f:
        f.write('\n'.join(fmt_gpio(e.gpio_trace)))
    # top blocks to show idle loop
    with open(os.path.join(OUT, 'misc.log'), 'a') as f:
        f.write('poweron_test: blocks=%d\n' % len(e.blocks))
        for a, c in sorted(e.blocks.items(), key=lambda kv: -kv[1])[:20]:
            f.write('  block %08x x%d\n' % (a, c))

    results = {}
    for name, addr, r0 in [('poweron_0802e0dc_r9', 0x0802E0DC, 9),
                           ('poweron_0802e0dc_r0', 0x0802E0DC, 0),
                           ('poweroff_0802e1d0_r0', 0x0802E1D0, 0),
                           ('poweroff_0802e1d0_r1', 0x0802E1D0, 1),
                           ('wrapper_0803ac00_r0', 0x0803AC00, 0)]:
        print('invoking %s ...' % name, flush=True)
        done, gtrace, ctrace = invoke(e, addr, r0)
        results[name] = (done, gtrace, ctrace)
        print('  returned=%s gpio-writes=%d calls=%d' % (done, len(gtrace), len(ctrace)), flush=True)
        with open(os.path.join(OUT, 'invoke-%s.log' % name), 'w') as f:
            f.write('returned=%s\n' % done)
            f.write('\n'.join(fmt_gpio(gtrace)))
            f.write('\n-- call log --\n')
            for n, a, nm, r0_, r1, r2, r3 in ctrace:
                f.write('%10d %08x %-18s r0=%08x r1=%08x r2=%08x r3=%08x\n' % (n, a, nm, r0_, r1, r2, r3))
        # RAM re-dump after each invocation (state evolution)
        open(os.path.join(OUT, 'ram-after-%s.bin' % name), 'wb').write(
            bytes(e.uc.mem_read(0x20000000, 0x40000)))
    print('done %.0fs' % (time.time()-t0))

if __name__ == '__main__':
    main()
