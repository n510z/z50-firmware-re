import json,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parent
out={}
for model in ['Z_6_0380','Z_50_0260','Z_8_0312','Z_9_0533']:
    atoms=json.loads((ROOT/model/'atom-candidates.json').read_text())
    result=[]
    with next((ROOT/model).glob('eg*.payload')).open('rb') as f:
        for tag in ['avc1','avcC','hvc1','hvcC']:
            for off in atoms[tag]:
                n=int(off,16);f.seek(n-4);b=f.read(100)
                size=int.from_bytes(b[:4],'big')
                row={'tag':tag,'offset':off,'preceding_be32':size,'bytes_hex':b.hex(),
                     'note':'static byte pattern; not a recorded movie'}
                if tag=='hvcC' and b[8]==1:
                    row['candidate_configuration']={'version':b[8],'profile_idc':b[9]&31,'chroma_format_idc':b[24]&3,'bit_depth_luma':8+(b[25]&7),'bit_depth_chroma':8+(b[26]&7)}
                result.append(row)
    out[model]=result
(ROOT/'mux-template-inspection.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
