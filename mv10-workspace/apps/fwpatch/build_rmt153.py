# SPDX-License-Identifier: GPL-3.0-or-later
"""S153-TCH: touch events from the PC through the touch-panel service, on top of the exact
S152-RMT revision 2 image (apps/out/usbw/EG1630WL.BIN).

  FEE9  0x94FD  touch()   publish the event the PC wrote with FEE3 into the service's current-event
                          buffer 0xc1f94f04: stock publisher 0x10214634 (all subscribers, service
                          lock) + stock log 0x1021472a, exactly the two calls the service makes

ONE operation-table word changes against WL: the 0x94FD begin slot goes from the WL dispatcher
(FEE6/FEE8, else S148) to a new one (FEE9, else the WL dispatcher). Everything else in WL - and
therefore in S148/S70R - is reached untouched. The handler is C (rmt153.c) compiled at the append
address, like rmt152.c.

Checks: exact WL sha256, the slot word as expected, no .data/.bss/undefined symbols, CRC-16 == 0,
no body byte changed except that word. Behaviour: apps/test_touch.py (Unicorn, real publisher,
log, subscriber chain). Boot: emulator/emulator/photo_safety_probe.py before handing it over.

RISK: a wrong byte in a firmware patch can stop the camera from starting; that is why the build is
boot-tested in QEMU before it is given out. Roll back by flashing WL or the stock C2.60 package.

Usage: python -B build_rmt153.py [--source ../out/usbw/EG1630WL.BIN] [--output ../out/usbw/EG1630WM.BIN]
"""
import argparse
import binascii
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
sys.path.insert(0, str(HERE))
import build_nka                                    # read-only: the project's gcc wrapper
import build_z50 as b                               # read-only: patch helpers
from build_usbwrite import dispatch2_code           # read-only: the fall-through dispatcher shape
from build_rmt152 import CFLAGS, LD, undefined_symbols, SLOT_FD_BEGIN

SOURCE = HERE.parent / 'out' / 'usbw' / 'EG1630WL.BIN'
SOURCE_SHA = 'd5effd18ffe98394ffa3f1bf0a065ec681bcdec3cff282728bf3a62b0de51d35'
EXPECT = {SLOT_FD_BEGIN: 0x11e18bc5}                # WL fd_begin3 (FEE6 / FEE8, else S148)
CODE_TOUCH = 0xFEE9
HANDLERS = ('rmt_touch',)


def compile_handler(base):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        script = work / 'tch.ld'
        script.write_text(LD, encoding='ascii')
        elf = work / 'tch.elf'
        command = [build_nka.tool('gcc'), *CFLAGS, '-T', str(script), '-Wl,-q', '-Wl,--gc-sections',
                   f'-Wl,--defsym=BASE={base:#x}', '-Wl,-e,rmt_touch',
                   *[f'-Wl,--undefined={name}' for name in HANDLERS],
                   '-o', str(elf), str(HERE / 'rmt153.c')]
        run = subprocess.run(command, capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError(' '.join(map(str, command)) + '\n' + run.stdout + run.stderr)
        image = build_nka.Elf(elf)
        undefined = undefined_symbols(elf)
    for name in ('.data', '.bss'):
        section = image.section(name)
        if section is not None and section['size']:
            raise ValueError(f'the handler has {name}: the EG image is read-only')
    if undefined:
        raise ValueError(f'unresolved symbols in the handler: {sorted(undefined)}')
    text = image.section('.text')
    if text['addr'] != base:
        raise ValueError('the handler blob did not land at the append address')
    address = image.symbols.get('rmt_touch')
    if address is None or not address & 1 or not base <= (address & ~1) < base + text['size']:
        raise ValueError(f'rmt_touch is not Thumb code inside the blob ({address})')
    return image.bytes('.text'), address


def build(source):
    if b.sha(source) != SOURCE_SHA or binascii.crc_hqx(source, 0):
        raise ValueError('Requires the exact saved S152-RMT revision 2 image (EG1630WL.BIN)')
    for address, expected in EXPECT.items():
        found = struct.unpack_from('<I', source, address - b.BASE)[0]
        if found != expected:
            raise ValueError(f'Unexpected operation-table word at {address:#x}: {found:#x}, '
                             f'expected {expected:#x}')

    body = source[:-2]
    append_at = (b.BASE + len(body) + 3) & ~3
    code, touch = compile_handler(append_at)
    code += bytes(-len(code) % 4)
    dispatcher_at = append_at + len(code)
    dispatcher = dispatch2_code(dispatcher_at, [(CODE_TOUCH, touch & ~1)], EXPECT[SLOT_FD_BEGIN] & ~1)
    dispatcher += bytes(-len(dispatcher) % 4)
    layout = {'rmt_touch': touch, 'fd_begin4': dispatcher_at | 1}

    append = bytes(append_at - (b.BASE + len(body))) + code + dispatcher
    edits = [b.Edit(SLOT_FD_BEGIN - b.BASE, EXPECT[SLOT_FD_BEGIN].to_bytes(4, 'little'),
                    layout['fd_begin4'].to_bytes(4, 'little'), 'rmt153: fd_begin4')]
    image, report = b.apply_patch(source, edits, append, expected_sha256=SOURCE_SHA, base=b.BASE,
                                  capacity=len(body) + len(append))
    if binascii.crc_hqx(image, 0):
        raise ValueError('CRC failed')
    allowed = {e.offset + i for e in edits for i in range(4)}
    if any(x != y and i not in allowed for i, (x, y) in enumerate(zip(body, image[:len(body)]))):
        raise ValueError('Unexpected binary difference')
    report.update(
        step='S153-TCH', source='S152-RMT revision 2 (EG1630WL)', source_sha256=SOURCE_SHA,
        sha256=b.sha(image), size=len(image), appended_bytes=len(append), camera_verified=False,
        handler_bytes=len(code), layout={k: hex(v) for k, v in layout.items()},
        operation_records={'0x94FD begin': hex(SLOT_FD_BEGIN)},
        sub_commands={hex(CODE_TOUCH): (
            '0x94FD touch(): checks the gate, that the touch service is there (+4 = TPIS, panel '
            '720x480 in its config) and that the event at 0xc1f94f04 is one the service could make '
            '(down 0/1, gesture 1..10, direction 0..10, points inside the panel); sets the event number '
            'from the service counter 0xc1f95018, calls the stock publisher 0x10214634(0, event) and '
            'the stock log 0x1021472a(event), and after a release adds 1 to the counter, as the service '
            'does. Response: number, log entries, gesture, down')},
        unchanged='every WL sub-command (FEE0..FEE8, F02E) reaches its previous handler; exactly one '
                  'operation-table word differs from WL',
        not_covered='the service gesture recogniser is bypassed: the PC builds the touch, slide, '
                    'flick and pinch events itself in the recorded format',
        risk='A wrong byte in a firmware patch can stop the camera from starting. Boot-test in QEMU '
             '(photo_safety_probe.py) before handing it over.',
        rollback='Flash WL (EG1630WL.BIN) or the stock C2.60 package; the update path is untouched.')
    return image, report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--output', type=Path, default=HERE.parent / 'out' / 'usbw' / 'EG1630WM.BIN')
    a = p.parse_args()
    image, report = build(a.source.read_bytes())
    report['source_path'] = str(a.source.resolve())
    if a.output.exists():
        p.error('Refusing to overwrite an existing artifact')
    a.output.write_bytes(image)
    a.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(artifact=str(a.output), sha256=report['sha256'], bytes=len(image),
                          handler_bytes=report['handler_bytes'], layout=report['layout'])))


if __name__ == '__main__':
    main()
