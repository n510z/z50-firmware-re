from pathlib import Path
import json, urllib.request
R=Path(__file__).resolve().parent
graph=json.loads((R.parent/'firewere/build/callgraph.json').read_text())
print('GRAPH KEYS',list(graph)[:12],flush=True)
for k,v in graph.items():
    if isinstance(v,dict):
        for addr in ['101271c4','0x101271c4','102aac10','0x102aac10']:
            if addr in v: print(k,addr,json.dumps(v[addr]),flush=True)
url='https://api.github.com/repos/XinmiaoZhao/NikonFirmwarePatch/git/trees/75d7d094e8d1ad18a71e02f74627f864a623ccba?recursive=1'
with urllib.request.urlopen(url,timeout=45) as f: tree=json.load(f)
(R/'z8-public-source-tree.json').write_text(json.dumps(tree,indent=2))
print('SOURCE PATHS',*[x['path'] for x in tree['tree'] if any(s in x['path'].lower() for s in ['h265','firmware','layout','extract','decode','memory'])],sep='\n',flush=True)
