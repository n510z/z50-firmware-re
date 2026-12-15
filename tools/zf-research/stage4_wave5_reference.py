from pathlib import Path
import urllib.request
R=Path(__file__).resolve().parent/'wave5-reference';R.mkdir(exist_ok=True)
for name in ['wave5-regdefine.h','wave5-hw.c']:
 url='https://raw.githubusercontent.com/torvalds/linux/master/drivers/media/platform/chips-media/wave5/'+name
 with urllib.request.urlopen(url,timeout=45) as f: data=f.read()
 (R/name).write_bytes(data)
 lines=data.decode().splitlines()
 for n,line in enumerate(lines):
  if any(s in line for s in ['SPS_PARAM','internal_bit_depth','chroma_format_idc','SRC_FORMAT']):
   print(name,n+1,'\n'.join(lines[max(0,n-2):n+4]),flush=True)
