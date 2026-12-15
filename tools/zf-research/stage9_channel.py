"""Read-only extraction of Z50 pipeline allocation evidence; not a hardware test."""
from pathlib import Path
import sys, struct, hashlib, json
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'python-libs'))
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
d=next((R/'Z_50_0260').glob('eg*.payload')).read_bytes(); B=0x10020000
assert hashlib.sha256(d).hexdigest()=='62c9d9ecd5db187456af72249aeef80b4f5e79e936c836f000d720a8c539efc2'
s,dest,n,_=struct.unpack_from('<4I',d,0x14000)
def read(a,n):
 if dest<=a<a+n<=dest+0x101a00: a=s+a-dest
 return d[a-B:a-B+n]
def words(a,n): return struct.unpack('<'+'I'*n,read(a,4*n))
nodes=[]
for i in range(23):
 a=0xc18b29e0+i*16; v=read(a,16)
 nodes.append(dict(index=i,address=hex(a),type=v[0],channel_initial=v[1],node_id=v[2],links=list(v[3:11]),state=hex(struct.unpack_from('<I',v,12)[0])))
assert nodes[15]['address']=='0xc18b2ad0' and nodes[15]['state']=='0xc18b2720'
table=[list(words(0x1062a428+i*16,4)) for i in range(16)]
dispatch=[list(words(0x1063f54c+i*8,2)) for i in range(19)]
callbacks=[list(words(0x1062a908+i*8,2)) for i in range(16)]
assert all(v==[i,0,0,0] for i,v in enumerate(table))
assert all(v[1]==0x1018d1df for v in callbacks)
assert words(0x1018d2a8,1)[0]==0x1062a428
assert words(0x1018ca10,1)[0]==0x1062a908
assert read(0x10119dfa,2).hex()=='8854' # actual STRB of allocated channel
assert read(0x1018c82c,2).hex()=='9047' # actual indirect format callback
out=dict(sha256=hashlib.sha256(d).hexdigest(),mode8_nodes=nodes,type0_resources=table,dispatch=dispatch,format_callbacks=callbacks)
(R/'stage9-channel.json').write_text(json.dumps(out,indent=2))
cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB); lines=[]
for a,n in [(0x10119c94,0x26a),(0x1018d0f0,10),(0x1018d10c,0x46),(0x100def20,0x10a),(0x1018c996,10),(0x1018c80a,0x32),(0x100df218,0x16)]:
 lines.append(f'\nRANGE {a:08x} +{n:x}; inspect embedded data separately')
 lines.extend(f'{i.address:08x} {i.bytes.hex():10} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(read(a,n),a))
(R/'stage9-channel.disasm.txt').write_text('\n'.join(lines))
print(json.dumps(out,indent=2))
