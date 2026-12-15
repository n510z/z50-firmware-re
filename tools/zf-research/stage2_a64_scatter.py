"""Infer candidate PC-to-rodata deltas; candidates require disassembly validation."""
from pathlib import Path
import json,collections
import numpy as np
ROOT=Path(__file__).resolve().parent
for model in ['Z_8_0312','Z_9_0533']:
    d=next((ROOT/model).glob('eg*.payload')).read_bytes()
    targets={}
    for token in [b'HevcSem0',b'ENC_SET_PARAM',b'INIT_VPU',b'Wave5VpuGetVersion timeout',b'eDSID_Setting_H265Mov10bitToneMode',b'hvcC',b'hvc1']:
        p=0
        while (p:=d.find(token,p))>=0:
            targets[p]=token.decode();p+=1
    w=np.frombuffer(d[:len(d)//4*4],dtype='<u4')
    idxs=np.flatnonzero(((w&0xffc00000)==0x91000000)&np.isin((w>>10)&4095,[x&4095 for x in targets]))
    out=[]
    for idx in idxs:
        add=int(w[idx]);reg=(add>>5)&31;low=(add>>10)&4095
        for prev in range(max(0,int(idx)-8),int(idx)):
            ins=int(w[prev])
            if ins&0x9f000000!=0x90000000 or ins&31!=reg:continue
            imm=((ins>>29)&3)|(((ins>>5)&0x7ffff)<<2)
            if imm&(1<<20):imm-=1<<21
            target=(prev*4&~4095)+(imm<<12)+low
            for off,name in targets.items():
                if off&4095==low:
                    out.append(dict(token=name,string_offset=hex(off),adrp=hex(prev*4),add=hex(int(idx)*4),delta=hex(target-off)))
    counts=collections.Counter(x['delta'] for x in out)
    result={'delta_counts':counts,'candidates':out}
    (ROOT/model/'a64-scatter-candidates.json').write_text(json.dumps(result,indent=2))
    print(model,counts.most_common(10),flush=True)
    print(json.dumps([x for x in out if counts[x['delta']]>=3]),flush=True)
