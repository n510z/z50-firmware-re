"""LINUXAPP (NKA application, src\\linuxapp.c) as compiled ARM code in Unicorn.

What runs here is the real machine code of the application, loaded the way the stock loader does it
(test_apps_s140.Machine: word relocations, zeroed bss, heap address). Everything around it is a fixture:
the stock file service, the T-Kernel calls (sus/rsm, tk_def_int), the keys, the overlay, the GIC, the boot
SRAM, the DDR. The second core is played by switching the register context of the same emulated CPU.

Checked by execution:
  * the three files go from the card to 0xA2000000 / 0xA8000000 / 0xA8100000 byte for byte, in <= 16 KiB
    pieces into a heap buffer, and every file is closed before anything else happens;
  * magic checks, CRC32 against the reference (built in, or A:\\LNXCRC.TXT), the quiet test of the DDR areas;
  * every failure before the point of no return returns an error code and changes nothing
    (no GIC write, no handler left in the kernel, interrupts on again, interface resumed, overlay restored);
  * core 1: the handler given to the kernel is ours (SGI 15 down to 10, TA_HLNG); it switches its own GIC
    interface off, cleans its L1 data cache by set/way (4 ways x 128 sets of the camera's CCSIDR = 512 lines),
    turns MMU/D-cache/I-cache off and lands in the SRAM wait loop with the register contract of the ROM loop;
  * core 0: GICC then GICD off, the same cache walk, TLB/I-cache/branch predictor invalidated,
    SCTLR.M/C/I cleared, r0 = 0, r1 = ~0, r2 = DTB, pc = zImage, CPSR = SVC with A/I/F masked, ARM state;
  * the order: no kernel call and no card write after the software interrupt;
  * the wait loop in SRAM is the one park_stub.py assembles and behaves like HWBOOT 0x127AC.

What Unicorn does NOT model, and how it is checked instead:

  | real thing | in Unicorn | checked here as | on the camera |
  |---|---|---|---|
  | data cache (32 KiB write-back L1, no L2) | none: loads and stores are memory | the trace of the set/way operations (512 lines, level 0) before SCTLR.C is cleared | DDR copies read back from memory before and after the stock cache calls; a wrong sequence kills the kernel at once |
  | MMU on, stock page table VA = PA | flat from the start | the stock table read from the image (out\\l1table_stock.txt: identity); the SCTLR value written | the MMU-off code only touches identity-mapped memory: a mistake is an abort in the first instructions |
  | GIC (distributor, CPU interfaces, SGI routing) | a register file with hooks | which register is written by which core, in what order | log line INTTBL15/INTTBL10, then the 1 s timeout path (HANDOFF-STEPS-RU.md) |
  | second core | the same CPU in a second register context | the whole path of the handler up to the loop | the marker 'PARK' in 0x04008FE0, then "CPU1: Booted secondary processor" in Linux |
  | boot SRAM | plain memory | read-back of the 64 bytes of the loop | its first access is the first risky step (camera freeze = battery) |
  | cache maintenance of the stock (cache_clean_inval / cache_inval) | no-op | called for the right addresses and sizes | the CRC of the DDR copies after the calls |
  | EX MCU, SD host, display controller, DMA engines | not present | they are not written at all (asserted) | the session in HANDOFF-STEPS-RU.md |

Run:  python -I -B test_linuxapp.py               (synthetic files)
      python -I -B test_linuxapp.py RealKit       (the files of out\\kit-r1 with their SNAKE.NKA; slow)
"""
import random
import struct
import sys
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [r'Z:\proshivka\emulator\emulator', r'Z:\proshivka\emulator\tools', str(HERE)]
import build_nka as nka                      # noqa: E402
import test_apps_s140 as fx                  # noqa: E402
import park_stub                             # noqa: E402
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB  # noqa: E402
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM  # noqa: E402
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R9, UC_ARM_REG_R12, UC_ARM_REG_PC,  # noqa: E402
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_CPSR)

ZIMAGE, DTB, INITRD = 0xa2000000, 0xa8000000, 0xa8100000
GIC, SRAM, PARK, MARK, MAIL_ENTRY, MAIL_FLAG = 0x04300000, 0x04008000, 0x04008c00, 0x04008fe0, 0x04008ff0, 0x04008ff8
LED = 0x02000200
ISR_STOP = 0x600fe000
REGS = [UC_ARM_REG_R0 + i for i in range(13)] + [UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR]
AT_PC = REGS.index(UC_ARM_REG_PC)
AT_CPSR = REGS.index(UC_ARM_REG_CPSR)
E_OBJ = 0xffffffd7
OK, ERR_API, ERR_OVERLAY, ERR_OPEN, ERR_READ, ERR_LONG, ERR_MAGIC, ERR_CRC, ERR_QUIET, ERR_SRAM, ERR_SGI, ERR_CORE0, \
    ERR_PARK, ERR_MEMORY, ERR_STOP, ERR_USER = 0, -1, -2, -3, -4, -5, -6, -7, -8, -9, -10, -11, -12, -13, -14, -100
NAMES = ('A:\\ZIMAGE', 'A:\\Z50.DTB', 'A:\\INITRD.GZ', 'A:\\LNXCRC.TXT')
LOG = 'A:\\LNXAPP.TXT'
SGIR, IPRIO, CPEND, GICD, GICC = 0x1f00, 0x1400, 0x1f20, 0x1000, 0x2000   # offsets from CBAR
CPSID_AIF = bytes(Ks(KS_ARCH_ARM, KS_MODE_ARM).asm('cpsid aif', 0)[0])   # the first word of both ARM sequences
SCTLR_STOCK = 0x00c5187d                                                  # HWPROBE-4 on the camera


def signed(v):
    return v - (1 << 32) if v >> 31 else v


def synthetic_files(seed=7):
    """Small files with the right magic. Sizes are not multiples of four on purpose (tail handling)."""
    r = random.Random(seed)
    z = bytearray(r.randbytes(0x8123))
    z[36:40] = bytes.fromhex('18286f01')                        # ARM zImage
    d = bytearray(r.randbytes(2281))
    d[0:4], d[4:8] = bytes.fromhex('d00dfeed'), struct.pack('>I', 2281)
    i = bytearray(r.randbytes(0x3011))
    i[0:2] = b'\x1f\x8b'                                        # gzip
    return {NAMES[0]: bytes(z), NAMES[1]: bytes(d), NAMES[2]: bytes(i)}


def build(files, reference=True, extra=()):
    """The NKA built from this linuxapp.c; the CRC values of `files` go in as the reference."""
    flags = list(extra)
    if reference:
        for n, k in enumerate(NAMES[:3]):
            flags += ['-DLZ_REF%d_CRC=0x%08xu' % (n, zlib.crc32(files[k]) & 0xffffffff), '-DLZ_REF%d_SIZE=%du' % (n, len(files[k]))]
    nka.APPS['linuxapp'] = ([HERE / 'linuxapp.c'], 'linuxapp_main', 'LINUXAPP', tuple(flags))
    return nka.build_app('linuxapp')[0]


def pressing(name):
    """Press and release a key at every wait of the key loop (33 ms): OK/MENU at the prompt or at an error screen."""
    state = {'down': False}

    def scenario(m, n):
        if m.waits and m.waits[-1] == 33:
            m.keys(*( [name] if not state['down'] else []))
            state['down'] = not state['down']
    return scenario


class Lz(fx.Machine):
    """One application run. opt: deliver (core 1 answers the SGI), mpidr, cbar, sram_ok, busy (SGIs the kernel
    refuses), tick ('run' = the counter advances slowly, 'jump' = it jumps: the park times out at once)."""

    def __init__(self, app, files=None, on_wait=None, **opt):
        super().__init__(app, files=files, on_wait=on_wait)
        u = self.u
        self.opt = dict(deliver=True, mpidr=0x80000f00, cbar=0, sram_ok=True, busy=(), tick='run')
        self.opt.update(opt)
        self.core, self.mmio, self.cp15, self.dccisw = 0, [], [], []
        self.defs, self.undefs, self.gic_reg = [], [], {}
        self.sgi, self.sgi_pc, self.parked, self.handler_done, self.sctlr_written = None, None, None, None, None
        self.delivered = False
        self.card, self.saves = {}, []
        self.image_len = struct.unpack_from(nka.HEADER, app)[3]
        # DDR with the three targets, up to the first page the fixture already owns (touch 0xC1817000)
        u.mem_map(0xa0000000, 0x21800000)
        u.mem_map(SRAM, 0x1000)
        u.mem_map(0xc2974000, 0x1000)                         # the kernel's handler table: only read for the log
        # tk_def_int 0x10036000 has no fixture service of its own (the loader never calls it): write the real
        # stock wrapper there, so the application's call reaches "svc #6" and interrupt() plays the kernel.
        ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)
        wrapper = bytes(ks.asm('push {r4}\n add r4, sp, #4\n push {lr}\n ldr ip, =0x80430200\n svc #6\n'
                              ' pop {lr}\n pop {r4}\n bx lr\n .ltorg\n', 0x10036000)[0])
        u.mem_write(0x10036000, wrapper)
        u.mmio_map(GIC, 0x3000, self.gic_rd, None, self.gic_wr, None)
        u.mmio_map(0x04282000, 0x1000, self.zero_rd, None, self.led_wr, None)
        if not self.opt['sram_ok']:
            u.hook_add(UC_HOOK_MEM_WRITE, self.sram_break, begin=SRAM, end=SRAM + 0xfff)
        self.install_cp15_hooks()

    # ---- fixtures of the hardware
    @staticmethod
    def zero_rd(uc, off, size, d):
        return 0

    def led_wr(self, uc, off, size, value, d):
        if off == 0x20:
            self.mmio.append((self.core, 'LED', value & 0xffffffff))

    def gic_rd(self, uc, off, size, d):
        return 1 if off == GICD else self.gic_reg.get(off, 0)

    def gic_wr(self, uc, off, size, value, d):
        if off == SGIR and self.sgi is not None:
            return                                             # the store is re-executed after the stop: count once
        self.mmio.append((self.core, off, value & 0xffffffff))
        self.gic_reg[off] = value & 0xffffffff
        if off == SGIR and self.core == 0 and not self.delivered and self.sgi is None:
            self.sgi, self.sgi_pc = value & 0xffffffff, uc.reg_read(UC_ARM_REG_PC)
            insn = next(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(bytes(uc.mem_read(self.sgi_pc & ~1, 4)), self.sgi_pc & ~1))
            self.sgi_insn, self.sgi_size = '%s %s' % (insn.mnemonic, insn.op_str), insn.size
            if self.opt['deliver']:
                uc.emu_stop()                                 # core 1 runs now, see run()

    def sram_break(self, uc, access, address, size, value, d):
        uc.mem_write(address & ~3, b'\xde\xad\xbe\xef')       # the loop does not stay in SRAM

    # ---- CP15: every mrc/mcr/mrrc of the application is caught at its own address
    @staticmethod
    def norm_reg(text):
        return ', '.join({'sb': 'r9', 'sl': 'r10', 'fp': 'r11', 'ip': 'r12'}.get(tok.strip(), tok.strip())
                         for tok in text.split(','))

    KINDS = {'mrc p15, 1, r0, c0, c0, 1': 'clidr', 'mrc p15, 1, r1, c0, c0, 0': 'ccsidr',
             'mcr p15, 2, r2, c0, c0, 0': 'csselr', 'mcr p15, 0, r9, c7, c14, 2': 'dccisw',
             'mcr p15, 0, r0, c8, c7, 0': 'tlbiall', 'mcr p15, 0, r0, c7, c5, 0': 'iciallu',
             'mcr p15, 0, r0, c7, c5, 6': 'bpiall', 'mrc p15, 0, r0, c1, c0, 0': 'sctlr_rd',
             'mcr p15, 0, r0, c1, c0, 0': 'sctlr_wr', 'mrc p15, 0, r0, c0, c0, 5': 'mpidr',
             'mrc p15, 4, r0, c15, c0, 0': 'cbar', 'mrrc p15, 0, r0, r1, c14': 'cntpct'}

    def install_cp15_hooks(self):
        u, md = self.u, Cs(CS_ARCH_ARM, CS_MODE_ARM)

        def one(w):
            return next(md.disasm(struct.pack('<I', w), 0), None)

        def is_cp15(i):
            return i is not None and i.mnemonic in ('mrc', 'mcr', 'mrrc', 'mcrr') and 'p15' in i.op_str

        image = bytes(u.mem_read(self.base, self.image_len))
        words = struct.unpack('<%dI' % (len(image) // 4), image)
        sites = []                                            # (address, kind)
        for n, w in enumerate(words):
            i = one(w)
            if struct.pack('<I', w) == CPSID_AIF:             # park_asm / handoff_asm: up to "ldr pc, =" or "bx"
                for k in range(n, min(n + 0x100, len(words))):
                    ins = one(words[k])
                    if ins is None:
                        break
                    sites.append((self.base + 4 * k, ins))
                    if (ins.mnemonic == 'ldr' and ins.op_str.startswith('pc,')) or ins.mnemonic == 'bx':
                        break
            elif n + 1 < len(words) and words[n + 1] == 0xe12fff1e and is_cp15(i):   # "mrc ...; bx lr" helpers
                sites.append((self.base + 4 * n, i))
        self.sites = []
        for address, ins in sites:
            key = self.norm_reg('%s %s' % (ins.mnemonic, ins.op_str)).replace('#', '')
            kind = self.KINDS.get(' '.join(key.split()))
            if kind:
                self.sites.append((address, kind))
                u.hook_add(UC_HOOK_CODE, self.cp15_hook, (kind, address), begin=address, end=address)

    def cp15_hook(self, uc, pc, size, ctx):
        kind, address = ctx
        self.cp15.append((self.core, kind))
        skip = True
        if kind == 'clidr':
            uc.reg_write(UC_ARM_REG_R0, 0x09200003)           # the camera: L1 I and D, no L2
        elif kind == 'ccsidr':
            uc.reg_write(UC_ARM_REG_R1, 0x700fe01a)           # the camera: 64 B lines, 4 ways, 128 sets
        elif kind == 'dccisw':
            v = uc.reg_read(UC_ARM_REG_R9)
            self.dccisw.append((self.core, v & 7, (v >> 30) & 3, (v >> 6) & 0x7f))
        elif kind in ('tlbiall', 'iciallu', 'bpiall'):
            skip = False                                      # Unicorn can do these itself
        elif kind == 'sctlr_rd':
            uc.reg_write(UC_ARM_REG_R0, SCTLR_STOCK)
        elif kind == 'sctlr_wr':
            self.sctlr_written = (self.core, uc.reg_read(UC_ARM_REG_R0))
        elif kind == 'mpidr':
            uc.reg_write(UC_ARM_REG_R0, self.opt['mpidr'])
        elif kind == 'cbar':
            uc.reg_write(UC_ARM_REG_R0, self.opt['cbar'])
        elif kind == 'cntpct':
            self.ticks = getattr(self, 'ticks', 0) + (0x1000 if self.opt['tick'] == 'run' else 0x4000000)
            uc.reg_write(UC_ARM_REG_R0, self.ticks & 0xffffffff)
            uc.reg_write(UC_ARM_REG_R1, self.ticks >> 32)
        if skip:
            uc.reg_write(UC_ARM_REG_PC, address + 4)

    # ---- T-Kernel and card fixtures
    def interrupt(self, u, number, _):
        code, r0, r1 = u.reg_read(UC_ARM_REG_R12), u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)
        if number == 2 and code == 0x80430200:                 # tk_def_int(dintno, pk_dint)
            if r1:
                attr, handler = struct.unpack('<2I', u.mem_read(r1, 8))
                self.defs.append((r0, attr, handler, len(self.mmio), len(self.waits)))
                u.reg_write(UC_ARM_REG_R0, E_OBJ if r0 in self.opt['busy'] else 0)
            else:
                self.undefs.append((r0, len(self.mmio), len(self.waits)))
                u.reg_write(UC_ARM_REG_R0, 0)
            # no PC change: Unicorn leaves PC past the svc, so the real wrapper restores r4 and returns
            return
        return super().interrupt(u, number, _)

    def service(self, u, address, size, name):
        r = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if name == 'open' and r[1] == 0x301:                   # the log file
            path = bytes(u.mem_read(struct.unpack('<I', bytes(u.mem_read(r[0], 4)))[0], 40)).split(b'\0')[0].decode()
            self.position[r[0]] = [path, 0]
            u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        elif name == 'write':
            path = next(p for p, _ in self.position.values())    # the fixture keeps no handles: one file is open
            self.card[path] = bytes(u.mem_read(r[1], r[2]))
            self.saves.append(self.card[path])
            u.mem_write(r[3], struct.pack('<I', r[2]))
            u.reg_write(UC_ARM_REG_R0, fx.FILE_OK)
        else:
            return super().service(u, address, size, name)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    # ---- the run
    def run_core1(self):
        """The other core takes the software interrupt: the kernel handler, then the wait loop."""
        u = self.u
        saved = [u.reg_read(r) for r in REGS]
        self.core = 1
        u.reg_write(UC_ARM_REG_CPSR, 0x1d3)                   # TA_HLNG: SVC, A/I/F masked, Thumb
        u.reg_write(UC_ARM_REG_SP, fx.STACK + 0x80000)
        u.reg_write(UC_ARM_REG_LR, ISR_STOP | 1)

        def at_park(uc, pc, size, d):
            self.parked = [uc.reg_read(r) for r in REGS]
            uc.emu_stop()
        hook = u.hook_add(UC_HOOK_CODE, at_park, begin=PARK, end=PARK)
        u.emu_start(self.defs[-1][2], ISR_STOP)
        u.hook_del(hook)
        if self.parked is None:
            pc = u.reg_read(UC_ARM_REG_PC)
            self.handler_done = 'returned' if pc == ISR_STOP else 'stuck at %#x' % pc
        self.core = 0
        for r, v in zip(REGS, saved):
            u.reg_write(r, v)

    def run(self):
        u = self.u
        u.reg_write(UC_ARM_REG_R0, fx.API)
        u.reg_write(UC_ARM_REG_R1, 0)
        u.reg_write(UC_ARM_REG_R0 + 2, 0)
        u.reg_write(UC_ARM_REG_SP, fx.STACK + 0xf0000)
        u.reg_write(UC_ARM_REG_LR, fx.STOP | 1)
        u.emu_start(self.entry, ZIMAGE)
        pc = u.reg_read(UC_ARM_REG_PC)
        if self.sgi is not None and pc not in (ZIMAGE, fx.STOP):   # stopped at the SGI write
            self.delivered = True
            self.run_core1()
            u.emu_start(self.sgi_pc + self.sgi_size | 1, ZIMAGE)     # on past the store
        self.final = [u.reg_read(r) for r in REGS]
        self.entered = self.final[AT_PC] == ZIMAGE
        return None if self.entered else signed(self.final[0])

    # ---- helpers for the checks
    def writes(self, core):
        return [x for x in self.mmio if x[0] == core]

    def trace(self, core):
        return [k for c, k in self.cp15 if c == core]

    def untouched(self):
        self.assertEqual(self.mmio, [], 'a hardware register was written')
        self.assertEqual(self.defs, [], 'a handler was given to the kernel')
        self.assertEqual(self.cp15, [], 'a cache or MMU operation')
        self.assertFalse(bytes(self.u.mem_read(SRAM, 0x1000)).strip(b'\0'), 'SRAM was written')


WALK = ['clidr', 'csselr', 'ccsidr'] + ['dccisw'] * 512 + ['tlbiall', 'iciallu', 'bpiall', 'sctlr_rd', 'sctlr_wr']


class Linuxapp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = synthetic_files()
        cls.app = build(cls.files)

    def test_load_check_and_enter_linux(self):
        m = Lz(self.app, self.files, pressing('ok'))
        m.run()
        self.assertTrue(m.entered, 'no jump to the zImage: pc %#x, handler %s' % (m.final[AT_PC], m.handler_done))
        for k, at in enumerate((ZIMAGE, DTB, INITRD)):          # byte for byte, all closed, heap released
            self.assertEqual(bytes(m.u.mem_read(at, len(self.files[NAMES[k]]))), self.files[NAMES[k]], NAMES[k])
        self.assertFalse(m.position, 'a file stayed open')
        # the read buffer is freed; the image block belongs to the loader (freed after main returns, and we
        # never return), and z50_osd_save's copy of the overlay is freed only by z50_osd_restore
        self.assertEqual([k for k, v in m.live.items() if v == 16384], [], 'the 16 KiB read buffer was not freed')
        self.assertIn(m.base, m.live)
        self.assertEqual(len(m.live), 2, m.live)
        # the rule of Documentation/arm/Booting, "Calling the kernel image"
        self.assertEqual((m.final[0], m.final[1], m.final[2], m.final[AT_PC]), (0, 0xffffffff, DTB, ZIMAGE))
        cpsr = m.final[AT_CPSR]
        self.assertEqual((cpsr & 0x1f, cpsr & 0x1c0, cpsr & 0x20), (0x13, 0x1c0, 0),
                         'CPSR: SVC mode, A/I/F masked, ARM state (flags are don''t-care)')
        # core 1 first: one CBAR read for its own GIC interface, then the whole MMU-off walk
        self.assertIsNotNone(m.parked, 'core 1 did not reach the wait loop: %s' % m.handler_done)
        self.assertEqual(m.writes(1), [(1, GICC, 0)], 'core 1 switches off its own GIC interface and nothing more')
        self.assertEqual(m.trace(1), ['cbar'] + WALK, 'order of the CP15 operations on core 1')
        self.assertEqual(m.parked[AT_CPSR], 0x1d3)
        # then core 0
        self.assertEqual(m.writes(0), [(0, IPRIO + 15, 0x80), (0, SGIR, 0x0100000f), (0, 'LED', LED),
                                      (0, GICC, 0), (0, GICD, 0)])
        t0 = m.trace(0)
        self.assertEqual(t0[-len(WALK):], WALK, 'core 0 ends with the MMU-off walk')
        self.assertTrue(set(t0[:-len(WALK)]) <= {'cbar', 'mpidr', 'sctlr_rd', 'clidr', 'cntpct'},
                        'before the walk core 0 only reads registers: %s' % t0[:-len(WALK)])
        self.assertEqual(m.sctlr_written, (0, SCTLR_STOCK & ~0x1005))
        # the handler and the software interrupt
        self.assertEqual([(d[0], d[1], d[3]) for d in m.defs], [(15, 1, 0)], 'SGI 15, TA_HLNG, before any register')
        self.assertTrue(m.base <= m.defs[0][2] < m.base + m.image_len and m.defs[0][2] & 1, 'our Thumb handler')
        self.assertEqual([d[4] for d in m.defs], [len(m.waits)], 'no wait after the handler is defined')
        self.assertEqual(m.undefs, [])
        # the wait loop and the mailbox as Linux r48 finds them
        self.assertEqual(bytes(m.u.mem_read(PARK, 64)), park_stub.build())
        self.assertEqual(struct.unpack('<I', m.u.mem_read(MARK, 4))[0], 0x5041524b)
        self.assertEqual(struct.unpack('<2I', m.u.mem_read(MAIL_ENTRY, 8)), (0, 0), 'mailbox cleared first')
        # every line of the L1 data cache of each core, level 0
        for core in (0, 1):
            lines = {(w, s) for c, _, w, s in m.dccisw if c == core}
            self.assertEqual((len(lines), {l for c, l, _, _ in m.dccisw if c == core}), (512, {0}))
        self.assertEqual(len(m.dccisw), 1024)
        # the last card write announces the hand-off; nothing of the stock comes after the SGI
        self.assertIn(b'HANDOFF: CORE 1 PARK, THEN LINUX', m.saves[-1])
        self.assertEqual([(k, t) for k, t, _ in m.svc], [('sus', m.ids[t]) for t in fx.UI], 'interface stopped, never resumed')

    def test_menu_at_the_prompt_is_a_plain_exit(self):
        m = Lz(self.app, self.files, pressing('menu'))
        self.assertEqual(m.run(), ERR_USER)
        self.assertFalse(m.entered)
        self.assertEqual(m.mmio, [])
        self.assertEqual(m.defs, [])
        self.assertEqual([(k, t) for k, t, _ in m.svc], [('sus', m.ids[t]) for t in fx.UI] + [('rsm', m.ids[t]) for t in reversed(fx.UI)])
        self.assertEqual(m.osd(), m.camera_picture)
        self.assertFalse(m.position)
        self.assertEqual(m.final[AT_PC], fx.STOP)

    def check_refused(self, m, code):
        self.assertEqual(m.run(), code)
        self.assertFalse(m.entered)
        m.untouched()
        self.assertEqual(m.svc, [], 'the interface was stopped although nothing can be booted')
        self.assertEqual(m.final[AT_PC], fx.STOP)
        self.assertFalse(m.position)

    def test_crc_mismatch_changes_nothing(self):
        files = dict(self.files)
        bad = bytearray(files[NAMES[0]])
        bad[100] ^= 0x5a
        files[NAMES[0]] = bytes(bad)
        self.check_refused(Lz(self.app, files, pressing('ok')), ERR_CRC)

    def test_bad_magic_changes_nothing(self):
        files = dict(self.files)
        bad = bytearray(files[NAMES[2]])
        bad[1] = 0
        files[NAMES[2]] = bytes(bad)
        self.check_refused(Lz(self.app, files, pressing('ok')), ERR_MAGIC)

    def test_missing_file_changes_nothing(self):
        files = {k: v for k, v in self.files.items() if k != NAMES[1]}
        self.check_refused(Lz(self.app, files, pressing('ok')), ERR_OPEN)

    def test_file_too_long_changes_nothing(self):
        files = dict(self.files)
        files[NAMES[1]] = files[NAMES[1]] + bytes(0x80000)
        self.check_refused(Lz(self.app, files, pressing('ok')), ERR_LONG)

    def test_area_in_use_stops_before_the_point_of_no_return(self):
        m = Lz(self.app, self.files, pressing('ok'))
        state = {'n': 0}

        def scenario(mm, n):
            pressing('ok')(mm)
            if mm.waits and mm.waits[-1] == 300 and not state['n']:
                state['n'] += 1                              # the second 300 ms pause: the quiet test of ZIMAGE
                mm.u.mem_write(ZIMAGE + 40, b'\x00\x00\x00\x00')
        m.on_wait = scenario
        self.assertEqual(m.run(), ERR_QUIET)
        self.assertFalse(m.entered)
        m.untouched()
        self.assertEqual(m.svc, [])

    def test_sidecar_sums_file_replaces_the_built_in_reference(self):
        other = {}
        for k in NAMES[:3]:
            v = bytearray(self.files[k])
            v[200] ^= 1
            other[k] = bytes(v)
        text = ' '.join('%08X %d' % (zlib.crc32(v) & 0xffffffff, len(v)) for v in (other[NAMES[0]], other[NAMES[1]], other[NAMES[2]]))
        m = Lz(self.app, {**other, NAMES[3]: text.encode()}, pressing('ok'))
        m.run()
        self.assertTrue(m.entered)
        self.assertEqual(bytes(m.u.mem_read(DTB, 2281)), other[NAMES[1]])

    def test_without_any_reference_the_crc_is_only_shown(self):
        app = build(self.files, reference=False)
        files = dict(self.files)
        files[NAMES[2]] = files[NAMES[2]] + b'\0'              # another length than when nothing was built in
        m = Lz(app, files, pressing('ok'))
        m.run()
        self.assertTrue(m.entered)

    # ---------------------------------------------------------------- core 1
    def test_park_timeout_gives_the_core_back(self):
        m = Lz(self.app, self.files, pressing('ok'), deliver=False, tick='jump')
        self.assertEqual(m.run(), ERR_PARK)
        self.assertFalse(m.entered)
        self.assertEqual(m.writes(0), [(0, IPRIO + 15, 0x80), (0, SGIR, 0x0100000f), (0, CPEND + 12, 0x01000000), (0, IPRIO + 15, 0)])
        self.assertEqual(m.cp15, [], 'no cache or MMU operation without a parked core')
        self.assertEqual([d[0] for d in m.defs], [15])
        self.assertEqual(m.undefs, [(15, 4, len(m.waits))], 'the handler is removed at the end')
        self.assertEqual(m.final[AT_CPSR] & 0x1c0, 0, 'interrupts left off on the way back')
        self.assertEqual(m.svc[-1][0], 'rsm', 'the interface is resumed')
        self.assertEqual(m.osd(), m.camera_picture)
        self.assertIn(b'HANDOFF: CORE 1 PARK, THEN LINUX', m.saves[-1])

    def test_a_handler_that_starts_after_the_task_gave_up_just_returns(self):
        m = Lz(self.app, self.files, pressing('ok'), deliver=False, tick='jump')
        m.run()
        m.run_core1()                                        # the interrupt arrives late
        self.assertEqual(m.handler_done, 'returned')
        self.assertIsNone(m.parked)
        self.assertEqual(m.writes(1), [])
        self.assertEqual(m.trace(1), [])

    def test_not_on_core0_is_refused_before_the_sgi(self):
        m = Lz(self.app, self.files, pressing('ok'), mpidr=0x80000f01)
        self.assertEqual(m.run(), ERR_CORE0)
        self.assertEqual(m.writes(0), [])
        self.assertEqual(m.undefs, [(15, 0, len(m.waits))])
        self.assertEqual(m.final[AT_CPSR] & 0x1c0, 0)

    def test_sram_not_retained_never_reaches_the_kernel(self):
        m = Lz(self.app, self.files, pressing('ok'), sram_ok=False)
        self.assertEqual(m.run(), ERR_SRAM)
        self.assertEqual((m.defs, m.mmio, m.cp15), ([], [], []))
        self.assertEqual(m.svc[-1][0], 'rsm')

    def test_no_free_sgi(self):
        m = Lz(self.app, self.files, pressing('ok'), busy=(10, 11, 12, 13, 14, 15))
        self.assertEqual(m.run(), ERR_SGI)
        self.assertEqual([d[0] for d in m.defs], [15, 14, 13, 12, 11, 10], 'from 15 down to 10')
        self.assertEqual(m.mmio, [])

    def test_busy_sgi_15_falls_back_to_14(self):
        m = Lz(self.app, self.files, pressing('ok'), busy=(15,))
        m.run()
        self.assertTrue(m.entered)
        self.assertEqual([d[0] for d in m.defs], [15, 14])
        self.assertIn((0, SGIR, 0x0100000e), m.writes(0))

    def test_cbar_is_used_when_the_cpu_reports_one(self):
        m = Lz(self.app, self.files, pressing('ok'), cbar=0x04300000)
        m.run()
        self.assertTrue(m.entered)
        self.assertEqual(m.writes(1), [(1, GICC, 0)])

    def test_wait_loop_is_the_rom_loop(self):
        """The loop as the application left it in SRAM, run alone: wait for 0xBABEBABE in 0x04008FF8, clear it,
        r0 = entry from 0x04008FF0, branch. The registers are those HWBOOT 0x127AC leaves."""
        m = Lz(self.app, self.files, pressing('ok'))
        m.run()
        self.assertTrue(m.entered)
        u = m.u
        entry = SRAM + 0xe00                                    # a sentinel inside the mapped SRAM
        u.mem_write(MAIL_ENTRY, struct.pack('<I', entry))
        u.emu_start(PARK, entry, count=400)
        self.assertTrue(PARK <= u.reg_read(UC_ARM_REG_PC) < PARK + 0x30, 'the loop must wait while the flag is not set')
        u.mem_write(MAIL_FLAG, struct.pack('<I', 0xbabebabe))
        u.emu_start(PARK, entry, count=400)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), entry)
        self.assertEqual((u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2)),
                         (entry, MAIL_ENTRY, 0xbabebabe))
        self.assertEqual(struct.unpack('<I', u.mem_read(MAIL_FLAG, 4))[0], 0, 'the flag is cleared, as the ROM does')


class RealKit(unittest.TestCase):
    """The files of out\\kit-r1 with the SNAKE.NKA built for them. Slow: 2.5 MiB byte-wise under emulation."""

    @classmethod
    def setUpClass(cls):
        kit = HERE.parent / 'out' / 'kit-r1'
        cls.app = (kit / 'SNAKE.NKA').read_bytes()
        cls.files = {NAMES[0]: (kit / 'ZIMAGE').read_bytes(), NAMES[1]: (kit / 'Z50.DTB').read_bytes(),
                     NAMES[2]: (kit / 'INITRD.GZ').read_bytes()}

    def test_real_kit_enters_linux(self):
        m = Lz(self.app, self.files, pressing('ok'))
        m.run()
        self.assertTrue(m.entered, 'pc %#x, handler %s' % (m.final[AT_PC], m.handler_done))
        for k, at in enumerate((ZIMAGE, DTB, INITRD)):
            self.assertEqual(bytes(m.u.mem_read(at, len(self.files[NAMES[k]]))), self.files[NAMES[k]])
        self.assertIsNotNone(m.parked)
        self.assertEqual(bytes(m.u.mem_read(PARK, 64)), park_stub.build())
        self.assertEqual((m.final[0], m.final[1], m.final[2]), (0, 0xffffffff, DTB))
        self.assertEqual(m.final[AT_CPSR], 0x1d3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
