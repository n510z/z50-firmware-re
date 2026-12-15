#!/usr/bin/env python3
# Emulate Nikon Z50 EX-MCU firmware ex1630_021000.bi (STM32F407-class Cortex-M4F) on Unicorn.
# Goal: boot far enough to populate RTOS RAM, trace GPIO pin writes, dump RAM.
import sys, os, time, json, struct, argparse
from unicorn import *
from unicorn.arm_const import *

FW = r'Z:/proshivka/emulator/firmware/extracted/ex1630_021000.bi'
OUT = os.path.dirname(os.path.abspath(__file__))

GPIO_BASE = 0x40020000
RCC_BASE  = 0x40023800
FLASHIF   = 0x40023C00
USART2    = 0x40004400
USART1    = 0x40011000
USART6    = 0x40011400
RTC_BASE  = 0x40002800
PWR_BASE  = 0x40007000
EXTI_BASE = 0x40013C00

AHB1 = {0:'TIM2',1:'TIM3',2:'TIM4',3:'TIM5',4:'TIM6',5:'TIM7',6:'TIM12',7:'TIM13',8:'TIM14',9:'WWDG',
        12:'CRC',16:'DMA1?',21:'DMA1',22:'DMA2',25:'ETHMAC?',26:'ETH',28:'OTGHS?',
        0:'GPIOA',1:'GPIOB',2:'GPIOC',3:'GPIOD',4:'GPIOE',5:'GPIOF',6:'GPIOG',7:'GPIOH',8:'GPIOI'}
GPIOBITS={0:'GPIOA',1:'GPIOB',2:'GPIOC',3:'GPIOD',4:'GPIOE',5:'GPIOF',6:'GPIOG',7:'GPIOH',8:'GPIOI'}
TIMBITS={0:'TIM2',1:'TIM3',2:'TIM4',3:'TIM5',4:'TIM6',5:'TIM7',6:'TIM12',7:'TIM13',8:'TIM14'}
APB1 = {**TIMBITS,9:'reserved9',11:'WWDG',14:'SPI2',15:'SPI3',17:'USART2',18:'USART3',19:'UART4',20:'UART5',
        21:'I2C1',22:'I2C2',23:'I2C3',25:'CAN1',26:'CAN2',28:'PWR',29:'DAC',30:'UART7',31:'UART8'}
APB2 = {0:'TIM1',1:'TIM8',4:'USART1',5:'USART6',8:'ADC1',9:'ADC2',10:'ADC3',11:'SDIO',12:'SPI1',13:'SPI4',
        14:'SYSCFG',16:'TIM9',17:'TIM10',18:'TIM11'}

class Emu:
    def __init__(self, trace_gpio=True, verbose=False):
        self.regs = {}           # peripheral/ppb stored values (word-aligned)
        self.cycc = 0            # fake DWT cycle counter
        self.gpio_trace = []     # (ninstr, pc, text)
        self.w14 = []            # writes into 0x20014xxx
        self.dd20 = []           # first writes into pin descriptor table region
        self.uart_tx = {USART2: bytearray(), USART1: bytearray(), USART6: bytearray()}
        self.uart_log = []
        self.call_log = []
        self.icnr_writes = []
        self.unmapped = []
        self.blocks = {}         # pc -> count (block coverage)
        self.ring = []           # last basic-block PCs
        self.ninstr = 0
        self.slice_hook = None
        self.halt_reason = None
        self.last_invalid = None
        self.verbose = verbose
        self.trace_gpio = trace_gpio
        self.gpio_counts = {}
        self.pending_irqs = []      # FIFO of pended IRQ numbers
        self.in_irq = False
        self.irq_log = []
        self.psp_shadow = 0
        self.msp_shadow = 0
        self.kernel_started = False

        uc = Uc(UC_ARCH_ARM, UC_MODE_MCLASS)
        uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        self.uc = uc

        fw = open(FW,'rb').read()
        self.image = fw[:0x80000]           # strip 2-byte CRC trailer
        assert len(self.image)==0x80000
        uc.mem_map(0x08000000, 0x80000)
        uc.mem_write(0x08000000, self.image)
        uc.mem_map(0x20000000, 0x40000)     # 256K SRAM
        uc.mem_map(0x10000000, 0x10000)     # CCM
        uc.mem_map(0x1FFF0000, 0x8000)      # system memory + OTP
        uc.mem_write(0x1FFF0000, b'\xff'*0x8000)
        uc.mem_map(0x1FFFC000, 0x1000)      # option bytes (RDP default unprotected)
        uc.mem_write(0x1FFFC000, b'\xaa\x55' + b'\xff'*0x1e)
        # MMIO: whole peripheral block + PPB + vendor-custom block @0x42470000
        uc.mmio_map(0x40000000, 0x1000000, self.periph_read, self, self.periph_write, self)
        uc.mmio_map(0x42470000, 0x10000, self.custom_read, self, self.custom_write, self)
        uc.mmio_map(0xE0000000, 0x100000, self.ppb_read, self, self.ppb_write, self)

        # hooks
        uc.hook_add(UC_HOOK_MEM_INVALID, self.hook_invalid)
        uc.hook_add(UC_HOOK_MEM_WRITE, self.hook_w14, begin=0x20014000, end=0x20014FFF)
        uc.hook_add(UC_HOOK_MEM_WRITE, self.hook_dd20, begin=0x2000DD20, end=0x2000E440)
        uc.hook_add(UC_HOOK_BLOCK, self.hook_block, begin=0x08000000, end=0x08080000)
        uc.hook_add(UC_HOOK_BLOCK, self.hook_block, begin=0x2003C000, end=0x2003F000)
        for lo, hi, name in [(0x080377B0,0x080377B8,'gpio_write_helper'),
                             (0x0802E0D8,0x0802E0F0,'poweron_0802e0dc'),
                             (0x0802E1CC,0x0802E1F0,'poweroff_0802e1d0'),
                             (0x0803ABFC,0x0803AC10,'wrapper_0803ac00'),
                             (0x0802CB2C,0x0802CB40,'PowMgCyc'),
                             (0x08032304,0x08032320,'SwMngCyc'),
                             (0x08037EB0,0x08037EC0,'wfi_loop'),
                             (0x2003D08C,0x2003D09C,'ram_app_entry')]:
            uc.hook_add(UC_HOOK_CODE, self.mk_call_hook(name), begin=lo, end=hi)
        self.msr_hooks = {}          # addr -> (rn, sysm)
        self.install_msr_hooks()

    # ---------- MMIO: vendor-custom block @ 0x42470000 (clone PLL/clock manager) ----------
    def custom_read(self, uc, off, size, ud):
        a = 0x42470000 + off
        if a == 0x4247006C:      # status bit1 mirrors enable written at +0xE80
            return ((self.regs.get(0x42470E80, 0) & 1) << 1)
        return self.ld(a, size)

    def custom_write(self, uc, off, size, val, ud):
        a = 0x42470000 + off
        if len(self.gpio_trace) < 200000 and (a & 0xFF) in (0x00, 0x60, 0xE80):
            self.note_gpio('CUSTOM 0x4247%04x <- %08x' % (a & 0xFFFF, val))
        if a == 0x42470060 and (val & 1):
            # enabling this block powers/locks the main PLL: reflect in RCC_CR
            self.regs[0x40023800] = self.regs.get(0x40023800, 0) | 0x03000000
        self.st(a, size, val)

        # hooks
        uc.hook_add(UC_HOOK_MEM_INVALID, self.hook_invalid)

    # ---------- guest MSR/MRS emulation (unicorn drops guest MSR; banks don't alias live SP) ----------
    SYSM_REGS = {0x08:'MSP', 0x09:'PSP', 0x10:'PRIMASK', 0x11:'BASEPRI', 0x12:'BASEPRI', 0x14:'CONTROL'}
    REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
            UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
            UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_R13,
            UC_ARM_REG_R14, UC_ARM_REG_R15]

    def scan_msrs(self):
        found = {}
        regions = [(0x08000000, self.image)]
        try:
            regions.append((0x2003C000, bytes(self.uc.mem_read(0x2003C000, 0x4000))))
        except UcError:
            pass
        for base, blob in regions:
            for off in range(0, len(blob) - 4, 2):
                hw1 = blob[off] | (blob[off+1] << 8)
                hw2 = blob[off+2] | (blob[off+3] << 8)
                if 0xF380 <= hw1 <= 0xF38F and (hw2 & 0xFF00) == 0x8800:
                    sysm = hw2 & 0xFF
                    if sysm in self.SYSM_REGS:
                        found[base + off] = ('MSR', hw1 & 0xF, sysm)
                elif hw1 == 0xF3EF and (hw2 & 0xFF00) >= 0x8000:
                    rd = (hw2 >> 8) & 0xF
                    sysm = hw2 & 0xFF
                    if sysm in (0x08, 0x09):     # mrs rd, msp/psp
                        found[base + off] = ('MRS', rd, sysm)
        return found

    def install_msr_hooks(self):
        new = 0
        for addr, (kind, rn, sysm) in self.scan_msrs().items():
            if addr in self.msr_hooks:
                continue
            self.msr_hooks[addr] = (kind, rn, sysm)
            self.uc.hook_add(UC_HOOK_CODE, self.mk_msr_hook(kind, rn, sysm), begin=addr, end=addr)
            # unicorn's banked SP storage is broken (guest MSR dropped; banks cleared when
            # SPSEL=1) — replace the instruction with 2 NOPs; the hook performs the effect.
            self.uc.mem_write(addr, b'\x00\xbf\x00\xbf')   # nop; nop
            new += 1
        if new:
            self.uc.ctl_flush_tb()

    def cur_spsel(self):
        return self.uc.reg_read(UC_ARM_REG_CONTROL) & 1

    def mk_msr_hook(self, kind, rn, sysm):
        def h(uc, address, size, ud):
            if address == 0x080202BC:      # 'msreq control,r3' inside IT block: honor Z flag
                if not ((uc.reg_read(UC_ARM_REG_XPSR) >> 30) & 1):
                    return
            if kind == 'MRS':
                # mrs rd, psp/msp — return the bank value, with live-SP aliasing
                if sysm == 0x09:
                    val = uc.reg_read(UC_ARM_REG_SP) if (not self.in_irq and self.cur_spsel()) else self.psp_shadow
                else:
                    val = uc.reg_read(UC_ARM_REG_SP) if (self.in_irq or not self.cur_spsel()) else self.msp_shadow
                uc.reg_write(self.REGS[rn], val)
                return
            val = uc.reg_read(self.REGS[rn]) & 0xFFFFFFFF
            if sysm == 0x08:
                self.msp_shadow = val
                uc.reg_write(UC_ARM_REG_MSP, val)
                if self.in_irq or self.cur_spsel() == 0:
                    uc.reg_write(UC_ARM_REG_SP, val)
            elif sysm == 0x09:
                self.psp_shadow = val
                uc.reg_write(UC_ARM_REG_PSP, val)
                if not self.in_irq and self.cur_spsel() == 1:
                    uc.reg_write(UC_ARM_REG_SP, val)
            elif sysm == 0x10:
                uc.reg_write(UC_ARM_REG_PRIMASK, val & 1)
            elif sysm == 0x11:
                uc.reg_write(UC_ARM_REG_BASEPRI, val & 0xFF)
            elif sysm == 0x12:
                cur = uc.reg_read(UC_ARM_REG_BASEPRI) & 0xFF
                new = val & 0xFF
                uc.reg_write(UC_ARM_REG_BASEPRI, new if (new != 0 and (cur == 0 or new < cur)) else cur)
            elif sysm == 0x14:
                ctrl = uc.reg_read(UC_ARM_REG_CONTROL) & ~0x7
                uc.reg_write(UC_ARM_REG_CONTROL, ctrl | (val & 0x7))   # clears banks; restore:
                uc.reg_write(UC_ARM_REG_PSP, self.psp_shadow)
                uc.reg_write(UC_ARM_REG_MSP, self.msp_shadow)
                if (val & 1) and not self.in_irq:
                    uc.reg_write(UC_ARM_REG_SP, self.psp_shadow)
                else:
                    uc.reg_write(UC_ARM_REG_SP, self.msp_shadow)
        return h

    # ---------- helpers ----------
    def st(self, addr, size, val):
        w = addr & ~3; sh = (addr & 3) * 8
        m = ((1 << (size*8)) - 1) << sh
        self.regs[w] = (self.regs.get(w, 0) & ~m) | ((val << sh) & m)

    def ld(self, addr, size):
        w = addr & ~3; sh = (addr & 3) * 8
        return (self.regs.get(w, 0) >> sh) & ((1 << (size*8)) - 1)

    def pc(self):
        return self.uc.reg_read(UC_ARM_REG_PC) & ~1

    def note_gpio(self, text):
        if self.trace_gpio:
            if len(self.gpio_trace) < 200000:
                self.gpio_trace.append((self.ninstr, self.pc(), text))

    # ---------- MMIO: peripheral space ----------
    def periph_read(self, uc, off, size, ud):
        a = 0x40000000 + off
        v = self.ld(a, size)
        if RCC_BASE <= a < RCC_BASE + 0x400:
            r = a - RCC_BASE
            if r == 0x00:    # CR: ready bits track their enable bits
                v = (v & ~0x0A020002) | 0x3          # HSIRDY/HSION always
                if v & (1 << 16): v |= (1 << 17)     # HSERDY <- HSEON
                if v & (1 << 24): v |= (1 << 25)     # PLLRDY <- PLLON
                if v & (1 << 26): v |= (1 << 27)     # PLLI2SRDY <- PLLI2SON
            elif r == 0x08: v = (v & ~0xC) | ((v & 3) << 2)  # SWS follows SW
            elif r == 0x70: v |= ((v & 1) << 1)      # LSERDY follows LSEON
            elif r == 0x74: v |= ((v & 1) << 1)      # LSIRDY follows LSION
        elif FLASHIF <= a < FLASHIF + 0x400:
            if (a - FLASHIF) == 0x0C: v = 0          # FLASH_SR: never busy
        elif a & ~0x3FF in (USART2 & ~0x3FF, USART1 & ~0x3FF, USART6 & ~0x3FF):
            r = a & 0x3FF
            if r == 0x00: v = 0xC0 | (self.ld(a, size) & 0x2F)  # TXE|TC ready, RXNE/IDLE clear
            elif r == 0x04: v = 0                    # DR: no RX data (SoC dead)
        elif GPIO_BASE <= a < GPIO_BASE + 0x2000:
            r = a & 0x3FF
            if r == 0x10: v = 0xFFFF                 # IDR: all lines high (idle)
        elif RTC_BASE <= a < RTC_BASE + 0x400:
            r = a - RTC_BASE
            if r == 0x0C: v |= 0x0024                # ISR: WUTWF|RSF set, INITF clear
        elif EXTI_BASE <= a < EXTI_BASE + 0x400:
            r = a - EXTI_BASE
            if r == 0x14: v = 0                      # PR: nothing pending
        return v

    def periph_write(self, uc, off, size, val, ud):
        a = 0x40000000 + off
        pc = self.pc()
        if GPIO_BASE <= a < GPIO_BASE + 0x2000:
            port = chr(ord('A') + (a - GPIO_BASE)//0x400)
            r = a & 0x3FF
            if r == 0x18:  # BSRR
                s = val & 0xFFFF; rs = (val >> 16) & 0xFFFF
                self.note_gpio('GPIO%s BSRR set=%04x reset=%04x' % (port, s, rs))
            elif r == 0x14:  # ODR
                self.note_gpio('GPIO%s ODR  =%04x' % (port, val & 0xFFFF))
            elif r == 0x00 and size == 4:  # MODER (pin config logging, low volume)
                self.gpio_counts[a] = self.gpio_counts.get(a, 0) + 1
                if self.gpio_counts[a] <= 2 or self.verbose:
                    self.note_gpio('GPIO%s MODER=%08x' % (port, val))
            elif r in (0x20, 0x24) and self.verbose:  # AFRL/AFRH
                self.note_gpio('GPIO%s AFR%s=%08x' % (port, 'L' if r==0x20 else 'H', val))
        elif RCC_BASE <= a < RCC_BASE + 0x400:
            r = a - RCC_BASE
            tbl = {0x30: (GPIOBITS|TIMBITS, 'AHB1ENR'), 0x40: (APB1, 'APB1ENR'), 0x44: (APB2, 'APB2ENR'), 0x70: ({}, 'BDCR')}
            if r in tbl and size == 4:
                bits, nm = tbl[r]
                on = [bits.get(i, 'bit%d' % i) for i in range(32) if (val >> i) & 1]
                self.note_gpio('RCC_%s <- %08x  EN:[%s]' % (nm, val, ', '.join(on)))
            elif r == 0x00:
                self.note_gpio('RCC_CR    <- %08x' % val)
            elif self.verbose:
                self.note_gpio('RCC+%03x  <- %08x' % (r, val))
        elif a & ~0x3FF in (USART2 & ~0x3FF, USART1 & ~0x3FF, USART6 & ~0x3FF):
            base = a & ~0x3FF
            nm = {USART2:'USART2',USART1:'USART1',USART6:'USART6'}[base]
            r = a & 0x3FF
            if r == 0x04:
                self.uart_tx[base] += bytes([val & 0xFF])
                if len(self.uart_log) < 20000:
                    self.uart_log.append((self.ninstr, pc, nm, val & 0xFF))
            elif r == 0x0C and self.verbose:
                self.note_gpio('%s CR1 <- %08x' % (nm, val))
        elif FLASHIF <= a < FLASHIF + 0x400 and (a - FLASHIF) in (0x04, 0x08):
            self.note_gpio('FLASHIF KEYR write %08x (unlock attempt) pc=%08x' % (val, pc))
        elif RTC_BASE <= a < RTC_BASE + 0x400 and (a - RTC_BASE) == 0x24:
            if val in (0x53, 0xFF) and len(self.icnr_writes) < 200:
                self.icnr_writes.append((self.ninstr, 'RTC_WPR key %02x' % val))
        self.st(a, size, val)

    # ---------- MMIO: PPB (NVIC/SysTick/scs) ----------
    def ppb_read(self, uc, off, size, ud):
        a = 0xE0000000 + off
        if a == 0xE000E010:      # SysTick CTRL: always report COUNTFLAG set
            return (self.ld(a, size) | 0x00010007) & 0xFFFFFFFF
        if a == 0xE000E018:      # SysTick VAL reload: 0
            return 0
        if a == 0xE0001004:      # DWT CYCCNT: advancing time
            self.cycc += 0x100000
            return self.cycc & 0xFFFFFFFF
        if a == 0xE000ED04:      # ICSR read
            return 0
        if a == 0xE000ED0C:      # AIRCR
            return (self.ld(a, size) | 0xFA050000) & 0xFFFFFFFF
        return self.ld(a, size)

    def ppb_write(self, uc, off, size, val, ud):
        a = 0xE0000000 + off
        if a == 0xE000EF00:      # STIR: software interrupt trigger -> pend + inject later
            irq = val & 0xFF
            self.kernel_started = True
            self.pend_irq(irq, 'STIR')
            return
        if 0xE000E100 <= a < 0xE000E120 or 0xE000E000 <= a < 0xE000E010:
            self.st(a, size, val)   # ISER/ICER: store; try delivery after enabling
            return
        if 0xE000E200 <= a < 0xE000E220:   # ISPR: set pending
            for i in range(32):
                if val & (1 << i):
                    self.pend_irq(((a - 0xE000E200)//4)*32 + i, 'ISPR')
            self.st(a, size, val)
            return
        if a == 0xE000ED04:      # ICSR: pend NMI/PendSV/SysTick
            what = []
            if val & (1<<31): what.append('NMI'); self.pend_irq(-1, 'ICSR-NMI')
            if val & (1<<28): what.append('PendSV'); self.pend_irq(-2, 'ICSR-PendSV')
            if val & (1<<14): what.append('SysTick'); self.pend_irq(-3, 'ICSR-SysTick')
            if what and len(self.icnr_writes) < 500:
                self.icnr_writes.append((self.ninstr, 'ICSR pend %s val=%08x pc=%08x' % ('+'.join(what), val, self.pc())))
            return
        if a == 0xE000ED0C and (val & 0x04):
            self.halt_reason = 'AIRCR SYSRESETREQ at pc=%08x' % self.pc()
            self.icnr_writes.append((self.ninstr, self.halt_reason))
            return
        self.st(a, size, val)

    # ---------- interrupt injection ----------
    def pend_irq(self, irq, why):
        if irq not in self.pending_irqs:
            self.pending_irqs.append(irq)
        if len(self.irq_log) < 5000:
            self.irq_log.append((self.ninstr, why, irq))

    def irq_enabled(self, irq):
        if irq < 0:
            return True     # NMI/PendSV/SysTick always
        w = irq // 32
        return (self.regs.get(0xE000E100 + 4*w, 0) >> (irq % 32)) & 1

    def vector_for(self, irq):
        vtor = self.regs.get(0xE000ED08, 0x20000000)
        if irq == -1: idx = 2      # NMI
        elif irq == -2: idx = 14   # PendSV
        elif irq == -3: idx = 15   # SysTick
        else: idx = 16 + irq
        try:
            h = struct.unpack('<I', self.uc.mem_read(vtor + 4*idx, 4))[0]
        except Exception:
            return 0
        return h

    def inject_irq(self, force=False):
        """Inject the first enabled pending IRQ as a real Cortex-M exception.
        Returns True if injected."""
        if self.in_irq and not force:
            return False
        for irq in list(self.pending_irqs):
            if not self.irq_enabled(irq):
                continue
            h = self.vector_for(irq)
            if h == 0 or (h & 1) == 0:
                self.pending_irqs.remove(irq)
                continue
            uc = self.uc
            frame_sp = uc.reg_read(UC_ARM_REG_SP) - 32
            r = [uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                          UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_PC)]
            xpsr = uc.reg_read(UC_ARM_REG_XPSR) | 0x01000000
            frame = struct.pack('<8I', r[0], r[1], r[2], r[3], r[4], r[5], (r[6] & ~1) | 1, xpsr)
            uc.mem_write(frame_sp, frame)
            if (not self.in_irq) and self.cur_spsel():
                # interrupted a task on PSP: frame goes on PSP, handler runs on MSP
                self.psp_shadow = frame_sp
                handler_sp = self.msp_shadow if self.msp_shadow else frame_sp
            else:
                self.msp_shadow = frame_sp
                handler_sp = frame_sp
            uc.reg_write(UC_ARM_REG_SP, handler_sp)
            uc.reg_write(UC_ARM_REG_MSP, self.msp_shadow)   # keep host banks mirroring shadows
            uc.reg_write(UC_ARM_REG_PSP, self.psp_shadow)
            uc.reg_write(UC_ARM_REG_LR, 0xFFFFFFF9)
            uc.reg_write(UC_ARM_REG_PC, h)
            # IPSR must show the exception number (generic IRQ trampoline reads it)
            excno = {(-1): 2, (-2): 14, (-3): 15}.get(irq, 16 + irq)
            uc.reg_write(UC_ARM_REG_XPSR, (xpsr & ~0xFF) | excno)
            self.pending_irqs.remove(irq)
            self.in_irq = True
            if len(self.irq_log) < 5000:
                self.irq_log.append((self.ninstr, 'INJECT', irq))
            return True
        return False

    def do_exception_return(self, magic):
        """Manual Cortex-M exception return for EXC_RETURN magic value."""
        uc = self.uc
        use_psp = bool(magic & 4)
        fp_frame = not (magic & 0x10)          # bit4==0 -> FP extension present
        to_thread = bool(magic & 8)
        sp = self.psp_shadow if use_psp else self.msp_shadow
        f = struct.unpack('<8I', uc.mem_read(sp, 32))
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                           UC_ARM_REG_R12, UC_ARM_REG_LR), f[:6]):
            uc.reg_write(reg, v)
        uc.reg_write(UC_ARM_REG_PC, f[6])
        uc.reg_write(UC_ARM_REG_XPSR, f[7])
        new_sp = sp + (104 if fp_frame else 32)
        if use_psp: self.psp_shadow = new_sp
        else: self.msp_shadow = new_sp
        ctrl = uc.reg_read(UC_ARM_REG_CONTROL) & ~1
        if to_thread and use_psp: ctrl |= 1
        uc.reg_write(UC_ARM_REG_CONTROL, ctrl)   # NOTE: unicorn clears banks on CONTROL write
        uc.reg_write(UC_ARM_REG_PSP, self.psp_shadow)
        uc.reg_write(UC_ARM_REG_MSP, self.msp_shadow)
        uc.reg_write(UC_ARM_REG_SP, new_sp)
        self.in_irq = not to_thread
        if len(self.irq_log) < 5000:
            self.irq_log.append((self.ninstr, 'EXC_RET', magic))

    # ---------- hooks ----------
    def hook_invalid(self, uc, access, address, size, value, user_data):
        rec = (access, address, size, value, self.pc())
        self.last_invalid = rec
        if len(self.unmapped) < 400:
            self.unmapped.append(rec)
        if access == UC_MEM_FETCH_UNMAPPED:
            return False          # stop: diagnose bad PC
        # hot-map a zeroed page so boot can continue (returns True => handled)
        try:
            uc.mem_map(address & ~0xFFF, 0x1000)
            uc.mem_write(address & ~0xFFF, b'\x00' * 0x1000)
            return True
        except UcError:
            return True   # already mapped (e.g. MMIO race) — pretend ok

    def hook_w14(self, uc, access, address, size, value, user_data):
        if len(self.w14) < 100000:
            self.w14.append((address, size, value, self.pc()))

    def hook_dd20(self, uc, access, address, size, value, user_data):
        if len(self.dd20) < 5000:
            self.dd20.append((address, size, value, self.pc()))

    def hook_block(self, uc, address, size, user_data):
        self.ninstr_blocks = address
        self.blocks[address] = self.blocks.get(address, 0) + 1
        self.ring.append(address)
        if len(self.ring) > 64: del self.ring[:16]
        if self.pending_irqs and not self.in_irq:
            uc.emu_stop()      # yield so the run loop can inject the exception

    def mk_call_hook(self, name):
        def h(uc, address, size, user_data):
            if len(self.call_log) < 4000:
                r0=uc.reg_read(UC_ARM_REG_R0); r1=uc.reg_read(UC_ARM_REG_R1); r2=uc.reg_read(UC_ARM_REG_R2); r3=uc.reg_read(UC_ARM_REG_R3)
                self.call_log.append((self.ninstr, address, name, r0, r1, r2, r3))
        return h

    # ---------- run ----------
    def run(self, max_slices=400, slice_count=2_000_000, wall_limit_s=1200, tick_irq=None, tick_every=1):
        uc = self.uc
        sp, reset = struct.unpack_from('<II', self.image, 0)
        uc.reg_write(UC_ARM_REG_SP, sp)
        self.msp_shadow = sp
        t0 = time.time()
        err = None
        idle_hits = 0
        start = reset
        total_instr = 0
        for i in range(max_slices):
            if tick_irq is not None and self.kernel_started and i % tick_every == 0:
                self.pend_irq(tick_irq, 'TICK')
            self.ninstr = total_instr
            try:
                uc.emu_start(start, 0, timeout=60_000_000, count=slice_count)
            except UcError as e:
                pc = self.pc()
                if 0xFFFFFFF0 <= pc <= 0xFFFFFFFE:      # EXC_RETURN branch (unicorn can't)
                    self.do_exception_return(pc | 1)
                    start = self.pc() | 1
                    continue
                err = e
                self.halt_reason = '%s at pc=%08x' % (e, pc)
                break
            total_instr += slice_count
            pc = self.pc()
            if 0xFFFFFFF0 <= pc <= 0xFFFFFFFE:
                self.do_exception_return(pc | 1)
                start = self.pc() | 1
                continue
            if self.pending_irqs and not self.in_irq:
                self.inject_irq()
                start = self.pc() | 1
                continue
            if self.in_irq and (uc.reg_read(UC_ARM_REG_XPSR) & 0x1FF) == 0:
                self.in_irq = False   # unicorn handled the exception return natively
            start = pc | 1        # resume from current PC (thumb)
            if i % 5 == 4:
                self.install_msr_hooks()   # pick up MSR sites in RAM-loaded code
            # progress
            print('slice %3d  ninstr~%9d  pc=%08x blocks=%d w14=%d gpio=%d uart2=%d irq=%d %.0fs'
                  % (i, total_instr, pc, len(self.blocks), len(self.w14), len(self.gpio_trace),
                     len(self.uart_tx[USART2]), len(self.irq_log), time.time()-t0), flush=True)
            # idle detection: wfi loop or PC stuck in one small area
            if 0x08037E90 <= pc <= 0x08037EE0 and not self.pending_irqs:
                idle_hits += 1
                if idle_hits >= 3:
                    self.halt_reason = 'idle in wfi loop pc=%08x' % pc
                    break
            else:
                idle_hits = 0
            if time.time() - t0 > wall_limit_s:
                self.halt_reason = 'wall limit, pc=%08x' % pc
                break
        self.ninstr_final = self.pc()
        return err

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--slices', type=int, default=400)
    ap.add_argument('--count', type=int, default=2_000_000)
    ap.add_argument('--quiet-gpio', action='store_true')
    args = ap.parse_args()
    e = Emu(trace_gpio=not args.quiet_gpio)
    err = e.run(max_slices=args.slices, slice_count=args.count)
    uc = e.uc
    print('halt:', e.halt_reason, 'err:', err)
    ram = uc.mem_read(0x20000000, 0x40000)
    open(os.path.join(OUT, 'ram-dump.bin'), 'wb').write(bytes(ram))
    open(os.path.join(OUT, 'ccm-dump.bin'), 'wb').write(bytes(uc.mem_read(0x10000000, 0x10000)))
    with open(os.path.join(OUT, 'gpio-trace.log'), 'w') as f:
        for n, pc, t in e.gpio_trace:
            f.write('%10d pc=%08x %s\n' % (n, pc, t))
    with open(os.path.join(OUT, 'w14-writes.log'), 'w') as f:
        for a, s, v, pc in e.w14:
            f.write('%08x sz%d %08x pc=%08x\n' % (a, s, v, pc))
    with open(os.path.join(OUT, 'dd20-writes.log'), 'w') as f:
        for a, s, v, pc in e.dd20:
            f.write('%08x sz%d %08x pc=%08x\n' % (a, s, v, pc))
    with open(os.path.join(OUT, 'calls.log'), 'w') as f:
        for n, addr, name, r0, r1, r2, r3 in e.call_log:
            f.write('%10d %08x %-18s r0=%08x r1=%08x r2=%08x r3=%08x\n' % (n, addr, name, r0, r1, r2, r3))
    with open(os.path.join(OUT, 'uart-tx.log'), 'wb') as f:
        for base, buf in e.uart_tx.items():
            f.write(('%08x %d bytes:\n' % (base, len(buf))).encode())
            f.write(bytes(buf)); f.write(b'\n')
    with open(os.path.join(OUT, 'misc.log'), 'w') as f:
        f.write('halt_reason: %s\n' % e.halt_reason)
        f.write('irq events (pend/inject, first 5000):\n')
        for n, why, irq in e.irq_log[:5000]:
            f.write('  %10d %-10s irq=%d\n' % (n, why, irq))
        f.write('icnr/pend events:\n')
        for n, t in e.icnr_writes: f.write('  %10d %s\n' % (n, t))
        f.write('unmapped accesses (first 400):\n')
        for acc, a, s, v, pc in e.unmapped:
            f.write('  acc=%d addr=%08x sz%d val=%08x pc=%08x\n' % (acc, a, s, v, pc))
        f.write('ring: %s\n' % ' '.join('%08x' % x for x in e.ring))
        f.write('blocks executed: %d\n' % len(e.blocks))
        top = sorted(e.blocks.items(), key=lambda kv: -kv[1])[:40]
        f.write('top blocks:\n')
        for a, c in top: f.write('  %08x x%d\n' % (a, c))
    regs = {n: uc.reg_read(getattr(__import__('unicorn.arm_const', fromlist=[n]), n)) for n in
            ['UC_ARM_REG_R0','UC_ARM_REG_R1','UC_ARM_REG_R2','UC_ARM_REG_R3','UC_ARM_REG_R12',
             'UC_ARM_REG_SP','UC_ARM_REG_LR','UC_ARM_REG_PC','UC_ARM_REG_XPSR']}
    with open(os.path.join(OUT, 'final-regs.json'), 'w') as f:
        json.dump({k: v for k, v in regs.items()}, f, indent=1)
    print('dumped to', OUT)

if __name__ == '__main__':
    main()
