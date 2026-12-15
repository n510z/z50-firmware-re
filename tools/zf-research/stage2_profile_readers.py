import csv,json,bisect
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
d=next((ROOT/'Z_50_0260').glob('eg*.payload')).read_bytes()
w=np.frombuffer(d[:len(d)//2*2],dtype='<u2')
rows=list(csv.DictReader((ROOT.parent/'firewere/firmware/INDEX.csv').open(encoding='utf-8-sig')))
rows.sort(key=lambda r:int(r['addr'],16)); starts=[int(r['addr'],16) for r in rows]
out=[]
for imm in [0x60,0x61]:
    for idx in np.flatnonzero(((w[:-1]&0xfff0)==0xf890)&((w[1:]&0xfff)==imm)):
        addr=int(idx)*2+0x10020000; ix=bisect.bisect_right(starts,addr)-1
        r=rows[ix]; size=int(r['size'],0)
        if starts[ix]<=addr<starts[ix]+size:
            out.append(dict(address=hex(addr),field=hex(imm),base_register=int(w[idx])&15,function=r['addr'],file=r['file']))
(ROOT/'z50-profile-reader-candidates.json').write_text(json.dumps(out,indent=2))
both={r['function'] for r in out if r['field']=='0x60'} & {r['function'] for r in out if r['field']=='0x61'}
print(json.dumps([r for r in out if r['function'] in both],indent=2))
