import capstone

DUMP = r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN'
data = open(DUMP, 'rb').read()
BASE = 0x10000000
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)


def dis(addr, count, label):
    print(f'--- {label} {hex(addr + BASE)} ---')
    for ins in md.disasm(data[addr:addr + count * 4], addr + BASE):
        print(f'{ins.address:#010x}  {ins.mnemonic:8s} {ins.op_str}')


dis(0x12650, 48, 'reset 0x12650 (ARM)')
dis(0x18c8, 40, 'gate fn 0x18c8')
dis(0x99c, 40, 'pin read 0x99c')
dis(0x86c, 30, 'dev getter 0x86c')
