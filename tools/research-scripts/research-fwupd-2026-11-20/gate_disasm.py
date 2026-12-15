import capstone

DUMP = r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN'
data = open(DUMP, 'rb').read()
BASE = 0x10000000
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)

def dis(addr, n=40, label=''):
    print(f'--- {label} {hex(addr)} ---')
    off = addr - BASE
    for ins in md.disasm(data[off:off + n * 4], addr):
        print(f'{ins.address:#010x}  {ins.mnemonic:8s} {ins.op_str}')
        if ins.mnemonic in ('bx',) or ins.mnemonic.startswith('ldr') is False and False:
            pass

# reset entry path 0x12650..; doc19 cites 0x126B4 checking port7 bit9 @0x0428201C
dis(0x12650, 60, 'reset 0x12650')
dis(0x18c8, 50, 'gate fn 0x18c8')
