from pathlib import Path
import sys,struct,json,hashlib
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
specs={
'Z_50_0260':(0x10020000,CS_ARCH_ARM,CS_MODE_THUMB,[(0x100abf16,0x16e),(0x100abc3e,0x72),(0x100ffcc0,0x54),(0x100ffbf2,0x58),(0x100fe43e,0x2e),(0x100afd0c,0x4d0),(0x100f7472,0x1d2),(0x100f7b02,0x186),(0x100e5320,0x42),(0x1021e86c,4),(0x102296e8,0x64),(0x1022974c,0x170),(0x1022932a,0x174),(0x10229952,0x66)]),
'Z_6_0380':(0x10020000,CS_ARCH_ARM,CS_MODE_THUMB,[(0x1034b748,0x10c),(0x10246624,0x34)]),
'Z_8_0312':(0x40160000,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN,[(0x40c54690,0x220),(0x40c41a4c,0x138)]),
'Z_9_0533':(0x40160000,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN,[(0x40c546fc,0x220),(0x40c41ab8,0x138)])}
out={}
for model,(base,arch,mode,ranges) in specs.items():
 d=next((R/model).glob('eg*.payload')).read_bytes();cs=Cs(arch,mode);lines=[]
 for va,size in ranges:
  lines.append(f'\nRANGE {va:08x} +{size:x}')
  lines.extend(f'{i.address:08x} {i.bytes.hex():10} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[va-base:va-base+size],va))
 (R/model/'stage6-confirmed.disasm.txt').write_text('\n'.join(lines))
 out[model]={'sha256':hashlib.sha256(d).hexdigest(),'ranges':[(hex(v),hex(s)) for v,s in ranges]}
 if model=='Z_50_0260':
  source,dest,size,copy=struct.unpack_from('<4I',d,0x14000)
  def word(va):return struct.unpack_from('<I',d,source-base+va-dest)[0]
  assert copy==0x1002006c
  assert word(0xc18115c0+12*4)==0x1021e86d
  assert struct.unpack_from('<I',d,0x1021ec68-base)[0]==0xc180edfc
  assert word(0xc180edfc+0x18)==0x102296e9
  assert word(0xc180edfc+0x1c)==0x1022974d
  out[model]['resolved_indirect_dispatch']={'slot':12,'factory':'0x1021e86c','vtable':'0xc180edfc','execute':'0x102296e8','size':'0x1022974c'}
(R/'stage6-evidence.json').write_text(json.dumps(out,indent=2));print('Saved four instruction listings; Z50 indirect dispatch assertions passed.')
