from pathlib import Path
import sys,re,json,collections
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'python-libs'))
from capstone import *
a=next((R/'Z_50_0260').glob('eg*.payload')).read_bytes();b=next((R/'Z_6_0380').glob('eg*.payload')).read_bytes();cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
out={}
for va,size in [(0x1036c04a,0x106),(0x1036bf28,0x2a),(0x102517e8,0x30),(0x1026b976,0x100),(0x1026c258,0x80)]:
 off=va-0x10020000;chunks=[];start=off;end=off
 for i in cs.disasm(a[off:off+size],va):
  p=i.address-0x10020000
  if i.mnemonic.startswith('b') or 'pc' in i.op_str or i.mnemonic in ['cbz','cbnz','adr']:
   if p-start>=12:chunks.append((start,a[start:p]))
   start=p+i.size
  end=p+i.size
 if end-start>=12:chunks.append((start,a[start:end]))
 votes=collections.Counter();hits=[]
 for p,chunk in chunks:
  matches=[m.start() for m in re.finditer(re.escape(chunk),b)]
  if len(matches)>20:continue
  for m in matches:
   guessed=m-(p-off);votes[guessed]+=len(chunk);hits.append(dict(z50=hex(p+0x10020000),z6=hex(m+0x10020000),length=len(chunk)))
 out[hex(va)]={'candidate_starts':[(hex(x+0x10020000),v) for x,v in votes.most_common(5)],'chunks':hits}
(R/'stage6-hdmi-match.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
