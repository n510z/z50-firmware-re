import sys
from unicorn import *
from unicorn.arm_const import *

mmio_reads = []
def rcb(uc, off, size, ud):
    mmio_reads.append((hex(off), size))
    return 0x1234
def wcb(uc, off, size, val, ud):
    print('MMIO write off=%08x size=%d val=%08x' % (off, size, val))

uc = Uc(UC_ARCH_ARM, UC_MODE_MCLASS)
uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
uc.mmio_map(0x40000000, 0x1000, rcb, None, wcb, None)
# ldr r0,=0x40000100 ; ldr r1,[r0] ; str r1,[r0,#4] ; wfi ; bkpt
code = bytes.fromhex('4ff000e0') + bytes.fromhex('6801') + bytes.fromhex('6101') + bytes.fromhex('bf30') + bytes.fromhex('be00')
uc.mem_map(0x08000000, 0x1000)
uc.mem_write(0x08000000, code)
uc.reg_write(UC_ARM_REG_SP, 0x20000800)
uc.mem_map(0x20000000, 0x1000)
try:
    uc.emu_start(0x08000001, 0, timeout=2000000, count=100)
except UcError as e:
    print('emu err', e, 'pc=%08x' % uc.reg_read(UC_ARM_REG_PC))
print('R1=%08x' % uc.reg_read(UC_ARM_REG_R1), 'mmio_reads:', mmio_reads)
print('final pc=%08x' % uc.reg_read(UC_ARM_REG_PC))

# WFI test: does emu continue past wfi to bkpt? (final pc should be past wfi or stopped at wfi)
# FPU test
uc2 = Uc(UC_ARCH_ARM, UC_MODE_MCLASS)
uc2.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
uc2.mem_map(0x08000000, 0x1000)
uc2.mem_write(0x08000000, bytes.fromhex('ee300a00') + bytes.fromhex('bf30') + bytes.fromhex('be00'))
try:
    uc2.emu_start(0x08000001, 0, count=10)
    print('FPU vadd ok, pc=%08x' % uc2.reg_read(UC_ARM_REG_PC))
except UcError as e:
    print('FPU err', e)

# PC semantics: check T bit / xpsr
print('xPSR test uc2:', hex(uc2.reg_read(UC_ARM_REG_XPSR)))
