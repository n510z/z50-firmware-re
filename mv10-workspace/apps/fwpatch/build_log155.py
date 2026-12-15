# SPDX-License-Identifier: GPL-3.0-or-later
"""S155-LOG: passive power-on journal in RAM on top of the exact S153-TCH image (EG1630WM.BIN).

Why: in QEMU the firmware never starts the display; the power-on chain was traced to APPCTL, the power
state machine, the MCU status and the display/UI services (docs/15-EMULATOR-RU.md section 7). This
build records what the REAL camera does at power-on, so the emulator can be fed the same inputs.

What it changes: the first 8 (10 at a 2-byte aligned entry) bytes of each hooked function become
`ldr.w pc, [pc, #n]` + the trampoline address (the S36/S37 camera-proven hook shape). The trampoline
saves r0-r3, r12, lr and the flags, calls log155_entry (log155.c) which only reads registers/memory and writes its
own ring at RAM 0xd0388000 (unused pool 0x1f), restores the registers, replays the displaced
instructions (pc-relative ones rebuilt: literal loads -> movw/movt of the same constant, branches ->
movw/movt + bx/blx r12) and jumps back. Nothing else in WM changes; all USB sub-commands stay.

Read the journal after the camera is on: python -B apps/usb/z50_bootlog.py (FEE0 bulk read).

Checks: exact WM sha256; every hook's original bytes; no branch in the next 0x600 bytes lands inside a
patched window; no .data/.bss; CRC-16 == 0; only the declared bytes differ. Behaviour:
apps/test_log155.py (Unicorn: original vs hooked entry give the same registers/stack, record written).
Boot: emulator photo_safety_probe.py before handing it over.

RISK: a wrong byte in a firmware patch can stop the camera from starting; boot-tested in QEMU before it
is given out. Roll back by flashing WM (EG1630WM.BIN) or the stock C2.60 package.
"""
import argparse
import binascii
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import capstone
import keystone

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
sys.path.insert(0, str(HERE))
import build_nka                                    # read-only: the project's gcc wrapper
import build_z50 as b                               # read-only: patch helpers
from build_rmt152 import CFLAGS, LD, undefined_symbols

SOURCE = HERE.parent / 'out' / 'usbw' / 'EG1630WM.BIN'
SOURCE_SHA = '7cd4c0e892df71b8aa92ffc0a260b670ca6fb3bf9021f8b7cbe8e434512e2395'
RING = 0xd0388000

# (id, entry, name, memory spec: (register, offset) or None)
HOOKS = [
    (1, 0x1005cf30, 'power_transition(ctx,new,a,b)', (0, 0x134)),
    (2, 0x1005d4e0, 'power_sm(ctx,event,arg)', (2, 0)),
    (3, 0x10099ec8, 'appctl_request(ctx,event,arg)', (2, 0)),
    (4, 0x1005c8a8, 'appctl_message(ctx,msg)', (1, 0x10)),
    (5, 0x1005d136, 'appctl_continue(ctx,arg)', (0, 0x134)),
    (6, 0x1005980e, 'mcu_family1_receive(buf)', (0, 0)),
    (7, 0x1006ab54, 'event8_sender(obj,msg)', (1, 0)),
    (8, 0x1006ba4e, 'power_st18(obj,arg)', (0, 0xe0)),
    (9, 0x1006b9c4, 'power_st14(obj,status)', (1, 0)),
    (10, 0x10249caa, 'display_message(x,msg)', (1, 0)),
    (11, 0x1024ce60, 'display_layer1(obj)', (0, 0x10)),
    (12, 0x10208d02, 'open_menu(obj,n)', (0, 0)),
    (13, 0x1038f33c, 'ui_42060000(...)', (0, 0)),
    (14, 0x10365f2c, 'ui_42060001(...)', (1, 0)),
    (15, 0x10332ec0, 'ui_42060005(...)', (0, 0)),
    (16, 0x10332bb0, 'ui_42060006(...)', (0, 0)),
    (17, 0x10058c08, 'appctl_slot54(ctx,event,arg)', (0, 0x134)),
    (18, 0x1036c04a, 'ui_42061007(...)', None),
]

ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
cs = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)


def asm(text, address):
    code, _ = ks.asm(text, address)
    return bytes(code)


def mov32(reg, value):
    return asm(f'movw {reg}, #{value & 0xffff}; movt {reg}, #{value >> 16}', 0)


def window(source, entry):
    need = 8 if entry % 4 == 0 else 10
    ins, size = [], 0
    for i in cs.disasm(source[entry - b.BASE:entry - b.BASE + 24], entry):
        ins.append(i)
        size += i.size
        if size >= need:
            break
    if size < need:
        raise ValueError(f'{entry:#x}: cannot decode the window')
    return ins, size


def branches_into(source, entry, size):
    hits = []
    for i in cs.disasm(source[entry - b.BASE:entry - b.BASE + 0x600], entry):
        if i.mnemonic.startswith(('b', 'cb')) and i.op_str.startswith('#'):
            target = int(i.op_str.split('#')[-1], 16)
            if entry < target < entry + size:
                hits.append(i.address)
    return hits


def literal(source, ins):
    """Value loaded by a pc-relative ldr (the EG image is read-only, so the value is a constant)."""
    offset = int(ins.op_str.split('#')[-1].rstrip(']'), 16)
    address = ((ins.address + 4) & ~3) + offset
    return struct.unpack_from('<I', source, address - b.BASE)[0]


CONDS = {'beq': 'bne', 'bne': 'beq', 'bcs': 'bcc', 'bhs': 'blo', 'bcc': 'bcs', 'blo': 'bhs', 'bmi': 'bpl',
         'bpl': 'bmi', 'bvs': 'bvc', 'bvc': 'bvs', 'bhi': 'bls', 'bls': 'bhi', 'bge': 'blt', 'blt': 'bge',
         'bgt': 'ble', 'ble': 'bgt'}


def relocate(source, ins, at):
    """Displaced instruction -> equivalent bytes placed at `at`. Returns (bytes, ends_flow)."""
    m, ops = ins.mnemonic.split('.')[0], ins.op_str
    raw = bytes(ins.bytes)
    if m in ('ldr',) and '[pc' in ops:
        reg = ops.split(',')[0]
        return mov32(reg, literal(source, ins)), False
    if m in ('b', 'bl', 'blx', 'bx') or m in CONDS or 'pc' in ops or m.startswith(('adr', 'cb', 'tb', 'it')):
        if m == 'b':
            target = int(ops.split('#')[-1], 16)
            return mov32('r12', target | 1) + asm('bx r12', 0), True
        if m == 'bl':
            target = int(ops.split('#')[-1], 16)
            return mov32('r12', target | 1) + asm('blx r12', 0), False
        if m in CONDS:
            target = int(ops.split('#')[-1], 16)
            far = mov32('r12', target | 1) + asm('bx r12', 0)          # 10 bytes
            skip = asm(f'{CONDS[m]} #{at + 2 + len(far)}', at)            # narrow: over the far branch
            if len(skip) != 2:
                raise ValueError(f'{ins.address:#x}: conditional skip did not encode narrow')
            return skip + far, False
        raise ValueError(f'{ins.address:#x}: cannot relocate {ins.mnemonic} {ops}')
    return raw, False


def trampoline(source, hook_id, entry, spec, at, log_entry):
    ins, size = window(source, entry)
    code = bytearray()
    code += asm('push.w {r0, r1, r2, r3, r12, lr}', at)
    code += asm('mrs r12, apsr', 0)                              # flags survive the logger call
    code += asm('push.w {r12, lr}', 0)                           # 32 bytes in all: sp stays 8-aligned
    code += asm(f'movs r0, #{hook_id}', 0)
    code += asm('add r1, sp, #8', 0)
    value = 0 if spec is None else (spec[0] & 3) | 0x80 | (spec[1] << 8)
    code += mov32('r2', value)
    code += mov32('r12', log_entry)
    code += asm('blx r12', 0)
    code += asm('pop.w {r12, lr}', 0)
    code += asm('msr apsr_nzcvq, r12', 0)
    code += asm('pop.w {r0, r1, r2, r3, r12, lr}', 0)
    ended = False
    for i in ins:
        piece, ended = relocate(source, i, at + len(code))
        code += piece
    if not ended:
        code += mov32('r12', (entry + size) | 1) + asm('bx r12', 0)
    code += bytes(-len(code) % 4)
    return bytes(code), size, [f'{i.mnemonic} {i.op_str}' for i in ins]


def hook_bytes(entry, target):
    if entry % 4 == 0:
        return bytes.fromhex('dff800f0') + struct.pack('<I', target | 1)            # ldr.w pc,[pc,#0]
    return bytes.fromhex('dff804f0') + b'\x00\xbf' + struct.pack('<I', target | 1)  # ldr.w pc,[pc,#4]; nop


def compile_logger(base, logger=HERE / 'log155.c'):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        script = work / 'log.ld'
        script.write_text(LD, encoding='ascii')
        elf = work / 'log.elf'
        command = [build_nka.tool('gcc'), *CFLAGS, '-T', str(script), '-Wl,-q', '-Wl,--gc-sections',
                   f'-Wl,--defsym=BASE={base:#x}', '-Wl,-e,log155_entry', '-Wl,--undefined=log155_entry',
                   '-o', str(elf), str(logger)]
        run = subprocess.run(command, capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError(' '.join(map(str, command)) + '\n' + run.stdout + run.stderr)
        image = build_nka.Elf(elf)
        undefined = undefined_symbols(elf)
    for name in ('.data', '.bss'):
        section = image.section(name)
        if section is not None and section['size']:
            raise ValueError(f'the logger has {name}: the EG image is read-only')
    if undefined:
        raise ValueError(f'unresolved symbols in the logger: {sorted(undefined)}')
    text = image.section('.text')
    if text['addr'] != base:
        raise ValueError('the logger did not land at the append address')
    address = image.symbols['log155_entry']
    if not address & 1:
        raise ValueError('log155_entry is not Thumb')
    return image.bytes('.text'), address


def build(source, logger=HERE / 'log155.c'):
    if b.sha(source) != SOURCE_SHA or binascii.crc_hqx(source, 0):
        raise ValueError('Requires the exact saved S153-TCH image (EG1630WM.BIN)')
    body = source[:-2]
    append_at = (b.BASE + len(body) + 3) & ~3
    logger, log_entry = compile_logger(append_at, logger)
    logger += bytes(-len(logger) % 4)
    at = append_at + len(logger)
    blobs, edits, layout = [logger], [], {}
    for hook_id, entry, name, spec in HOOKS:
        code, size, displaced = trampoline(source, hook_id, entry, spec, at, log_entry)
        into = branches_into(source, entry, size)
        if into:
            raise ValueError(f'{name}: branches into the patched window from {[hex(x) for x in into]}')
        patch = hook_bytes(entry, at)
        if len(patch) > size:
            raise ValueError(f'{name}: patch longer than the displaced window')
        patch += source[entry - b.BASE + len(patch):entry - b.BASE + size]       # keep tail bytes
        original = source[entry - b.BASE:entry - b.BASE + size]
        edits.append(b.Edit(entry - b.BASE, original, patch, f'S155 hook {hook_id} {name}'))
        layout[name] = dict(id=hook_id, entry=hex(entry), trampoline=hex(at), window=size, displaced=displaced,
                            memory=None if spec is None else f'r{spec[0]}+{spec[1]:#x}')
        blobs.append(code)
        at += len(code)
    append = bytes(append_at - (b.BASE + len(body))) + b''.join(blobs)
    image, report = b.apply_patch(source, edits, append, expected_sha256=SOURCE_SHA, base=b.BASE,
                                  capacity=len(body) + len(append))
    if binascii.crc_hqx(image, 0):
        raise ValueError('CRC failed')
    allowed = {e.offset + i for e in edits for i in range(len(e.expected)) if e.expected[i] != e.replacement[i]}
    changed = [i for i, (x, y) in enumerate(zip(body, image[:len(body)])) if x != y]
    if any(i not in allowed for i in changed):
        raise ValueError('Unexpected binary difference')
    report.update(
        step='S155-LOG', source='S153-TCH (EG1630WM)', source_sha256=SOURCE_SHA, sha256=b.sha(image),
        size=len(image), appended_bytes=len(append), logger_bytes=len(logger), log155_entry=hex(log_entry),
        camera_verified=False, ring=dict(address=hex(RING), bytes=0x8000, header_words=32, record_bytes=64,
                                         capacity=510, per_hook_limit=48, magic='S155'),
        hooks=layout, changed_body_bytes=len(changed),
        purpose='record the power-on sequence of the real camera (APPCTL, power SM, MCU status, display/UI '
                'service) for the emulator; passive: reads registers/memory, writes only its own RAM ring',
        unchanged='every WM USB sub-command (FEE0..FEE9) and all other firmware code',
        risk='A wrong byte in a firmware patch can stop the camera from starting. Boot-test in QEMU '
             '(photo_safety_probe.py) before handing it over.',
        rollback='Flash WM (EG1630WM.BIN) or the stock C2.60 package; the update path is untouched.')
    return image, report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--output', type=Path, default=HERE.parent / 'out' / 'usbw' / 'EG1630WN.BIN')
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()
    image, report = build(a.source.read_bytes())
    report['source_path'] = str(a.source.resolve())
    if a.dry_run:
        print(json.dumps({k: report[k] for k in ('sha256', 'appended_bytes', 'changed_body_bytes')}))
        for name, h in report['hooks'].items():
            print(h['id'], h['entry'], h['trampoline'], h['window'], name, h['displaced'])
        return
    if a.output.exists():
        p.error('Refusing to overwrite an existing artifact')
    a.output.write_bytes(image)
    a.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(artifact=str(a.output), sha256=report['sha256'], bytes=len(image),
                          appended=report['appended_bytes'], changed_body_bytes=report['changed_body_bytes'])))


if __name__ == '__main__':
    main()
