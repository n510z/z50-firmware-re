from pathlib import Path
import json, re, struct, sys
import numpy as np
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'python-libs'))
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
cs=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
out={}
for model in ['Z_8_0312','Z_9_0533']:
    d=next((R/model).glob('eg*.payload')).read_bytes()
    base=0x40160000
    constants=[]
    for off in range(0,0x3000,8):
        v=struct.unpack_from('<Q',d,off)[0]
        if 0xa00000000<=v<0xa10000000 or 0x44000000<=v<0x46000000:
            constants.append({'offset':hex(off),'value':hex(v)})
    tokens={}
    for tok in [b'AHevcDriver',b'HevcSem0',b'HEVC_0',b'Wave5VpuGetVersion',b'ENC_SET_PARAM',b'H265Mov10bitToneMode']:
        hits=[]
        for m in re.finditer(re.escape(tok),d):
            off=m.start()
            # Z8 3.11 external map is a hypothesis until verified against this version.
            mappings={'flat':base+off}
            if model=='Z_8_0312' and 0x4b13000<=off<0x4dc0000: mappings['z8_311_data_hypothesis']=off-0x4b13000+0xa02808000
            refs={name:[hex(x.start()) for x in re.finditer(re.escape(struct.pack('<Q',va)),d)] for name,va in mappings.items()}
            hits.append({'offset':hex(off),'addresses':{k:hex(v) for k,v in mappings.items()},'pointer_refs':refs})
        tokens[tok.decode()]=hits
    (R/model/'boot-stage4.disasm.txt').write_text('\n'.join(f'{i.address:x} {i.mnemonic} {i.op_str}' for i in cs.disasm(d[:0x1200],base)))
    out[model]={'boot_address_candidates':constants,'strings':tokens}
    print(model,json.dumps(out[model]),flush=True)
d=next((R/'Z_6_0380').glob('eg*.payload')).read_bytes()
strings=[]
for m in re.finditer(rb'[ -~]{6,}',d):
    s=m.group()
    if any(t in s.lower() for t in [b'10bit',b'10_bit',b'bitdepth',b'bit_depth',b'nlog',b'hdmi']):
        strings.append({'offset':hex(m.start()),'text':s.decode()[:400]})
out['Z6_strings']=strings
(R/'stage4-maps.json').write_text(json.dumps(out,indent=2))
print('Z6 matched strings',len(strings),flush=True)
print(json.dumps(strings[:50],indent=2),flush=True)
