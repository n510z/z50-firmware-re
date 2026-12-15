from pathlib import Path
import struct,sys,re,json
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
d=next((R/'Z_50_0260').glob('ex*.payload')).read_bytes();B=0x08000000
cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
lines=[]
for a,n in [(0x2b4,0xc0),(0x20000,0x100)]:
 lines.append(f'\nEX {B+a:x}')
 lines += [f'{i.address:08x} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[a:a+n],B+a)]
refs={}
for reg in [0xe0042000,0xe000ed00,0x40023800,0x40023c00,0x40020000,0x1fff7a10]:
 offsets=[m.start() for m in re.finditer(re.escape(struct.pack('<I',reg)),d)]
 refs[hex(reg)]=[hex(B+o) for o in offsets]
 for o in offsets[:6]:
  lines.append(f'\nLiteral {reg:x} at {B+o:x}; preceding code is a candidate')
  lines += [f'{i.address:08x} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[max(0,o-48):o],B+max(0,o-48))]
out={'initial_sp':hex(struct.unpack_from('<I',d)[0]),'reset_vector':hex(struct.unpack_from('<I',d,4)[0]),'register_literals':refs}
(R/'stage8-ex-controller.json').write_text(json.dumps(out,indent=2))
(R/'stage8-ex-controller.disasm.txt').write_text('\n'.join(lines))
print(json.dumps(out,indent=2));print('\n'.join(lines[:70]))
