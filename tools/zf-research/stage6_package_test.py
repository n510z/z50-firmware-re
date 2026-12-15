"""Reject/validate concrete legacy-key hypotheses without writing decoded files."""
from pathlib import Path
import sys,struct,json,hashlib
import numpy as np
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R));from analyze_donors import known_pair_tables
t1,t2,t3=known_pair_tables();out={}
for name in ['Z_f_0301.bin','Z50_2_0111.bin']:
 d=(R/name).read_bytes();rows=[]
 # Test directory position following actual marker, with common alternative stream origins.
 for origin in [0,0x20,0x240,0x260,0x280]:
  pos=np.arange(0x280,0x380,dtype=np.int64);i=pos-origin
  p=(np.frombuffer(d[0x280:0x380],dtype=np.uint8)^t1[i&255]^t2[(i>>8)&255]^t3[(i>>16)&255]).tobytes()
  count,size=struct.unpack_from('>II',p)
  rows.append(dict(origin=hex(origin),count=count,directory_size=size,valid_legacy_directory_prefix=1<=count<=64 and size==48+32*count and p[8:16]==bytes(8)))
 out[name]={'sha256':hashlib.sha256(d).hexdigest(),'hypotheses':rows}
(R/'stage6-package-test.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
