from pathlib import Path
import struct,json
R=Path(__file__).resolve().parent
a=(R/'Z_f_0301.bin').read_bytes();b=(R/'Z50_2_0111.bin').read_bytes()
x=bytes(i^j for i,j in zip(a[0x260:0x1260],b[0x260:0x1260]))
dc,ds=struct.unpack_from('>II',x,32);candidates=[]
for n in range(1,65):
 for m in range(1,65):
  if n^m!=dc or (48+32*n)^(48+32*m)!=ds:continue
  reserved=[(40,48)]+[(48+32*k+24,48+32*k+32) for k in range(min(n,m))]
  bad=[hex(0x260+s) for s,e in reserved if any(x[s:e])]
  candidates.append(dict(zf_count=n,z50ii_count=m,reserved_equal=not bad,failed_reserved_offsets=bad))
out={'hypothesis':'same bytewise XOR stream at directory positions; legacy directory layout','count_xor':dc,'size_xor':ds,'candidates':candidates,'first_256_xor':x[:256].hex(),'warning':'Passing these necessary checks neither recovers the key nor validates a decoded package.'}
(R/'stage6-directory-compare.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
