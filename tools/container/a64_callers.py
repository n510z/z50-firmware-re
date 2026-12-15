from pathlib import Path
import sys,numpy as np
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
model=sys.argv[1];d=next((R/model).glob('eg*.payload')).read_bytes();w=np.frombuffer(d[:len(d)//4*4],dtype='<u4');base=0x40160000
ix=np.flatnonzero((w&0x7c000000)==0x14000000);imm=(w[ix]&0x3ffffff).astype(np.int64);imm[imm>=0x2000000]-=0x4000000;targets=base+ix*4+imm*4
cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
for target in map(lambda x:int(x,0),sys.argv[2:]):
 for p in ix[targets==target]*4:
  p=int(p);print('TARGET',hex(target),'CALL',hex(base+p))
  for i in cs.disasm(d[max(0,p-64):p+20],base+max(0,p-64)):print(hex(i.address),i.mnemonic,i.op_str)
