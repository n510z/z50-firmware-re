import json,csv,sys
from pathlib import Path
R=Path(__file__).resolve().parent.parent/'firewere'
g=json.loads((R/'build/callgraph.json').read_text())['nodes']
idx={r['addr']:r for r in csv.DictReader((R/'firmware/INDEX.csv').open())}
for a in sys.argv[1:]:
    a=a.removeprefix('0x')
    print('\nGRAPH',a,json.dumps(g.get('0x'+a)),flush=True)
    if a in idx:
        print((R/idx[a]['file']).read_text(),flush=True)
