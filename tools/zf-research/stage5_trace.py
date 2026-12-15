from pathlib import Path
import sys,json,re
import numpy as np
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
out={}
d=next((R/'Z_50_0260').glob('eg*.payload')).read_bytes()
h=np.frombuffer(d[:len(d)//2*2],dtype='<u2').astype(np.uint32)
ix=np.flatnonzero(((h[:-1]&0xf800)==0xf000)&((h[1:]&0x9000)==0x9000))
a=h[ix];b=h[ix+1];s=(a>>10)&1;j1=(b>>13)&1;j2=(b>>11)&1
imm=((s<<24)|(((~(j1^s))&1)<<23)|(((~(j2^s))&1)<<22)|((a&1023)<<12)|((b&2047)<<1)).astype(np.int64)
imm[imm>=1<<24]-=1<<25
targets=0x10020000+ix*2+4+imm
cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
out['z50_direct_refs']={}
lines=[]
for target in [0x10292dfe,0x102939a8,0x10275d68,0x102772ee]:
 hits=ix[targets==target]*2;out['z50_direct_refs'][hex(target)]=[hex(0x10020000+int(x)) for x in hits]
 for p in hits:
  p=int(p);start=max(0,p-48);lines.append(f'Target {target:x}')
  lines.extend(f'{i.address:x} {i.mnemonic} {i.op_str}' for i in cs.disasm(d[start:p+28],0x10020000+start))
out['z50_queue_function_pointer_offsets']=[hex(m.start()) for m in re.finditer(re.escape((0x10292dff).to_bytes(4,'little')),d)]
(R/'stage5-z50-queue.disasm.txt').write_text('\n'.join(lines))
for model,limit in [('Z_8_0312',0x14e7000),('Z_9_0533',0x14a1000)]:
 d=next((R/model).glob('eg*.payload')).read_bytes();w=np.frombuffer(d[:limit],dtype='<u4')
 # Unsigned-offset STR Wt,[Xn,#0xb0]. Candidates only, object identity not inferred.
 ix=np.flatnonzero(((w&0xffc00000)==0xb9000000)&(((w>>10)&4095)==0xb0//4))
 cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);lines=[];hits=[]
 for n in ix:
  p=int(n)*4;a=max(0,p-64);ins=list(cs.disasm(d[a:p+20],0x40160000+a))
  if any(i.mnemonic=='mov' and re.search(r', #(8|0xa)$',i.op_str) for i in ins):
   hits.append(hex(0x40160000+p));lines.append(f'STORE CANDIDATE {0x40160000+p:x}')
   lines.extend(f'{i.address:x} {i.mnemonic} {i.op_str}' for i in ins)
 out[model]={'str_b0_candidates':len(ix),'near_8_or_10':hits}
 (R/model/'stage5-depth-stores.disasm.txt').write_text('\n'.join(lines))
(R/'stage5-trace.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
