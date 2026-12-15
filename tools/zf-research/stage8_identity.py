from pathlib import Path
import sys,re,json,hashlib,struct
import numpy as np
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'python-libs'))
from capstone import *
out={}; lines=[]
for p in (R/'Z_50_0260').glob('*.payload'):
 d=p.read_bytes(); result={'sha256':hashlib.sha256(d).hexdigest()}
 result['strings']=[{'offset':hex(m.start()),'text':m.group().decode('ascii')} for m in re.finditer(rb'[ -~]{6,}',d) if re.search(rb'cortex|milbeaut|socionext|fujitsu|ambarella|hantro|chips.?media|wave[45]|coda[0-9]|h264|h\.264|expeed|armv[578]|cpu.?id',m.group(),re.I)]
 result['cp15_candidates']=[]
 for mode in ('arm','thumb'):
  cs=Cs(CS_ARCH_ARM,CS_MODE_ARM if mode=='arm' else CS_MODE_THUMB)
  if mode=='arm':
   w=np.frombuffer(d[:len(d)//4*4],dtype='<u4'); ids=np.where((w&0x0fff0f10)==0x0e100f10)[0]*4
  else:
   h=np.frombuffer(d[:len(d)//2*2],dtype='<u2'); ids=np.where((h[:-1]==0xee10)&((h[1:]&0x0f10)==0x0f10))[0]*2
  for o in ids:
   o=int(o); ins=list(cs.disasm(d[o:o+4],o))
   if not ins or not ins[0].mnemonic.startswith('mrc'):continue
   result['cp15_candidates'].append({'offset':hex(o),'mode':mode,'instruction':ins[0].op_str})
   if len(result['cp15_candidates'])<=100:
    start=max(0,o-16); lines.append(f'\n{p.name} {mode} file offset {o:x}')
    lines.extend(f'{i.address:08x} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[start:o+48],start))
 result['cpu_id_literals']={}
 for part in (0xc05,0xc07,0xc08,0xc09,0xc0f,0xd03):
  # Aligned MIDR-like words; occurrence alone is NOT hardware identification.
  w=np.frombuffer(d[:len(d)//4*4],dtype='<u4')
  ids=np.where((w&0xff0ffff0)==(0x410f0000|(part<<4)))[0]*4
  if len(ids):result['cpu_id_literals'][hex(part)]=[hex(int(x)) for x in ids[:50]]
 out[p.name]=result
(R/'stage8-identity.json').write_text(json.dumps(out,indent=2))
(R/'stage8-cp15-candidates.txt').write_text('\n'.join(lines))
for k,v in out.items():
 print(k, 'strings:',v['strings'],'CP15 candidates:',len(v['cp15_candidates']), 'MIDR-like literals:',v['cpu_id_literals'])
