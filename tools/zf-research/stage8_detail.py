from pathlib import Path
import struct,sys,re,json
import numpy as np
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
d=next((R/'Z_50_0260').glob('eg*.payload')).read_bytes();B=0x10020000
cs=Cs(CS_ARCH_ARM,CS_MODE_ARM)
lines=[]
for start,end in [(0xac,0x390),(0xbc88,0xbfbc),(0xc0c0,0xc300),(0xd700,0xd850)]:
 lines.append(f'\nARM {B+start:x}')
 lines += [f'{i.address:08x} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[start:end],B+start)]
cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
for start,end in [(0x29ecde,0x29ed12),(0x29f410,0x29f5fa),(0x29f7d0,0x29f914),
                  (0x1530f4,0x153136),(0x4b5394,0x4b53bc)]:
 lines.append(f'\nTHUMB {B+start:x}')
 lines += [f'{i.address:08x} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[start:end],B+start)]
(R/'stage8-startup-driver.disasm.txt').write_text('\n'.join(lines))
src,dest,size,copy=struct.unpack_from('<4I',d,0x14000)
def refs(v): return [hex(B+m.start()) for m in re.finditer(re.escape(struct.pack('<I',v)),d)]
for term in (b'AH264Driver',b'H264EV1',b'SOFTUNE REALOS'):
 off=d.index(term);va=B+off
 print(term,hex(va),d[off-16:off+110])
 if src<=va<src+size:
  ra=dest+va-src;print('RAM',hex(ra))
  for delta in range(-6,1):
   hits=refs(ra+delta)
   if hits: print('REF',hex(ra+delta),hits[:30])
print('ROM refs',refs(va))
def word(va):return struct.unpack_from('<I',d,va-B)[0]
assert word(0x10020170)==48000000
assert word(0x102bf918)==0x102bf617
assert word(0x102bee28)==0x24070000
assert d[0x29ee20:0x29ee28]==b'H264EV1\0'
print('ASSERTIONS PASSED: CNTFRQ literal 48 MHz; indirect reader pointer; MMIO base; event name.')
# All coprocessor reads in bootstrap, instruction candidates only.
w=np.frombuffer(d[:0x14000],dtype='<u4');ids=np.where((w&0x0f100f10)==0x0e100f10)[0]*4
cs=Cs(CS_ARCH_ARM,CS_MODE_ARM)
for o in ids:
 i=next(cs.disasm(d[int(o):int(o)+4],B+int(o)),None)
 if i: print(hex(i.address),i.mnemonic,i.op_str)
