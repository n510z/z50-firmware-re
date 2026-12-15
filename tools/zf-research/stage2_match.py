import json,sys,re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python-libs'))
from capstone import *
d50=next((ROOT/'Z_50_0260').glob('eg*.payload')).read_bytes()
d6=next((ROOT/'Z_6_0380').glob('eg*.payload')).read_bytes()
out={}
for label,off,size in [('h264_parameter_init',0x28a8d2,0x56),('h264_profile_store',0x28a8da,0x16),('encoder_input_planes',0x107252,0x24),('mux_avcc_fields',0x2a23c4,0x20)]:
    seq=d50[off:off+size]
    hits=[m.start() for m in re.finditer(re.escape(seq),d6)]
    out[label]={'z50_offset':hex(off),'length':size,'z6_exact_matches':[hex(x) for x in hits]}
    if hits:
        start=max(0,hits[0]-0x30)
        cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
        text='\n'.join(f'{i.address:08x} {i.bytes.hex():10s} {i.mnemonic:8s} {i.op_str}' for i in cs.disasm(d6[start:start+0x250],0x10020000+start))
        (ROOT/'Z_6_0380'/(label+'.disasm.txt')).write_text(text)
(ROOT/'z6-z50-exact-matches.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
