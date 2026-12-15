"""Candidate AArch64 MOVZ/MOVK address references, validate with disassembly."""
import json,sys,re
from pathlib import Path
import numpy as np
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'python-libs'))
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
out={}
for model in ['Z_8_0312','Z_9_0533']:
 d=next((R/model).glob('eg*.payload')).read_bytes();base=0x40160000
 targets={0xa02808000:'RAM_DATA_START',0x44c73000:'Z8_311_ROM_DATA_START'}
 for tok in [b'HevcSem0',b'ENC_SET_PARAM',b'Wave5VpuGetVersion timeout',b'INIT_VPU']:
  for m in re.finditer(re.escape(tok),d):targets[base+m.start()]=tok.decode()
 w=np.frombuffer(d[:len(d)//4*4],dtype='<u4')
 idx=np.flatnonzero((w&0x7f800000)==0x52800000)
 hits=[]
 for n in idx:
  n=int(n);word=int(w[n]);reg=word&31;value=((word>>5)&65535)<<(((word>>21)&3)*16)
  for j in range(n+1,min(n+13,len(w))):
   v=int(w[j])
   if v&31!=reg:continue
   if v&0x7f800000==0x72800000:
    shift=((v>>21)&3)*16;value=(value&~(65535<<shift))|(((v>>5)&65535)<<shift)
    if value in targets:
     hit={'token':targets[value],'start_offset':hex(n*4),'end_offset':hex(j*4),'value':hex(value)}
     if not hits or hit['start_offset']!=hits[-1]['start_offset']:hits.append(hit)
   elif v&0x7f800000==0x52800000:break
 out[model]=hits
 lines=[]
 for h in hits:
  a=max(0,int(h['start_offset'],16)-32);end=int(h['end_offset'],16)+80
  lines.append(str(h));lines.extend(f'{i.address:x} {i.mnemonic} {i.op_str}' for i in cs.disasm(d[a:end],base+a))
 (R/model/'hevc-movrefs.disasm.txt').write_text('\n'.join(lines))
 print(model,json.dumps(hits),flush=True)
(R/'stage4-movrefs.json').write_text(json.dumps(out,indent=2))
