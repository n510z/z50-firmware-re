# SPDX-License-Identifier: GPL-3.0-or-later
"""S156-LOG: the S155-LOG power-on journal (build_log155.py) with a logger that uses no exclusive accesses.

S155 (EG1630WN) bricked the camera: its logger's ldrex/strex loops never complete on the ring memory
(see log156.c). Same 18 hooks, trampolines, ring and record format on top of the same EG1630WM.BIN;
only the logger source differs (log156.c). The build refuses any exclusive-access instruction
(ldrex*/strex*/clrex/ldaex*/stlex*) in everything it appends.

RISK: a wrong byte in a firmware patch can stop the camera from starting; boot-test in QEMU
(photo_safety_probe.py) and run apps/test_log156.py before handing it over. Roll back by flashing WM
(EG1630WM.BIN); if the camera does not start, the SAPP card path (out/sapp/resume-r12) runs WM's code from RAM.
"""
import argparse
import json
import sys
from pathlib import Path

import capstone

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_log155 as L                            # read-only: hooks, trampolines, checks

LOGGER = HERE / 'log156.c'
EXCLUSIVE = ('ldrex', 'strex', 'clrex', 'ldaex', 'stlex')


def exclusive_sites(code, address):
    """Addresses of exclusive-access instructions in Thumb code (data words may decode as anything,
    so a hit is reported, never ignored)."""
    cs = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    cs.skipdata = True
    return [i.address for i in cs.disasm(code, address) if i.mnemonic.startswith(EXCLUSIVE)]


def build(source):
    image, report = L.build(source, logger=LOGGER)
    start = int(report['append_address'], 16)
    appended = image[start - L.b.BASE:start - L.b.BASE + report['appended_bytes']]
    hits = exclusive_sites(appended, start)
    if hits:
        raise ValueError(f'exclusive access in the appended code at {[hex(x) for x in hits]}')
    body = len(source) - 2
    report.update(
        step='S156-LOG', logger='log156.c', exclusive_free=True,
        changed_offsets=[hex(L.b.BASE + i) for i in range(body) if image[i] != source[i]],
        why='S155 (EG1630WN) bricked the camera: ldrex/strex on the ring (section 0xd03, Normal non-cacheable '
            'shareable) never succeed on the camera, so the first hooked call at power-on spun forever. S156 '
            'updates the ring header with plain loads/stores (a rare two-core race loses one record at worst).',
        rollback='Flash WM (EG1630WM.BIN); if the camera does not start, SAPP resume-r12 runs WM code from RAM.')
    return image, report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source', type=Path, default=L.SOURCE)
    p.add_argument('--output', type=Path, default=HERE.parent / 'out' / 'usbw' / 'EG1630WO.BIN')
    a = p.parse_args()
    image, report = build(a.source.read_bytes())
    report['source_path'] = str(a.source.resolve())
    if a.output.exists():
        p.error('Refusing to overwrite an existing artifact')
    a.output.write_bytes(image)
    a.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(artifact=str(a.output), sha256=report['sha256'], bytes=len(image),
                          appended=report['appended_bytes'], changed_body_bytes=report['changed_body_bytes'])))


if __name__ == '__main__':
    main()
