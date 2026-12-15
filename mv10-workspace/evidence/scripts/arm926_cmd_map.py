"""Run each of the 115 ARM926 IPCU command handlers (table 0xc123fdb4) in Unicorn and capture the
stack message it posts: alloc 0xc108d36c -> buffer, post 0xc108d378 -> record msg[0xc]=group, msg[0xd]=code.
Guards (zero 'initialised' globals in bss) are forced to 1. Usage: python -I arm926_cmd_map.py <eg.bin> <cam-codes.txt>"""
import struct, sys, re
from unicorn import *
from unicorn.arm_const import *
d=open(sys.argv[1],'rb').read(); B=0x10020000; S,E,R=0x119ec030,0x11c32ef0,0xC1000000; blob=d[S-B:E-B]
names={}
for l in open(sys.argv[2]):
    m=re.match(r'0x([0-9a-f]+)\s+(\S+)',l)
    if m: names[int(m.group(1),16)]=m.group(2)
BLOBEND=R+len(blob); MSG=0xC1E00000; ARG=0xC1D00000; RET=0xC1FFFF00
for k in range(115):
    h=struct.unpack_from('<I',blob,0xc123fdb4-R+4*k)[0]
    mu=Uc(UC_ARCH_ARM,UC_MODE_ARM)
    mu.mem_map(0xC0000000,0x02000000); mu.mem_write(R,blob); mu.mem_map(0,0x10000)
    mu.mem_write(ARG,b''.join(struct.pack('<I',0xA0+i) for i in range(16)))
    res={'post':None,'calls':[],'n':0}
    def unm(mu,acc,addr,size,val,ud):
        try: mu.mem_map(addr&~0xFFF,0x1000); return True
        except UcError: return False
    def rd(mu,acc,addr,size,val,ud):
        if size==4 and (0xC1240000<=addr<0xC1C00000 or addr<0xC1000000):
            if mu.mem_read(addr,4)==b'\0\0\0\0': mu.mem_write(addr,struct.pack('<I',1))
    def code(mu,addr,size,ud):
        res['n']+=1
        a=addr&~1
        if a==0xc108d36c:
            mu.mem_write(MSG,b'\0'*0x100); mu.reg_write(UC_ARM_REG_R0,MSG)
            mu.reg_write(UC_ARM_REG_PC,mu.reg_read(UC_ARM_REG_LR))
        elif a==0xc108d378:
            res['post']=bytes(mu.mem_read(MSG,0x40)); mu.emu_stop()
    mu.hook_add(UC_HOOK_MEM_UNMAPPED,unm); mu.hook_add(UC_HOOK_MEM_READ,rd); mu.hook_add(UC_HOOK_CODE,code)
    mu.reg_write(UC_ARM_REG_SP,0xC1FF0000); mu.reg_write(UC_ARM_REG_R0,ARG); mu.reg_write(UC_ARM_REG_LR,RET)
    err=''
    try: mu.emu_start(h,RET,count=20000)
    except UcError as e: err=str(e)
    p=res['post']
    if p:
        g,c=p[0xc],p[0xd]
        body=' '.join(f'{x:08x}' for x in struct.unpack_from('<8I',p,0x10))
        cand=[names.get(0x1000+c-2,'?')] if g==1 else []   # group 1: CAM code = 0x1000 + msgcode - 2 (anchored: CAM_Inquiry test -> index 14 -> msg 0x10 -> 0x100e; EG layer registers 0x100e before cmd 14)
        print(f'[{k:3}] {h&~1:08x} grp={g} code=0x{c:02x} msg+0x10: {body} | {" / ".join(cand)}')
    else:
        print(f'[{k:3}] {h&~1:08x} no post (n={res["n"]} pc={mu.reg_read(UC_ARM_REG_PC):08x} {err})')
