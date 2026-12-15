import sys,numpy as np
from capstone import *
p=sys.argv[1]; d=open(p,'rb').read(); BASE=0x10020000
w=np.frombuffer(d[:len(d)//4*4],dtype='<u4')
md=Cs(CS_ARCH_ARM,CS_MODE_ARM)
def show(mask,val,name,before=6,after=14,limit=3):
    idx=np.where((w&mask)==val)[0]
    for i in idx[:limit]:
        o=int(i)*4
        print('--',name,'file 0x%x va 0x%x'%(o,BASE+o))
        for ins in md.disasm(d[o-before*4:o+after*4],BASE+o-before*4):
            print('   %08x %s %s'%(ins.address,ins.mnemonic,ins.op_str))
show(0xFFFF0FFF,0xEE9F0F10,'CBAR')       # mrc p15,4,rX,c15,c0,0
show(0xFFFF0FFF,0xEE1E0F10,'CNTFRQ')
show(0xFFFF0FFF,0xEE110F30,'ACTLR')
show(0xFFFF0FFF,0xEE100F10,'MIDR')
