"""Disassemble EG Thumb code. Usage: python -I eg_dis.py <eg.bin> addr:len [addr:len ...]"""
import sys,capstone,struct
d=open(sys.argv[1],'rb').read(); B=0x10020000
cs=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
for spec in sys.argv[2:]:
    a,n=spec.split(':'); a=int(a,16)&~1; n=int(n,16)
    print('==',hex(a))
    for i in cs.disasm(d[a-B:a-B+n],a):
        ex=''
        if i.mnemonic.startswith('ldr') and '[pc' in i.op_str:
            try:
                off=int(i.op_str.split('#')[1].rstrip(']'),0); la=((i.address+4)&~3)+off
                ex='   ; =0x%08x'%struct.unpack_from('<I',d,la-B)[0]
            except Exception: pass
        print('  %08x %s %s%s'%(i.address,i.mnemonic,i.op_str,ex))
