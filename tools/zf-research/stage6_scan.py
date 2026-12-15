from pathlib import Path
import sys,json
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
for model in ['Z_8_0312','Z_9_0533']:
 d=next((R/model).glob('eg*.payload')).read_bytes()
 ins=list(cs.disasm(d[0xadc000:0xb00000],0x40c3c000));lines=[]
 for n,i in enumerate(ins):
  if i.mnemonic in ('str','stp') and any(x in i.op_str for x in ['#0x64]','#0x68]']):
   lines.append('\nCANDIDATE')
   lines.extend(f'{j.address:x} {j.mnemonic} {j.op_str}' for j in ins[max(0,n-12):n+6])
 (R/model/'stage6-capability-candidates.txt').write_text('\n'.join(lines))
 print(model,'\n'.join(lines))
