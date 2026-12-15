from pathlib import Path
import sys,json
import numpy as np
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
out={}
for model,write in [('Z_8_0312',0x40c3ef90),('Z_9_0533',0x40c3effc)]:
 d=next((R/model).glob('eg*.payload')).read_bytes();base=0x40160000
 w=np.frombuffer(d[:len(d)//4*4],dtype='<u4');idx=np.flatnonzero((w&0xfc000000)==0x94000000)
 imm=(w[idx]&0x3ffffff).astype(np.int64);imm[imm>=0x2000000]-=0x4000000
 calls=idx[(idx*4+base+imm*4)==write];hits=[];lines=[]
 for n in calls:
  end=int(n)*4;a=max(0,end-100)
  ins=list(cs.disasm(d[a:end+4],base+a))
  for i in reversed(ins[:-1]):
   if i.op_str.startswith('w1,'):
    if i.mnemonic=='mov' and i.op_str in ('w1, #0x124','w1, #0x158'):
     hits.append({'call':hex(base+end),'register_setup':hex(i.address),'register':i.op_str})
     lines.extend(f'{x.address:x} {x.mnemonic} {x.op_str}' for x in ins);lines.append('')
    break
 out[model]={'all_write_calls':len(calls),'candidates':hits}
 (R/model/'wave5-format-candidates.disasm.txt').write_text('\n'.join(lines))
 print(model,json.dumps(out[model]),flush=True)
(R/'stage4-wave5-format-candidates.json').write_text(json.dumps(out,indent=2))
