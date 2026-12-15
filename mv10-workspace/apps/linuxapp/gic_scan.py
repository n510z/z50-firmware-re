# A4: поиск обращений к GIC (SGIR/CPENDSGIR/SPENDSGIR/ITARGETSR/IARENABLER/PMR/CTLR) в коде ядра и
# обёртках стока (только чтение образа). python -I -B gic_scan.py IMG BASE start end
import sys, struct
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_LITTLE_ENDIAN
img, base, a, b = sys.argv[1], int(sys.argv[2], 0), int(sys.argv[3], 0), int(sys.argv[4], 0)
d = open(img, 'rb').read()
md = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
keys = ('#0xf00', '#0xf10', '#0xf20', '#0x800', '#0x804', '#0x808', '#0x100', '#0x104', '#0x108', '#0x180', '#0xc00', '#0xc04', '#0x8', '#0xc')
for i in md.disasm(d[a - base:b - base], a):
    if i.mnemonic.startswith(('str', 'ldr', 'strd', 'ldrd')) and '], #' in i.op_str:
        tail = i.op_str.split('], #')[1]
        if i.mnemonic.startswith('str') and ('#0xf00' in tail or '#0xf10' in tail or '#0xf20' in tail or '#0x8' in tail or '#0x100' in tail or '#0x104' in tail or '#0x108' in tail or '#0xc00' in tail or '#0xc04' in tail):
            print(f'{i.address:08x} {i.mnemonic:5s} {i.op_str}')
