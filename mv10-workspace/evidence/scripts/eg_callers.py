"""Brute-force BL / B.W callers of EG Thumb functions. Usage: python -I eg_callers.py <eg.bin> addr [addr...]"""
import sys,struct
d=open(sys.argv[1],'rb').read(); B=0x10020000
tg={int(a,16)&~1 for a in sys.argv[2:]}
for off in range(0,0x1200000,2):
    hi,lo=struct.unpack_from('<HH',d,off)
    if hi&0xF800==0xF000 and lo&0x8000:
        s=(hi>>10)&1; j1=(lo>>13)&1; j2=(lo>>11)&1
        if lo&0x1000 or (lo&0xD000)==0x9000:
            imm=(s<<24)|((~(j1^s)&1)<<23)|((~(j2^s)&1)<<22)|((hi&0x3FF)<<12)|((lo&0x7FF)<<1)
            if s: imm-=1<<25
            t=B+off+4+imm
            if t in tg: print(f'{t:08x} <- {"bl" if lo&0x4000 else "b.w"} at {B+off:08x}')
