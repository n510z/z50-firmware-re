from pathlib import Path
import re,struct,json
R=Path(__file__).resolve().parent;out={}
for model in ['Z_6_0380','Z_50_0260']:
 d=next((R/model).glob('eg*.payload')).read_bytes();s,t,n,f=struct.unpack_from('<4I',d,0x14000);rows=[]
 for token in [b'HDMISRV',b'HDMIDETE',b'HDMI_WAKEUP']:
  off=d.find(token)
  if off<0:continue
  va=t+off-(s-0x10020000) if s-0x10020000<=off<s-0x10020000+n else 0x10020000+off
  refs={}
  for delta in [0,-4,-8,-12,-16,-20]:
   hits=[hex(m.start()+0x10020000) for m in re.finditer(re.escape(struct.pack('<I',va+delta)),d)]
   if hits:refs[hex(va+delta)]=hits
  rows.append(dict(token=token.decode(),offset=hex(off),va=hex(va),refs=refs))
 out[model]=rows
(R/'stage6-hdmi-refs.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
