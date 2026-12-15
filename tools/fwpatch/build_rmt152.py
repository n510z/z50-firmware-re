# SPDX-License-Identifier: GPL-3.0-or-later
"""S152-RMT: see the camera screen and press its keys from the PC, on top of the exact S148-USBW
image (apps/out/usbw/EG1630WI.BIN).

What it adds to the Nikon service channel (FEE0..FEE4/FEE7 of S144/S148 keep working untouched):

  FEE6  0x94FD  screen_info(index)            four words of live display-controller geometry
  FEE5  0x94FF  screen_read(sel|col|row, first_row, rows)   one decimated slice of a display plane
  FEE8  0x94FD  key(mask0, mask1, mask2, op|dials)   press/release bits of the live key state

Three operation-table words change; everything else is appended at the tail of the image:

  record 0 (0x94FD) begin +0x10 : S148 fd_begin2 -> fd_begin3   (FEE6, FEE8, else fd_begin2)
  record 2 (0x94FF) begin +0x10 : S70R ff_begin  -> ff_begin3    (FEE5, else the S70R FEE0 begin)
  record 2 (0x94FF) data  +0x14 : S70R ff_data   -> ff_data3     (FEE5, else the S70R FEE0 data)

The handlers themselves are C (rmt152.c) compiled at the append address with the project's
arm-none-eabi-gcc, the way build_nka.py builds the firmware-side NKA loader; only the three
sub-command dispatchers are hand-written Thumb, because they must leave r2/r3 - the transport's
out-pointers - untouched on the fall-through path (the S147 lesson).

Screen: the handler reads the display controller (0x20144000) itself and derives every plane base,
stride and row count from the registers it is scanning out right now, so a request can only reach a
real frame buffer; the request itself carries no address. The slice is staged in the transport
receive buffer and sent with the same call the stock FEE0 read uses.

Keys: the handler changes only the requested bits of the CURRENT key state 0xc25565e8 (where the
stock codec puts a decoded MCU frame and NKA applications read it) and hands the codec's own message
0xc18db06c = {0, &state} to the stock family-2 handler 0x101acc7b, which copies the state into the
key service and notifies the interface task. On the camera (2026-11-16) exactly this, done by hand
with S148 FEE3 + FEE4, opened and closed the menu. Revision 1 (EG1630WK) built a zero frame through
the codec instead, which would have reset words 8/9 (3 / 0x10000 on the camera) to 2 / 0.

Revision 2 also fixes the transport object: the response and data calls get the container (r1), as
in every camera-verified S70R/S148 handler. EG1630WK passed r0, and the camera aborted FEE6 with
HRESULT 0x800703E3 (it kept working).

Checks here: exact S148 sha256, the three operation-table words as expected, the S148 0x94FE
records still in place, no undefined symbol and no .data/.bss in the compiled blob, CRC-16 == 0 and
no body byte changed except those three words. Behaviour: apps/test_remote.py (Unicorn).

RISK: a wrong byte in a firmware patch can leave the camera unable to start. Roll back by flashing
S148 (EG1630WI.BIN) or the stock C2.60 package; the update path itself is untouched.

Usage: python -B build_rmt152.py [--source ../out/usbw/EG1630WI.BIN] [--output ../out/usbw/EG1630WL.BIN]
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
import build_nka                                    # read-only: the project's gcc wrapper
import build_z50 as b                               # read-only: patch helpers
from build_usbwrite import dispatch2_code           # read-only: the fall-through dispatcher shape

SOURCE = HERE.parent / 'out' / 'usbw' / 'EG1630WI.BIN'
SOURCE_SHA = '11e4ec2479de6061ac94127063c8c6be94179c89a8d85e17549bec7c0fddd180'
OP_TABLE = 0x11387fe0
SLOT_FD_BEGIN = OP_TABLE + 0 * 0x1c + 0x10
SLOT_FF_BEGIN = OP_TABLE + 2 * 0x1c + 0x10
SLOT_FF_DATA = OP_TABLE + 2 * 0x1c + 0x14
EXPECT = {SLOT_FD_BEGIN: 0x11e18609,                # S148 fd_begin2 (FEE4 call / FEE7 identity)
          SLOT_FF_BEGIN: 0x11e13d69,                # S70R 0x94FF begin dispatcher (FEE0)
          SLOT_FF_DATA: 0x11e13d99}                 # S70R 0x94FF data dispatcher (FEE0)
KEEP = {OP_TABLE + 1 * 0x1c + 0x0c: 0x11e18681,     # S148 0x94FE receive-complete
        OP_TABLE + 1 * 0x1c + 0x10: 0x11e18651,     # S148 0x94FE begin (FEE3 write)
        OP_TABLE + 1 * 0x1c + 0x14: 0x11e186b1}     # S148 0x94FE data
CODE_SCREEN, CODE_INFO, CODE_KEY = 0xFEE5, 0xFEE6, 0xFEE8
CFLAGS = ['-mcpu=cortex-a7', '-mthumb', '-mfloat-abi=soft', '-Os', '-ffreestanding', '-fno-builtin',
          '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections',
          '-fno-strict-aliasing', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function']
LD = '''SECTIONS {
  . = BASE;
  .text : { *(.text*) *(.rodata*) }
  .data : { *(.data*) }
  .bss (NOLOAD) : { *(.bss*) *(COMMON) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.ARM.attributes) *(.note*) }
}
'''
HANDLERS = ('rmt_screen_begin', 'rmt_screen_data', 'rmt_screen_info', 'rmt_key')


def compile_handlers(base):
    """-> (code bytes linked at base, {handler: address with the Thumb bit})."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        script = work / 'rmt.ld'
        script.write_text(LD, encoding='ascii')
        elf = work / 'rmt.elf'
        command = [build_nka.tool('gcc'), *CFLAGS, '-T', str(script), '-Wl,-q', '-Wl,--gc-sections',
                   f'-Wl,--defsym=BASE={base:#x}', '-Wl,-e,rmt_key',
                   *[f'-Wl,--undefined={name}' for name in HANDLERS],
                   '-o', str(elf), str(HERE / 'rmt152.c')]
        run = subprocess.run(command, capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError(' '.join(map(str, command)) + '\n' + run.stdout + run.stderr)
        image = build_nka.Elf(elf)
        undefined = undefined_symbols(elf)
    for name in ('.data', '.bss'):
        section = image.section(name)
        if section is not None and section['size']:
            raise ValueError(f'the handlers have {name}: the EG image is read-only')
    if undefined:
        raise ValueError(f'unresolved symbols in the handlers: {sorted(undefined)}')
    text = image.section('.text')
    if text['addr'] != base:
        raise ValueError('the handler blob did not land at the append address')
    missing = [h for h in HANDLERS if h not in image.symbols]
    if missing:
        raise ValueError(f'missing handler symbols: {missing}')
    addresses = {h: image.symbols[h] for h in HANDLERS}
    for name, address in addresses.items():
        if not address & 1 or not base <= (address & ~1) < base + text['size']:
            raise ValueError(f'{name} is not Thumb code inside the blob ({address:#x})')
    return image.bytes('.text'), addresses


def undefined_symbols(path):
    """Names of SHN_UNDEF symbols with a name - a call to libgcc or memset would show up here."""
    data = Path(path).read_bytes()
    shoff, = struct.unpack_from('<I', data, 0x20)
    entsize, count, strndx = struct.unpack_from('<3H', data, 0x2e)
    raw = [struct.unpack_from('<10I', data, shoff + i * entsize) for i in range(count)]
    out = set()
    for section in raw:
        if section[1] != 2:                         # SHT_SYMTAB
            continue
        strings = raw[section[6]]
        for at in range(section[4], section[4] + section[5], 16):
            name, _value, _size, _info, _other, shndx = struct.unpack_from('<IIIBBH', data, at)
            if name and shndx == 0:
                end = data.index(b'\0', strings[4] + name)
                out.add(data[strings[4] + name:end].decode())
    return out


def build(source):
    if b.sha(source) != SOURCE_SHA or binascii.crc_hqx(source, 0):
        raise ValueError('Requires the exact saved S148-USBW image (EG1630WI.BIN)')
    for address, expected in {**EXPECT, **KEEP}.items():
        found = struct.unpack_from('<I', source, address - b.BASE)[0]
        if found != expected:
            raise ValueError(f'Unexpected operation-table word at {address:#x}: '
                             f'{found:#x}, expected {expected:#x}')

    body = source[:-2]
    append_at = (b.BASE + len(body) + 3) & ~3
    code, handler = compile_handlers(append_at)
    code += bytes(-len(code) % 4)
    layout = {name: address for name, address in handler.items()}
    blobs = [code]

    def emit(name, factory):
        address = append_at + sum(map(len, blobs))
        layout[name] = address | 1
        blob = factory(address)
        blobs.append(blob + bytes(-len(blob) % 4))

    emit('fd_begin3', lambda at: dispatch2_code(at, [(CODE_INFO, handler['rmt_screen_info'] & ~1),
                                                     (CODE_KEY, handler['rmt_key'] & ~1)],
                                                EXPECT[SLOT_FD_BEGIN] & ~1))
    emit('ff_begin3', lambda at: dispatch2_code(at, [(CODE_SCREEN, handler['rmt_screen_begin'] & ~1)],
                                                EXPECT[SLOT_FF_BEGIN] & ~1))
    emit('ff_data3', lambda at: dispatch2_code(at, [(CODE_SCREEN, handler['rmt_screen_data'] & ~1)],
                                               EXPECT[SLOT_FF_DATA] & ~1))

    append = bytes(append_at - (b.BASE + len(body))) + b''.join(blobs)
    edits = [b.Edit(address - b.BASE, EXPECT[address].to_bytes(4, 'little'),
                    layout[name].to_bytes(4, 'little'), f'rmt152: {name}')
             for address, name in ((SLOT_FD_BEGIN, 'fd_begin3'), (SLOT_FF_BEGIN, 'ff_begin3'),
                                   (SLOT_FF_DATA, 'ff_data3'))]
    image, report = b.apply_patch(source, edits, append, expected_sha256=SOURCE_SHA, base=b.BASE,
                                  capacity=len(body) + len(append))
    if binascii.crc_hqx(image, 0):
        raise ValueError('CRC failed')
    allowed = {e.offset + i for e in edits for i in range(4)}
    if any(x != y and i not in allowed for i, (x, y) in enumerate(zip(body, image[:len(body)]))):
        raise ValueError('Unexpected binary difference')
    report.update(
        step='S152-RMT', revision=2, supersedes='EG1630WK (revision 1)', source='S148-USBW', source_sha256=SOURCE_SHA, sha256=b.sha(image),
        size=len(image), appended_bytes=len(append), camera_verified=False,
        handler_bytes=len(code), layout={k: hex(v) for k, v in layout.items()},
        operation_records={'0x94FD begin': hex(SLOT_FD_BEGIN), '0x94FF begin': hex(SLOT_FF_BEGIN),
                           '0x94FF data': hex(SLOT_FF_DATA),
                           '0x94FE untouched': 'record 1, S148-USBW FEE3 write path'},
        sub_commands={
            hex(CODE_INFO): '0x94FD screen_info(param2 = index 0..3): four words of the live display '
                            'controller 0x20144000 - OSD enable/format/size/stride, OSD colour and '
                            'alpha bases, live-view enable/format/size/bank, live Y and UV bases',
            hex(CODE_SCREEN): '0x94FF screen_read(param2 = selector | col_step << 8 | row_step << 16, '
                              'param3 = first row, param4 = rows): one slice of a display plane, '
                              'decimated by col_step/row_step (1, 2, 4 or 8), up to 32 KiB; selector '
                              '0 = OSD colour (4 bytes per pixel pair), 1 = OSD alpha, 2 = live Y, '
                              '3 = live UV. Plane bases, strides and row counts come from the '
                              'registers only, never from the request; staged in the transport '
                              'receive buffer and sent as FEE0 does. Response: bytes, groups per '
                              'row, rows, bytes per group',
            hex(CODE_KEY): '0x94FD key(param2/3/4 = bit masks for key-state words 0/1/2, param5 = '
                           'op | sub-dial << 8 | main-dial << 16, op 1 = press (OR the masks, set '
                           'the signed dial deltas in words 4/5), 2 = release (clear the masks, zero '
                           'the dials)): changes the live state 0xc25565e8 in place, checks that the '
                           'codec message 0xc18db06c is {0, 0xc25565e8} and gives it to the stock '
                           'family-2 handler 0x101acc7b. Response: state words 0, 1, 2 and the '
                           'message address',
        },
        key_bits='state word and mask per key: docs/04-USB-RU.md section 8.3; the bench runs the '
                 'stock codec to confirm every mask comes out of the raw MCU frame offset of '
                 'docs/KEYMAP-Z50-RU.md minus 8',
        camera_evidence={
            'transport object': 'r1 (container): what S70R/S148 pass; r0 in revision 1 aborted FEE6',
            'display registers': 'read with FEE2 on 2026-11-16: OSD 720x480 format 0x00030006, '
                                 'colour stride 1440, alpha stride 720; live 720x404 bank 0 stride 768',
            'key path': 'S148 FEE3 (state | menu bit) + FEE4(0x101acc7b, 0xc18db06c) from the PTP '
                        'task: store 0xc1f94b84 took the bit, the OSD buffers flipped, a second '
                        'press flipped them back; camera kept answering',
            'this build': 'not flashed yet'},
        gate=f'setting({0x158e:#x}) == 1 (movie mode), re-checked in every slot as S70R/S148 do',
        unchanged='FEE0/FEE1/FEE2 reads, FEE3 write, FEE4 call, FEE7 identity and the stock F02E '
                  'upload all reach their previous handlers; exactly three operation-table words '
                  'differ from S148-USBW',
        risk='A wrong byte in a firmware patch can leave the camera unable to start. The screen '
             'handler only reads; the key handler writes nothing but the key state the stock codec '
             'itself writes and calls the stock family-2 handler from the PTP task, which was '
             'done by hand on the camera with S148 FEE3 + FEE4.',
        rollback='Flash S148 (EG1630WI.BIN) or the stock C2.60 package; the update path is untouched.')
    return image, report


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--output', type=Path, default=HERE.parent / 'out' / 'usbw' / 'EG1630WL.BIN')
    a = p.parse_args()
    image, report = build(a.source.read_bytes())
    report['source_path'] = str(a.source.resolve())
    a.output.parent.mkdir(parents=True, exist_ok=True)
    if a.output.exists():
        p.error('Refusing to overwrite an existing artifact')
    a.output.write_bytes(image)
    a.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(artifact=str(a.output), sha256=report['sha256'], bytes=len(image),
                          handler_bytes=report['handler_bytes'], layout=report['layout'])))


if __name__ == '__main__':
    main()
