from pathlib import Path
import numpy as np,json
R=Path(__file__).resolve().parent
a=np.frombuffer((R/'Z_f_0301.bin').read_bytes(),dtype=np.uint8);b=np.frombuffer((R/'Z50_2_0111.bin').read_bytes(),dtype=np.uint8)
out=[]
for shift in [-96,-64,-32,0,32,64,96]:
 start=0x400;size=0x80000
 x=a[start:start+size]^b[start+shift:start+shift+size]
 matrix=x.reshape(-1,256)
 # Remove each row's first-byte XOR to cancel a possible sector-level scalar.
 norm=matrix^matrix[:,0:1]
 score=[]
 for mat in [matrix,norm]:
  score.append(float(np.mean([np.bincount(mat[:,j],minlength=256).max()/mat.shape[0] for j in range(256)])))
 out.append(dict(shift=shift,phase_modal_fraction=score[0],normalized_phase_modal_fraction=score[1],equal_fraction=float((x==0).mean())))
(R/'stage6-xor-alignment.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
