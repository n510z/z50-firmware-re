#!/usr/bin/env python3
"""Feed SoC frames into the emulated EX MCU (USART2 RX) and watch:
- USART2 TX bytes (EX replies)
- writes to 0x2000F8C6 (CDSC flag) / 0x2000F8CA
- cmd landing zones (0x20010EC4 cmd1, 0x20010FDE cmd6, ...)
- GPIO pin writes (rails)
Usage: python ex_feed.py [frames_dir]
"""
import sys, os, time, struct, argparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/exemu')
import run_ex1630 as base
from unicorn import *
from unicorn.arm_const import *

USART2 = 0x40004400
IRQ_USART2 = 38            # STM32F4 vector position (IRQn 38)

# RAM watch points on the EX
WATCH = {
    0x2000F8C6: 'CDSC_FLAG',
    0x2000F8CA: 'CDSC_SUBMODE',
    0x2000F8C0: 'MODE_WORD',
    0x20010EC4: 'CMD1_LAND(0x18B)',
    0x20010FDE: 'CMD6_LAND(0x6aB)',
    0x20010F68: 'CMD4_LAND(0x6aB)',
    0x20010E1C: 'CMD8_SEL',
    0x200110C2: 'CMD0A_GATES',
    0x200110CB: 'CMD10_LAND(0xEB)',
    0x2000F2E8: 'UART_STATE',
}


class FeedEmu(base.Emu):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.rxq = bytearray()
        self.usart_writes = []
        self.feed_log = []
        self.watch_hits = []
        self.last_sr_read = 0

    # ---- inject bytes ----
    def feed(self, data, note=''):
        self.rxq += data
        self.feed_log.append((self.ninstr, note, len(data), len(self.rxq)))
        print('FEED %-28s +%d bytes (queue %d)' % (note, len(data), len(self.rxq)), flush=True)
        self.maybe_pend_usart2()

    def maybe_pend_usart2(self):
        if not self.rxq:
            return
        cr1 = self.ld(USART2 + 0x0C, 4)
        if cr1 & (1 << 5):          # RXNEIE
            self.pend_irq(IRQ_USART2, 'RXNE')
        if cr1 & (1 << 4):          # IDLEIE
            self.pend_irq(IRQ_USART2, 'IDLE')

    # ---- override USART2 read behavior ----
    def periph_read(self, uc, off, size, ud):
        a = 0x40000000 + off
        if a == USART2 + 0x00:      # SR
            v = self.ld(a, size)
            v = (v & ~0x3F) | 0xC0  # TXE|TC set; clear RXNE/IDLE/PE/ORE/NE/FE below
            if self.rxq:
                v |= (1 << 5)       # RXNE
            # IDLE: set when queue was drained (frame gap)
            v |= (1 << 4) if (not self.rxq and getattr(self, 'idle_gap', False)) else 0
            self.last_sr_read = self.ninstr
            return v
        if a == USART2 + 0x04:      # DR: pop next RX byte
            if self.rxq:
                b = self.rxq.pop(0)
                self.idle_gap = False
                if len(self.uart_rx_log) < 20000:
                    self.uart_rx_log.append((self.ninstr, b))
                self.maybe_pend_usart2()
                return b
            return 0
        return super().periph_read(uc, off, size, ud)

    def periph_write(self, uc, off, size, val, ud):
        a = 0x40000000 + off
        if USART2 <= a < USART2 + 0x20:
            self.usart_writes.append((self.ninstr, a - USART2, val, self.pc()))
        # frame-gap detection: after last byte consumed + some traffic, IDLE fires once
        super().periph_write(uc, off, size, val, ud)
        if a == USART2 + 0x0C and not self.rxq:
            # CR1 write with empty queue: arm one-shot IDLE
            self.idle_gap = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--slices', type=int, default=200)
    ap.add_argument('--count', type=int, default=2_000_000)
    ap.add_argument('--feed-at', type=int, default=25, help='slice index to start feeding')
    ap.add_argument('--gap', type=int, default=6, help='slices between frames')
    ap.add_argument('--frames', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'frames'))
    a = ap.parse_args()

    e = FeedEmu(trace_gpio=True, verbose=False)
    e.uart_rx_log = []

    # watch RAM writes (CDSC + landing zones)
    def watch(uc, access, address, size, value, ud):
        for wa, name in WATCH.items():
            if wa <= address < wa + 0x18:
                e.watch_hits.append((e.ninstr, name, address, size, value, uc.reg_read(UC_ARM_REG_PC)))
                print('WATCH %-22s addr=%08x val=%08x sz=%d pc=%08x' %
                      (name, address, value, size, uc.reg_read(UC_ARM_REG_PC)), flush=True)
                break
    # hook only 0x2000F8C0..0x2000F8D0 and 0x20010E00..0x20011130 selectively would need
    # per-address hooks; unicorn allows range hooks -> use one range and filter
    uc = e.uc
    uc.hook_add(UC_HOOK_MEM_WRITE, watch, begin=0x2000F8C0, end=0x2000F8D0)
    uc.hook_add(UC_HOOK_MEM_WRITE, watch, begin=0x20010EC4, end=0x20010EE0)
    uc.hook_add(UC_HOOK_MEM_WRITE, watch, begin=0x20010FDE, end=0x20011100)

    frames_dir = a.frames
    names = sorted(os.listdir(frames_dir)) if os.path.isdir(frames_dir) else []
    frames = []
    for n in names:
        if n.endswith('.bin'):
            frames.append((n, open(os.path.join(frames_dir, n), 'rb').read()))

    print('frames to feed:', [(n, len(d)) for n, d in frames])

    # custom run loop (mirrors Emu.run with feed points)
    sp, reset = struct.unpack_from('<II', e.image, 0)
    uc.reg_write(UC_ARM_REG_SP, sp)
    e.msp_shadow = sp
    t0 = time.time()
    start = reset
    total = 0
    fed = 0
    err = None
    for i in range(a.slices):
        e.ninstr = total
        if frames and i == a.feed_at + fed * a.gap and fed < len(frames):
            n, d = frames[fed]
            e.feed(d, note=n)
            fed += 1
        try:
            uc.emu_start(start, 0, timeout=60_000_000, count=a.count)
        except UcError as ex2:
            pc = e.pc()
            if 0xFFFFFFF0 <= pc <= 0xFFFFFFFE:
                e.do_exception_return(pc | 1)
                start = e.pc() | 1
                continue
            err = ex2
            e.halt_reason = '%s at pc=%08x' % (ex2, pc)
            break
        total += a.count
        pc = e.pc()
        if 0xFFFFFFF0 <= pc <= 0xFFFFFFFE:
            e.do_exception_return(pc | 1)
            start = e.pc() | 1
            continue
        if e.pending_irqs and not e.in_irq:
            e.inject_irq()
            start = e.pc() | 1
            continue
        if e.in_irq and (uc.reg_read(UC_ARM_REG_XPSR) & 0x1FF) == 0:
            e.in_irq = False
        start = pc | 1
        if i % 10 == 9:
            print('slice %3d ninstr~%9d pc=%08x q=%d uartTX=%d irq=%d %.0fs' %
                  (i, total, pc, len(e.rxq), len(e.uart_tx[USART2]), len(e.irq_log), time.time()-t0), flush=True)

    print('\n=== RESULT ===')
    print('halt:', e.halt_reason)
    print('uart2 TX bytes:', e.uart_tx[USART2][:300].hex(' '))
    try:
        s = e.uart_tx[USART2].decode(errors='replace')
        print('uart2 TX text:', repr(s[:120]))
    except Exception:
        pass
    print('watch hits:')
    for h in e.watch_hits[:80]:
        print('  ', h)
    print('queue left:', len(e.rxq))
    # CDSC flag final value
    try:
        cdsc = uc.mem_read(0x2000F8C6, 1)[0]
        sub = uc.mem_read(0x2000F8CA, 1)[0]
        mode = struct.unpack('<I', uc.mem_read(0x2000F8C0, 4))[0]
        print('CDSC flag=%02x submode=%02x mode_word=%08x' % (cdsc, sub, mode))
    except Exception as ex2:
        print('cdsc read err', ex2)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'feed-result.txt')
    with open(out, 'w') as f:
        f.write(repr({'halt': e.halt_reason, 'tx': e.uart_tx[USART2].hex(),
                      'watch': e.watch_hits[:400], 'rxlog': e.uart_rx_log[:4000]}))
    print('saved', out)


if __name__ == '__main__':
    main()
