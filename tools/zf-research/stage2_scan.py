"""Static evidence inventory. Offsets are file offsets, not inferred addresses."""
import json,re
from pathlib import Path
import analyze_donors as a
ROOT=Path(__file__).resolve().parent
def main():
    p=ROOT/'Z_6_0380.bin'; raw=p.read_bytes()
    plain=a.fw.decrypt(raw,*a.known_pair_tables())
    mods=a.fw.validate_firmware(plain[32:]); dest=ROOT/p.stem; dest.mkdir(exist_ok=True)
    report={'file':p.name,'sha256':a.sha(raw),'validation':'all module CRCs and package CRC OK','modules':[]}
    for name,off,size in mods:
        d=plain[32+off:32+off+size-2]; (dest/(name+'.payload')).write_bytes(d)
        report['modules'].append({'name':name,'offset':hex(off),'bytes':len(d),'sha256':a.sha(d)})
    (ROOT/'z6-analysis.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)
    pattern=re.compile(r'hdmi|n.?log|10.?bit|bit.?depth|deep.?col|h[._ -]?26[45]|hevc|avc|mux|moviefile|recordservice|vpu|wave[0-9]|coda[0-9]|main10',re.I)
    for model in ['Z_6_0380','Z_50_0260','Z_8_0312','Z_9_0533']:
        path=next((ROOT/model).glob('eg*.payload')); data=path.read_bytes()
        hits=[{'offset':hex(m.start()),'text':m.group().decode('ascii')} for m in re.finditer(rb'[ -~]{5,}',data) if pattern.search(m.group().decode('ascii'))]
        (ROOT/model/'stage2-strings.json').write_text(json.dumps(hits,indent=2))
        atoms={s.decode():[hex(m.start()) for m in re.finditer(re.escape(s),data)] for s in [b'avc1',b'avcC',b'hvc1',b'hev1',b'hvcC',b'colr',b'nclx']}
        (ROOT/model/'atom-candidates.json').write_text(json.dumps(atoms,indent=2))
        print(model,len(hits),'strings', {k:len(v) for k,v in atoms.items()},'atom byte-pattern matches (not validated boxes)',flush=True)
if __name__=='__main__': main()
