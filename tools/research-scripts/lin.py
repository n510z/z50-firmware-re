import sys
from capstone import *
data = open(r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN','rb').read()
start=int(sys.argv[1],16); end=int(sys.argv[2],16)
mode = CS_MODE_ARM if (len(sys.argv)<4 or sys.argv[3]=='arm') else CS_MODE_THUMB
md=Cs(CS_ARCH_ARM, mode|CS_MODE_LITTLE_ENDIAN)
n=0
for i in md.disasm(data[start:end], start):
    print('%06x %-8s %s %s' % (i.address, i.bytes.hex(), i.mnemonic, i.op_str))
    n+=1
print(';',n,'insns')
