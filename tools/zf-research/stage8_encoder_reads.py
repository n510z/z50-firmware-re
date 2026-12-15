"""Collect actual Thumb BL/B.W sites to Z50 encoder MMIO reader."""
from pathlib import Path
import sys,json,struct
import numpy as np
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
d=next((R/'Z_50_0260').glob('eg*.payload')).read_bytes();B=0x10020000
h=np.frombuffer(d[:len(d)//2*2],dtype='<u2').astype(np.uint32)
ix=np.where(((h[:-1]&0xf800)==0xf000)&(((h[1:]&0xd000)==0xd000)|((h[1:]&0xd000)==0x9000)))[0]
a=h[ix];b=h[ix+1];s=(a>>10)&1;j1=(b>>13)&1;j2=(b>>11)&1
imm=((s<<24)|((~(j1^s)&1)<<23)|((~(j2^s)&1)<<22)|((a&0x3ff)<<12)|((b&0x7ff)<<1)).astype(np.int64)
imm=np.where(s!=0,imm-(1<<25),imm)
target=B+ix*2+4+imm
cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB);out=[];lines=[]
for t in (0x102bf616,0x102bed0a):
 for n in ix[target==t]:
  o=int(n)*2
  ins=list(cs.disasm(d[o:o+4],B+o))
  if not ins or ins[0].mnemonic not in ('bl','b.w'):continue
  out.append({'site':hex(B+o),'target':hex(t)})
  lines.append(f'\nCALL {B+o:08x} -> {t:08x}; context may start mid-instruction')
  for i in cs.disasm(d[max(0,o-24):o+28],B+max(0,o-24)):
   lines.append(f'{i.address:08x} {i.mnemonic:8} {i.op_str}')
(R/'stage8-encoder-reads.json').write_text(json.dumps(out,indent=2))
(R/'stage8-encoder-reads.disasm.txt').write_text('\n'.join(lines))
print('Reader calls:',len(out));print('\n'.join(lines))
