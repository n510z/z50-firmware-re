from pathlib import Path
import json,re,struct,hashlib
import numpy as np
R=Path(__file__).resolve().parent
out={}
for model in ['Z_6_0380','Z_50_0260']:
 d=next((R/model).glob('eg*.payload')).read_bytes(); rows=[]
 for token in [b'HDMISRV',b'HDMIDETE',b'HDMI_WAKEUP',b'A:\\HDMIRAW.KEY']:
  for m in re.finditer(re.escape(token),d):
   off=m.start();a=max(0,off-48)&~3;b=(off+80)&~3
   rows.append({'token':token.decode(),'offset':hex(off),'flash_va_hypothesis':hex(0x10020000+off),'refs32':[hex(x.start()) for x in re.finditer(re.escape(struct.pack('<I',0x10020000+off)),d)],'window':[{'offset':hex(i),'u32':hex(struct.unpack_from('<I',d,i)[0])} for i in range(a,b,4)]})
 out[model]=rows
for name in ['Z_f_0301.bin','Z50_2_0111.bin']:
 p=R/name
 with p.open('rb') as f: head=f.read(0x300); f.seek(0x100000); sample=f.read(0x100000)
 counts=np.bincount(np.frombuffer(sample,dtype=np.uint8),minlength=256);prob=counts[counts>0]/len(sample)
 out[name]={'size':p.stat().st_size,'head_0_96':head[:96].hex(),'marker':head[0x260:0x280].hex(),'entropy_sample_1MiB_at_1MiB':float(-(prob*np.log2(prob)).sum()),'aligned_16byte_unique_sample':len(set(sample[i:i+16] for i in range(0,len(sample),16))),'sample_blocks':len(sample)//16,'note':'Entropy and uniqueness do not identify encryption, compression or algorithm.'}
(R/'stage4-hdmi-package.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
