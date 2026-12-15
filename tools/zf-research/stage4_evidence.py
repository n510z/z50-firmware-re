from pathlib import Path
import json,sys,struct,re
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'python-libs'))
from capstone import *
out={}
regions={'Z_50_0260':[(0x272dfe,0x2a),(0x273114,0x11c),(0x28a7d4,0x46),(0x28b2fa,0x7a)],'Z_6_0380':[(0x50f032,0x110)],'Z_8_0312':[(0xadef58,0x74),(0xaf4270,0x104),(0xaf8660,0xb4),(0xaf9b38,0x60)],'Z_9_0533':[(0xadefc4,0x74),(0xaf42dc,0x104),(0xaf86cc,0xb4),(0xaf9ba4,0x60)]}
for model,regions in regions.items():
 d=next((R/model).glob('eg*.payload')).read_bytes()
 a64=model.startswith(('Z_8','Z_9'));base=0x40160000 if a64 else 0x10020000
 cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN) if a64 else Cs(CS_ARCH_ARM,CS_MODE_THUMB)
 lines=[]
 for off,size in regions:
  lines.append(f'Window {off:x} + {size:x}')
  lines.extend(f'{i.address:08x} {i.bytes.hex():10s} {i.mnemonic:8s} {i.op_str}' for i in cs.disasm(d[off:off+size],base+off))
 (R/model/'stage4-evidence.disasm.txt').write_text('\n'.join(lines))
 if a64:
  out[model]={'header_qwords':{hex(off):hex(struct.unpack_from('<Q',d,off)[0]) for off in range(0x80a0,0x8190,8)}}
out['z50_sizes']=[{'width':w,'height':h,'stock_bytes':s,'bytes_420':w*h*3//2,'bytes_422':w*h*2,'extra_per_frame':w*h//2} for w,h,s in [(3840,2160,0xbdd800),(1920,1088,0x2fd000)]]
(R/'stage4-evidence.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
