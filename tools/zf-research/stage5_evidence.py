"""Reproduce bounded instruction evidence; no firmware modification."""
from pathlib import Path
import sys
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'python-libs'))
from capstone import *
specs={
'Z_50_0260':(0x10020000,CS_ARCH_ARM,CS_MODE_THUMB,[(0x10276902,0x18a),(0x102772ee,0x110),(0x100b2354,0x92),(0x100b9dfe,0x60),(0x101271c4,0xa6)]),
'Z_8_0312':(0x40160000,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN,[(0x40c41a4c,0x138),(0x40c45304,0xd0),(0x40c583bc,0x60),(0x40c58660,0xb8),(0x4127a980,0x70)]),
'Z_9_0533':(0x40160000,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN,[(0x40c41ab8,0x138),(0x40c45370,0xd0),(0x40c58428,0x60),(0x40c586cc,0xb8)])}
for model,(base,arch,mode,ranges) in specs.items():
 if arch==CS_ARCH_ARM64:
  delta=0 if model=='Z_8_0312' else 0x6c
  ranges=ranges+[(0x40c3a560+delta,0xb00),(0x40c3b1ac+delta,0x400),(0x40c3d490+delta,0x20)]
 d=next((R/model).glob('eg*.payload')).read_bytes();cs=Cs(arch,mode);lines=[]
 for va,size in ranges:
  lines.append(f'\nRANGE {va:08x} +{size:x}')
  lines.extend(f'{i.address:08x} {i.bytes.hex():10} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[va-base:va-base+size],va))
 (R/model/'stage5-confirmed.disasm.txt').write_text('\n'.join(lines))
 if arch==CS_ARCH_ARM64:
  ins=list(cs.disasm(d[0xad8000:0xadc4a8],base+0xad8000))
  hits=[n for n,i in enumerate(ins) if '#0x980]' in i.op_str or (i.mnemonic=='str' and '#0xb0]' in i.op_str)]
  print(model,'caller candidates')
  for n in hits:
   for i in ins[max(0,n-5):n+5]:print(hex(i.address),i.mnemonic,i.op_str)
