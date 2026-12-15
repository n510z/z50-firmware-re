from pathlib import Path
import struct,sys
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
model=sys.argv[1];d=next((R/model).glob('eg*.payload')).read_bytes();base=0x10020000
rows=[]
for off in range(0x10000,0x18000,4):
 s,t,n,f=struct.unpack_from('<4I',d,off)
 if f==base+0x6c and base<=s<base+len(d) and 0xc0000000<=t<0xd0000000 and 0<n<=len(d) and s-base+n<=len(d):
  rows.append((s,t,n));print('SCATTER',hex(off),*[hex(x) for x in (s,t,n,f)])
for va in map(lambda x:int(x,0),sys.argv[2:]):
 off=va-base if base<=va<base+len(d) else next((s-base+va-t for s,t,n in rows if t<=va<t+n),None)
 print('ADDRESS',hex(va),'FILE',hex(off) if off is not None else None)
 if off is None:continue
 print('WORDS',*[hex(x) for x in struct.unpack_from('<16I',d,off)])
 for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(d[off:off+64],va):print(hex(i.address),i.mnemonic,i.op_str)
