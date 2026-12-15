# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the camera-side inputs the emulator lacks (docs/15-EMULATOR-RU.md section 7.1) over USB.

QEMU stays in the APPCTL power state and never starts the display. This reads, on a running camera,
the objects that decide that transition and the display/input state, read-only (FEE2 words):

  python -B apps/usb/z50_emu_inputs.py --out <folder>

Writes <folder>/emu-inputs.json (hex per region, with the address) and one .bin per region. A region
the firmware refuses (status 0x201D) is recorded as refused, never guessed. Needs movie mode.
"""
import argparse
import hashlib
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import z50_remote as zr  # noqa: E402

# (name, address, bytes, why)
REGIONS = [
    ('appctl_ctx', 0xc181b090, 0x200, 'APPCTL dispatcher; +0x134 current state slot, +0x138 (QEMU 0xff00)'),
    ('state_power_obj', 0xc181bb64, 0x120, 'power state object where QEMU stays; +0xe4 = last 0x24-byte status'),
    ('state_shoot_obj', 0xc181b96c, 0x120, 'camera state object (shooting); +0xe4 = last status'),
    ('key_codec_out', 0xc25565e8, 0x30, 'key codec output frame (12 words), idle frame for the emulator'),
    ('key_store', 0xc1f94b84, 0x40, 'key store copied by the family-2 handler'),
    ('touch_service', 0xc1f94f04, 0x120, 'touch service current event and counters'),
    ('touch_counter', 0xc1f95018, 0x10, 'touch service event counter'),
    ('lcd_ctrl', 0x20144000, 0x40, 'LCD controller base (QEMU reads all zero)'),
    ('lcd_ctrl_110', 0x20144110, 0x10, 'LCD +0x110'),
    ('lcd_ctrl_600', 0x20144600, 0x10, 'LCD +0x600 live-view position y<<16|x'),
    ('lcd_ctrl_2110', 0x20146110, 0x10, 'LCD +0x2110'),
    ('lcd_ctrl_2200', 0x20146200, 0x10, 'LCD +0x2204'),
    ('s155_ring_header', 0xd0388000, 0x80, 'S155 journal header (calls per hook)'),
]


def read(cam, address, length):
    try:
        return zr.read_ram(cam, address, length), None
    except Exception as e:                       # firmware whitelist refusal or transport error
        return None, f'{type(e).__name__}: {e}'


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    cam = zr.WpdCamera()
    zr.require_build(cam)
    report = dict(utc=datetime.now(timezone.utc).isoformat(), method='FEE2 word reads (z50_remote.read_ram)',
                  regions={})
    for name, address, length, why in REGIONS:
        data, error = read(cam, address, length)
        entry = dict(address=hex(address), bytes=length, why=why)
        if data is None:
            entry['refused'] = error
        else:
            (a.out / f'{name}.bin').write_bytes(data)
            entry.update(sha256=hashlib.sha256(data).hexdigest(), hex=data.hex())
        report['regions'][name] = entry
        print(f'{name:18} {hex(address)} {"REFUSED " + error if data is None else "ok"}')
    ctx = report['regions']['appctl_ctx']
    if 'hex' in ctx:
        raw = bytes.fromhex(ctx['hex'])
        report['appctl'] = dict(state_slot=hex(struct.unpack_from('<I', raw, 0x134)[0]),
                                plus_138=hex(struct.unpack_from('<I', raw, 0x138)[0]))
        print('APPCTL +0x134', report['appctl']['state_slot'], '+0x138', report['appctl']['plus_138'])
    for name in ('state_power_obj', 'state_shoot_obj'):
        r = report['regions'][name]
        if 'hex' in r:
            print(f'{name} +0xe4: {bytes.fromhex(r["hex"])[0xe4:0x108].hex()}')
    (a.out / 'emu-inputs.json').write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    print(f'saved {a.out / "emu-inputs.json"}')


if __name__ == '__main__':
    main()
