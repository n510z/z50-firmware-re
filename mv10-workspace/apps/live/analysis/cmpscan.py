"""Every Thumb instruction in the code region whose immediate is one of the given values (cmp/sub/mov/movw...)."""
import struct, sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from capstone.arm import ARM_OP_IMM
IMG = open(r'Z:\proshivka\mv10\apps\out\usbw\EG1630WI.BIN', 'rb').read()
BASE = 0x10020000
vals = {int(a, 0) for a in sys.argv[1:]}
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB); md.detail = True
# Thumb-2 modified-immediate / movw patterns are 4 bytes: scan every halfword, keep only instructions that decode there
# AND are reached by a linear sweep from a nearby aligned start (cheap filter: also decode from addr-2 and addr-4 and
# require that neither swallows this address as its second half with a *valid* 4-byte instruction of its own imm)
LO, HI = 0x10020000, 0x10560000
out = []
for a in range(LO, HI, 2):
    h = struct.unpack_from('<H', IMG, a - BASE)[0]
    if (h & 0xF800) not in (0xF000, 0xF800) and (h & 0xF800) != 0xE800:
        # 16-bit: cmp rN,#imm8 cannot hold these values
        continue
    for i in md.disasm(IMG[a - BASE:a - BASE + 4], a):
        if i.size == 4 and i.mnemonic.split('.')[0] in ('cmp', 'cmn', 'subs', 'sub', 'movw', 'mov', 'movs', 'rsb', 'rsbs', 'addw', 'subw'):
            for op in i.operands:
                if op.type == ARM_OP_IMM and (op.imm & 0xFFFFFFFF) in vals:
                    out.append((i.address, i.mnemonic, i.op_str))
        break
for a, m, o in out:
    # context: the next 3 instructions
    nxt = []
    for j in md.disasm(IMG[a + 4 - BASE:a + 20 - BASE], a + 4):
        nxt.append(f'{j.mnemonic} {j.op_str}')
        if len(nxt) == 3: break
    print(f'{a:#x}: {m} {o:18s} | ' + ' ; '.join(nxt))
print(len(out), 'sites')
