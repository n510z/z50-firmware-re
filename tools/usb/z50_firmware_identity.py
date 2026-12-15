"""Read selected ROM bytes to distinguish S70R and its descendants.

The shared S70R debugger magic is a protocol ID, not firmware identity.
Selected-range matching never substitutes for a full installed-image hash.
"""
import argparse
import hashlib
import json
from pathlib import Path
from z50_debug import DebugClient,save_report
from z50_ptp import WpdCamera

ROOT=Path(__file__).resolve().parents[2]
BASE=0x10020000
FILES={'S70R':'output/usb-debug-s70r/EG1630UC.BIN',
       **{f'S{n}':f'output/open-gate-s{n}/EG1630U{suffix}.BIN' for n,suffix in zip(range(71,90),'DEFGHIJKLMNOQRSTUVW')},
       'S90':'output/open-gate-s90/EG1630UX.BIN',
       'S90-r1':'output/open-gate-s90-r1/EG1630UX.BIN',
       'S91':'output/open-gate-s91/EG1630UY.BIN',
       'S91-r1':'output/open-gate-s91-r1/EG1630UZ.BIN',
       'S92':'output/open-gate-s92/EG1630V0.BIN',
       'S93':'output/open-gate-s93/EG1630V1.BIN',
       'S94':'output/open-gate-s94/EG1630V2.BIN',
       'S95':'output/open-gate-s95/EG1630V3.BIN',
       'S96':'output/open-gate-s96/EG1630V4.BIN',
       'S97':'output/open-gate-s97/EG1630V5.BIN',
       'S98':'output/open-gate-s98/EG1630V6.BIN',
       'S99':'output/open-gate-s99/EG1630V7.BIN',
       'S100':'output/open-gate-s100/EG1630V8.BIN',
       'S101':'output/open-gate-s101/EG1630V9.BIN',
       'S102':'output/open-gate-s102/EG1630VA.BIN',
       'S103':'output/open-gate-s103/EG1630VB.BIN',
       'S104':'output/open-gate-s104/EG1630VC.BIN',
       'S105':'output/open-gate-s105/EG1630VD.BIN',
       'S106':'output/open-gate-s106/EG1630VE.BIN',
       'S107':'output/open-gate-s107/EG1630VF.BIN',
       'S108':'output/open-gate-s108/EG1630VG.BIN',
       # S109..S120 came from the parallel session; only the builds actually flashed
       # are catalogued (S120 was on the camera 2026-11-08, S121 from 2026-11-08 evening).
       'S120':'output/open-gate-s120/EG1630VR.BIN',
       'S121':'output/open-gate-s121/EG1630VS.BIN',
       'S82c':'output/open-gate-s82c/EG1630UP.BIN'}


def catalog():
    images={}
    addresses={0x10115700,0x100e1810,0x100e1820,0x11387ff0,0x1136d2b0}
    for name,relative in FILES.items():
        p=ROOT/relative
        image=p.read_bytes();manifest=json.loads(p.with_suffix('.json').read_text(encoding='utf8'))
        if hashlib.sha256(image).hexdigest()!=manifest['sha256']:raise ValueError('Local firmware hash mismatch')
        images[name]=image
        addresses.update(int(x,16)&~15 for x in manifest.get('changed_offsets',[]))
    limit=min(map(len,images.values()))-2
    addresses=sorted(a for a in addresses if BASE<=a and a+16<=BASE+limit)
    return images,addresses


def identify(client):
    images,addresses=catalog()
    blocks=[]
    for address in addresses:
        data=client.words(address)
        if len(data)!=16:raise ValueError('Short identity read')
        blocks.append(dict(address=hex(address),hex=data.hex()))
    matches=[name for name,image in images.items() if all(
        image[int(b['address'],16)-BASE:int(b['address'],16)-BASE+16].hex()==b['hex'] for b in blocks)]
    return dict(kind='selected_rom_identity',matches=matches,blocks=blocks,
                protocol_identity_is_not_firmware_identity=True,full_image_hash_verified=False,
                local_candidates={n:hashlib.sha256(v).hexdigest() for n,v in images.items()},
                scope='All declared changed-byte windows within common EG body plus dispatch/IRQ anchors; unknown edits elsewhere are not excluded')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if not a.output.resolve().is_relative_to(ROOT):p.error('Output must remain inside workspace')
    result=dict(kind='selected_rom_identity',outcome='error',matches=[],blocks=[],memory_writes=False)
    client=None
    try:
        with WpdCamera(require_vid='vid_04b0&pid_0444') as camera:
            client=DebugClient(camera);result['protocol']=client.probe()
            result.update(identify(client),outcome='captured')
    except Exception as exc:
        result['error']=repr(exc)
    finally:
        if client is not None:result['transactions']=client.audit
        save_report(a.output,result)
    print(json.dumps({k:result[k] for k in ('outcome','matches')}))
    return int(result['outcome']!='captured' or len(result['matches'])!=1)


if __name__=='__main__':raise SystemExit(main())
