import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python-libs'))
from capstone import *
model,offset,size,mode=sys.argv[1:5]
offset=int(offset,0);size=int(size,0)
with next((ROOT/model).glob('eg*.payload')).open('rb') as f:
    f.seek(offset)
    d=f.read(size)
base=int(sys.argv[5],0) if len(sys.argv)>5 else 0
cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN) if mode=='a64' else Cs(CS_ARCH_ARM,CS_MODE_THUMB if mode=='thumb' else CS_MODE_ARM)
for i in cs.disasm(d,base+offset):
    print(f'{i.address:08x} {i.bytes.hex():10s} {i.mnemonic:8s} {i.op_str}')
