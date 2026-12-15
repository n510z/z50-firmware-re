# A4: дизассемблер-зонд стока (только чтение образа). python -I -B disasm_probe.py IMG BASE start:end[:arm|thumb] ...
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN
img, base = sys.argv[1], int(sys.argv[2], 0)
data = open(img, 'rb').read()
md = {CS_MODE_ARM: Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN), CS_MODE_THUMB: Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)}
for spec in sys.argv[3:]:
    rng, _, mode = spec.partition(':')
    a, b = (int(x, 0) for x in rng.split('-'))
    m = CS_MODE_THUMB if mode == 'thumb' else CS_MODE_ARM
    print(f'===== {a:#x}-{b:#x} ({"thumb" if m == CS_MODE_THUMB else "arm"})')
    for i in md[m].disasm(data[a - base:b - base], a):
        print(f'{i.address:08x}  {i.bytes.hex():10s} {i.mnemonic:10s} {i.op_str}')
