"""Disassemble S148 at addr,count; mark instructions whose bytes differ from stock."""
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
IMG = open(r'Z:\proshivka\mv10\apps\out\usbw\EG1630WI.BIN', 'rb').read()
STK = open(r'Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin', 'rb').read()
BASE = 0x10020000
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for arg in sys.argv[1:]:
    a, n = arg.split(','); a = int(a, 16) & ~1; n = int(n)
    print(f'--- {a:#x}')
    k = 0
    for i in md.disasm(IMG[a - BASE:a - BASE + n * 4], a):
        o = i.address - BASE
        d = '' if IMG[o:o + i.size] == STK[o:o + i.size] else '   <-- differs from stock ' + STK[o:o + i.size].hex()
        print(f'  {i.address:08x}: {i.bytes.hex():10s} {i.mnemonic} {i.op_str}{d}')
        k += 1
        if k >= n: break
