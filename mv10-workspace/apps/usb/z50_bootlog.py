# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the S155-LOG power-on journal (firmware EG1630WN) from the camera over USB.

The firmware records every call of 18 power-on / display functions into a RAM ring at 0xd0388000
from the moment the camera starts; USB comes up later, so read it once the camera is on:

  python -B apps/usb/z50_bootlog.py                 # table of the boot sequence
  python -B apps/usb/z50_bootlog.py --json log.json # also save the raw records
  python -B apps/usb/z50_bootlog.py --rearm         # clear the ring: record what happens next

Needs movie mode (the USB sub-commands are gated on it), like every z50_remote command.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'fwpatch'))

RING = 0xd0388000
HEADER = 128
RECORD = 64
MAGIC = 0x35353153
NAMES = {1: 'power_transition', 2: 'power_sm', 3: 'appctl_request', 4: 'appctl_message', 5: 'appctl_continue',
         6: 'mcu_family1_receive', 7: 'event8_sender', 8: 'power_st18', 9: 'power_st14', 10: 'display_message',
         11: 'display_layer1', 12: 'open_menu', 13: 'ui_42060000', 14: 'ui_42060001', 15: 'ui_42060005',
         16: 'ui_42060006', 17: 'appctl_slot54', 18: 'ui_42061007'}


def decode(header, body):
    words = struct.unpack('<32I', header)
    out = dict(magic_ok=words[0] == MAGIC, next_index=words[1], capacity=words[2], dropped_full=words[3],
               dropped_per_hook=words[6], calls={NAMES.get(i, str(i)): words[8 + i] for i in range(24) if words[8 + i]},
               records=[])
    count = min(words[1], words[2]) if words[0] == MAGIC else 0
    for index in range(count):
        raw = body[index * RECORD:(index + 1) * RECORD]
        w = struct.unpack('<8I', raw[:32])
        if w[0] != index + 1:
            out['records'].append(dict(index=index, incomplete=True))
            continue
        hook = w[1] & 0xff
        out['records'].append(dict(seq=w[0], id=hook, name=NAMES.get(hook, str(hook)), r0=w[2], r1=w[3], r2=w[4],
                                   r3=w[5], lr=w[6], sp=w[7], memory=raw[32:].hex() if w[1] >> 16 & 1 else None))
    return out


def detail(rec):
    """One-line meaning of the arguments, from what was traced in docs/15-EMULATOR-RU.md section 7."""
    name, mem = rec['name'], bytes.fromhex(rec['memory']) if rec.get('memory') else b''
    if name == 'power_transition':
        old = mem[4] if len(mem) > 5 else None
        return f'state {old} -> {rec["r1"]}  enter args {rec["r2"]:#x} {rec["r3"]:#x}'
    if name in ('power_sm', 'appctl_request', 'appctl_slot54'):
        return f'event {rec["r1"]} arg {rec["r2"]:#x}'
    if name == 'appctl_message' and mem:
        code = struct.unpack_from('<I', mem, 0)[0]
        return f'message {code:#010x} payload {mem[12:28].hex()}'
    if name == 'appctl_continue':
        return f'arg {rec["r1"]:#x} (posts APPCTL 0x02000001)'
    if name == 'mcu_family1_receive' and mem:
        return f'body {mem.hex()}'
    if name in ('power_st14', 'event8_sender', 'display_message') and mem:
        return f'msg {mem[:16].hex()}'
    if name == 'power_st18' and mem:
        return f'obj+0xe0 = {struct.unpack_from("<I", mem, 0)[0]}'
    return f'r0 {rec["r0"]:#x} r1 {rec["r1"]:#x} r2 {rec["r2"]:#x}'


def print_log(log):
    if not log['magic_ok']:
        print('no S155 journal in RAM (is EG1630WN flashed? was the ring cleared and nothing happened since?)')
        return
    print(f"records {min(log['next_index'], log['capacity'])}/{log['capacity']}, dropped when full "
          f"{log['dropped_full']}, over the per-hook limit {log['dropped_per_hook']}")
    print('calls per hook: ' + ', '.join(f'{k} {v}' for k, v in log['calls'].items()))
    for rec in log['records']:
        if rec.get('incomplete'):
            print(f"{rec['index'] + 1:4}  (record being written)")
            continue
        print(f"{rec['seq']:4}  {rec['name']:20} from {rec['lr']:#010x}  sp {rec['sp']:#010x}  {detail(rec)}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--json', type=Path, help='save the decoded records')
    p.add_argument('--rearm', action='store_true', help='clear the ring (magic word = 0) after reading')
    a = p.parse_args()
    import z50_remote as zr
    cam = zr.WpdCamera()
    zr.require_build(cam)
    header = zr.read_ram(cam, RING, HEADER)
    words = struct.unpack('<32I', header)
    count = min(words[1], words[2]) if words[0] == MAGIC else 0
    body = zr.read_ram(cam, RING + HEADER, max(RECORD, count * RECORD))
    log = decode(header, body)
    print_log(log)
    if a.json:
        a.json.write_text(json.dumps(log, indent=1) + '\n', encoding='utf-8')
        print(f'saved {a.json}')
    if a.rearm:
        zr._params(cam.write(0x94FE, (zr.FEE3, RING, 4, 0, 0), bytes(4)), 'FEE3 clear journal')
        print('journal cleared: the next calls are recorded from the start')


if __name__ == '__main__':
    main()
