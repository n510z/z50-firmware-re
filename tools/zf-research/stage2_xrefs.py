import json,re,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python-libs'))
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB,CS_MODE_ARM
TOKENS=[b'H264EV1',b'AHevcDriver',b'AH264Driver',b'CMovieFileService',b'HDMISRV',b'HDMIRAW.KEY',b'ENC_SET_PARAM',b'hvcC',b'avcC',b'eDSID_Setting_H265Mov10bitToneMode']
for model in ['Z_6_0380','Z_50_0260','Z_8_0312','Z_9_0533']:
    p=next((ROOT/model).glob('eg*.payload')); d=p.read_bytes(); report=[]
    print(model,'header',d[:64].hex(),flush=True)
    for token in TOKENS:
        positions=[m.start() for m in re.finditer(re.escape(token),d)]
        for pos in positions:
            for base in [0,0x10000000,0x10020000,0x40000000,0x80000000]:
                refs=[m.start() for m in re.finditer(re.escape(struct.pack('<I',base+pos)),d)]
                if refs:
                    report.append(dict(token=token.decode(),offset=hex(pos),hypothesis_base=hex(base),pointer_offsets=[hex(x) for x in refs]))
    (ROOT/model/'pointer-candidates.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)
