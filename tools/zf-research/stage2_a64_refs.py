"""AArch64 ADR/ADRP+ADD candidates; does not assume execution or a load map."""
import json,struct
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
for model in ['Z_8_0312','Z_9_0533']:
    d=next((ROOT/model).glob('eg*.payload')).read_bytes()
    targets={}
    for token in [b'AHevcDriver',b'hvcC',b'hvc1',b'eDSID_Setting_H265Mov10bitToneMode',b'ENC_SET_PARAM',b'HevcSem0']:
        p=0
        while (p:=d.find(token,p))>=0:
            targets[p]=token.decode();p+=1
    w=np.frombuffer(d[:len(d)//4*4],dtype='<u4')
    candidates=np.flatnonzero((w&0x9f000000)==0x90000000)
    out=[]
    for idx in candidates:
        ins=int(w[idx]); rd=ins&31
        imm=((ins>>29)&3)|(((ins>>5)&0x7ffff)<<2)
        if imm&(1<<20): imm-=1<<21
        page=(int(idx)*4&~4095)+(imm<<12)
        if not any(page<=t<page+4096 for t in targets):continue
        for nxt in range(int(idx)+1,min(int(idx)+9,len(w))):
            add=int(w[nxt])
            if add&0xffc00000==0x91000000 and (add>>5)&31==rd:
                addr=page+((add>>10)&4095)
                if addr in targets:
                    out.append(dict(token=targets[addr],target_offset=hex(addr),adrp=hex(int(idx)*4),add=hex(nxt*4),register=rd))
    (ROOT/model/'a64-adrp-candidates.json').write_text(json.dumps(out,indent=2))
    print(model,json.dumps(out),flush=True)
