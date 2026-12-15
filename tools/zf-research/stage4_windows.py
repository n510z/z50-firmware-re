from pathlib import Path
import struct,re,json
R=Path(__file__).resolve().parent
for model in ['Z_8_0312','Z_9_0533']:
    d=next((R/model).glob('eg*.payload')).read_bytes()
    print(model,flush=True)
    offsets=[m.start() for m in re.finditer(re.escape(struct.pack('<Q',0xa02808000)),d)]
    print('RAM DATA pointer locations',[hex(x) for x in offsets],flush=True)
    for token in [b'HevcSem0',b'AHevcDriver',b'ENC_SET_PARAM']:
        offsets.append(d.find(token)&~15)
    for off in offsets:
        print(hex(off),d[off:off+128].hex(' '),flush=True)
        print([hex(x) for x in struct.unpack_from('<16Q',d,off)],flush=True)
