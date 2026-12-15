# SPDX-License-Identifier: GPL-3.0-or-later
"""S147-USBW: RAM write (FEE3) and remote call (FEE4) over the Nikon service channel, on top of the
exact open-gate S144 image. Camera-tested 2026-11-15 (S146): FEE7/FEE4 on 0x94FD work, reads work,
the bridge mailbox is discovered - but the FEE3 data phase died: the transport's receive-complete
goes through operation record 1 slot +0xC (0x1053d683 -> 0x10347bf4), which looks the sub-command up
in the SUB-command table; FEE3 is not there, so it returns 0 and the transaction aborts (WPD
0x802A0006) before the +0x14 data handler ever runs. Stock F02E proves the shape: begin (+0x10)
returns 1 to accept the receive, +0xC just says "consumed" (return 1), +0x14 does GET_RXBUF ->
memcpy(0x1017306c, ARM) -> response.

Patches (four operation-table words total):

  record 0 (0x94FD) begin +0x10 : 0x11e1591d -> fd_begin2
      FEE4  call(func = param2, arg = param3) in the PTP task; func odd + in CALL_RANGES, arg free.
      FEE7  identity probe, ungated (magic 'UWS2' + gate). Everything else -> the S73 dispatcher.
  record 1 (0x94FE) begin +0x10 : stock 0x1053d693 -> fe_begin2
      FEE3: gate + window + length, return 1 (receive accepted), as stock F02E begin does.
  record 1 (0x94FE) rxc    +0x0C : stock 0x1053d683 -> fe_rxc2        [S147 fix, S148 shape]
      FEE3: replicate the stock +0xC stub 0x10328582 exactly: fetch the received buffer and
      length (GET_RXBUF 0x10419810 / GET_RXLEN 0x10419824) INTO THE CALLER'S OUT-POINTERS (r2/r3)
      and return 1. S147 returned 1 without filling r2/r3 and the transport wedged on garbage
      (every later operation failed with WPD 0x802A0006). The +0x14 handler still does the copy.
  record 1 (0x94FE) data   +0x14 : stock 0x1053d699 -> fe_data2
      FEE3: revalidate everything (S70R lesson), GET_RXBUF -> ARM memcpy 0x1017306c (the stock F02E
      copy function) -> dsb sy + cache_clean -> response.
  record 2 (0x94FF) : NOT touched. FEE0/FEE1/FEE2 keep working exactly as in S144/S70R.

Write window (FEE3): RAM 0x80000000..0xD1000000 (main RAM, the RAM image copy with the mode table,
PRM1, loader/app heap). Call window (FEE4 func): image 0x10020000..0x12000000 + RAM.

S145 -> S146 fixes (review 2026-11-15): correct operation records; Thumb test via LSRS #1 + BCC;
call arg unchecked. S146 -> S147: the +0xC receive-complete slot (found on the camera).

Checks: exact S144 sha256, the four operation-table words as expected, CRC-16 == 0, no body bytes
changed except those four words. Behavioural: test_usbwrite.py runs the emitted dispatchers in
Unicorn against the real CHK. Rollback: flash stock/S144 again.

Usage: python -B build_usbwrite.py [--source EG1630WE.BIN] [--output out/usbw/EG1630WH.BIN]
"""
import argparse
import binascii
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_z50 as b                              # read-only use of the project's patch helpers
from build_diag_s20 import call
from video_profiles_lab import assemble, constant

SOURCE = Path(r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN')
SOURCE_SHA = '96947f380e678103cd72a81688df9f5f619a87ea8a877a97df17da63875ae7ac'
OP_TABLE = 0x11387fe0
# operation records (dumped from the S144 image): rec0 = 0x94FD, rec1 = 0x94FE, rec2 = 0x94FF
SLOT_FD_BEGIN = OP_TABLE + 0x00 * 0x1c + 0x10
SLOT_FE_BEGIN = OP_TABLE + 0x01 * 0x1c + 0x10
SLOT_FE_RXC = OP_TABLE + 0x01 * 0x1c + 0x0c
SLOT_FE_DATA = OP_TABLE + 0x01 * 0x1c + 0x14
OLD_FD_BEGIN = 0x11e1591c                          # S73-lineage 0x94FD dispatcher (manifest)
STOCK_FE_BEGIN, STOCK_FE_RXC, STOCK_FE_DATA = 0x1053d692, 0x1053d682, 0x1053d698
PATCH_POINTS = {SLOT_FD_BEGIN: OLD_FD_BEGIN | 1, SLOT_FE_BEGIN: STOCK_FE_BEGIN | 1,
                SLOT_FE_RXC: STOCK_FE_RXC | 1, SLOT_FE_DATA: STOCK_FE_DATA | 1}
KEEP_POINTS = {OP_TABLE + 2 * 0x1c + 0x10: 0x11e13d69, OP_TABLE + 2 * 0x1c + 0x14: 0x11e13d99}

GATE_SETTING = 0x158e                               # movie-mode predicate, as S70R
CODE_WRITE, CODE_CALL, CODE_PROBE = 0xFEE3, 0xFEE4, 0xFEE7
MAX_LEN = 0x8000
OK, ERR_GATE, ERR_PARAM = 0x2001, 0xA001, 0x201D
SETTING_GET = 0x10172412
SEND_RESP = 0x1041998a
GET_RXBUF = 0x10419810                              # () -> received-data buffer (F02E path)
GET_RXLEN = 0x10419824                              # () -> received length (the stock +0xC stub)
MEMCPY = 0x1017306c                                 # ARM memcpy - the one stock F02E itself uses
CACHE_CLEAN = 0x101db011                            # Thumb cache_clean(addr, len)
CHK = 0x11e13a80                                    # the S70R range checker, already in the image
MAGIC = 0x32535755                                  # 'UWS2' - this build's identity
VERSION = 148                                       # reported by FEE7 param[3]

# half-open (lo, hi); the write window deliberately excludes the image VA window
WRITE_RANGES = ((0x80000000, 0xc0000000), (0xc0000000, 0xd1000000))
CALL_RANGES = ((0x10020000, 0x12000000),) + WRITE_RANGES


def ranges_bytes(ranges):
    return b''.join(struct.pack('<2I', lo, hi) for lo, hi in ranges) + struct.pack('<2I', 0, 0)


def pad4(blob):
    return blob + bytes(-len(blob) % 4)


def gate_code():
    return (f"movs r3,#0;movs r1,#0;movs r2,#0;"
            f"{constant('r0', GATE_SETTING)}{call(SETTING_GET)}")


def write_begin_code(at, ranges_at):
    """FEE3 begin on 0x94FE: validate only; return 1 so the camera starts the receive phase."""
    return assemble(f'''
        push {{r4,r5,r6,r7,lr}};sub sp,#0x24;mov r4,r1;
        ldr r5,[r4,#0x10];ldr r6,[r4,#0x14];
        movs r0,#0;str r0,[sp,#8];str r0,[sp,#0xc];str r0,[sp,#0x10];
        str r0,[sp,#0x14];str r0,[sp,#0x18];
        {gate_code()}mov r7,r0;cmp r7,#1;bne gatefail;
        cmp r6,#0;beq parmfail;
        {constant('r0', MAX_LEN)}cmp r6,r0;bhi parmfail;
        mov r0,r5;mov r1,r6;{constant('r2', ranges_at)}{call(CHK)}
        cmp r0,#0;beq parmfail;
        movs r0,#1;add sp,#0x24;pop {{r4,r5,r6,r7,pc}};
        gatefail:{constant('r0', ERR_GATE)}str r0,[sp,#8];str r7,[sp,#0xc];
        str r5,[sp,#0x10];b send;
        parmfail:{constant('r0', ERR_PARAM)}str r0,[sp,#8];str r5,[sp,#0xc];
        str r6,[sp,#0x10];
        send:mov r0,r4;{constant('r1', OK)}movs r2,#5;add r3,sp,#8;movs r7,#0;str r7,[sp];
        {call(SEND_RESP)}
        movs r0,#0;add sp,#0x24;pop {{r4,r5,r6,r7,pc}};''', at)


def write_data_code(at, ranges_at):
    """FEE3 data phase on 0x94FE: revalidate (S70R lesson), copy the received buffer, cache clean."""
    return assemble(f'''
        push {{r4,r5,r6,r7,lr}};sub sp,#0x24;mov r4,r1;
        ldr r5,[r4,#0x10];ldr r6,[r4,#0x14];
        movs r0,#0;str r0,[sp,#8];str r0,[sp,#0xc];str r0,[sp,#0x10];
        str r0,[sp,#0x14];str r0,[sp,#0x18];
        {gate_code()}cmp r0,#1;bne gatefail;
        cmp r6,#0;beq parmfail;
        {constant('r0', MAX_LEN)}cmp r6,r0;bhi parmfail;
        mov r0,r5;mov r1,r6;{constant('r2', ranges_at)}{call(CHK)}
        cmp r0,#0;beq parmfail;
        {call(GET_RXBUF)}mov r7,r0;cmp r0,#0;beq parmfail;
        mov r0,r5;mov r1,r7;mov r2,r6;{constant('r12', MEMCPY)}blx r12;
        dsb sy;
        mov r0,r5;mov r1,r6;{constant('r3', CACHE_CLEAN)}blx r3;
        {constant('r0', OK)}str r0,[sp,#8];movs r2,#0;b send;
        gatefail:{constant('r0', ERR_GATE)}str r0,[sp,#8];movs r2,#1;b send;
        parmfail:{constant('r0', ERR_PARAM)}str r0,[sp,#8];movs r2,#1;
        send:str r2,[sp];mov r0,r4;{constant('r1', OK)}movs r2,#5;add r3,sp,#8;
        {call(SEND_RESP)}
        movs r0,#0;add sp,#0x24;pop {{r4,r5,r6,r7,pc}};''', at)


def call_begin_code(at, ranges_at):
    """FEE4 on 0x94FD: call(param2, param3) in the PTP task; func odd + in CALL_RANGES, arg free."""
    return assemble(f'''
        push {{r4,r5,r6,r7,lr}};sub sp,#0x24;mov r4,r1;
        ldr r5,[r4,#0x10];ldr r6,[r4,#0x14];
        movs r0,#0;str r0,[sp,#8];str r0,[sp,#0xc];str r0,[sp,#0x10];
        str r0,[sp,#0x14];str r0,[sp,#0x18];
        {gate_code()}mov r7,r0;cmp r7,#1;bne gatefail;
        movs r0,r5;lsrs r0,#1;bcc parmfail;         /* func bit 0 must be set (Thumb) */
        mov r0,r5;subs r0,#1;movs r1,#4;{constant('r2', ranges_at)}{call(CHK)}
        cmp r0,#0;beq parmfail;
        mov r0,r6;mov r12,r5;blx r12;
        str r0,[sp,#0x10];
        {constant('r0', OK)}str r0,[sp,#8];movs r2,#0;b send;
        gatefail:{constant('r0', ERR_GATE)}str r0,[sp,#8];str r7,[sp,#0xc];movs r2,#1;b send;
        parmfail:{constant('r0', ERR_PARAM)}str r0,[sp,#8];str r5,[sp,#0xc];movs r2,#1;
        send:str r2,[sp];mov r0,r4;{constant('r1', OK)}movs r2,#5;add r3,sp,#8;
        {call(SEND_RESP)}
        movs r0,#0;add sp,#0x24;pop {{r4,r5,r6,r7,pc}};''', at)


def dispatch2_code(at, targets, fallback):
    """targets: [(code, handler)] - exact matches only, everything else goes to the old handler."""
    checks = ''.join(f"{constant('r3', code)}cmp r2,r3;beq own{i};" for i, (code, _) in enumerate(targets))
    branches = ''.join(f"own{i}:pop {{r2,r3}};{constant('r12', target | 1)}bx r12;"
                       for i, (_, target) in enumerate(targets))
    return assemble(f'push {{r2,r3}};ldr r2,[r1];cmp r2,#32;bne stock;'
                    f'ldrh r2,[r1,#0xc];{checks}'
                    f"stock:pop {{r2,r3}};{constant('r12', fallback | 1)}bx r12;{branches}", at)


def build(source):
    if b.sha(source) != SOURCE_SHA or binascii.crc_hqx(source, 0):
        raise ValueError('Requires the exact saved S144 decoded EG')
    for address, expected in PATCH_POINTS.items():
        if struct.unpack_from('<I', source, address - b.BASE)[0] != expected:
            raise ValueError(f'Unexpected operation table word at {address:#x}')
    for address, expected in KEEP_POINTS.items():
        if struct.unpack_from('<I', source, address - b.BASE)[0] != expected:
            raise ValueError(f'0x94FF record changed at {address:#x}; refusing to patch over it')

    body = source[:-2]
    append_at = (b.BASE + len(body) + 3) & ~3
    write_ranges_at = append_at
    call_ranges_at = write_ranges_at + len(ranges_bytes(WRITE_RANGES))
    code_at = call_ranges_at + len(ranges_bytes(CALL_RANGES))
    blobs = []
    layout = {'write_ranges': write_ranges_at, 'call_ranges': call_ranges_at}

    def emit(name, factory):
        address = code_at + sum(map(len, blobs))
        layout[name] = address
        blobs.append(pad4(factory(address)))

    emit('write_begin', lambda at: write_begin_code(at, write_ranges_at))
    emit('write_data', lambda at: write_data_code(at, write_ranges_at))
    emit('rxc_stub', lambda at: assemble(
        # the stock +0xC stub 0x10328582, shape for shape: fill the transport's out-pointers
        f'push {{r4,r5,r6,lr}};mov r4,r3;mov r5,r2;'
        f'{call(GET_RXBUF)}str r0,[r5];'
        f'{call(GET_RXLEN)}str r0,[r4];'
        f'movs r0,#1;pop {{r4,r5,r6,pc}};', at))
    emit('call_begin', lambda at: call_begin_code(at, call_ranges_at))
    emit('probe', lambda at: assemble(
        f'push {{r4,lr}};sub sp,#0x20;mov r4,r1;'
        f'movs r0,#0;str r0,[sp,#8];str r0,[sp,#0xc];str r0,[sp,#0x10];str r0,[sp,#0x14];str r0,[sp,#0x18];'
        f"{constant('r0', OK)}str r0,[sp,#8];{constant('r0', MAGIC)}str r0,[sp,#0xc];"
        f'{gate_code()}str r0,[sp,#0x10];{constant("r0", VERSION)}str r0,[sp,#0x14];movs r0,#0;str r0,[sp];'
        f"mov r0,r4;{constant('r1', OK)}movs r2,#5;add r3,sp,#8;{call(SEND_RESP)}"
        f'movs r0,#0;add sp,#0x20;pop {{r4,pc}};', at))
    emit('fd_begin2', lambda at: dispatch2_code(at, [(CODE_CALL, layout['call_begin']),
                                                     (CODE_PROBE, layout['probe'])],
                                                OLD_FD_BEGIN))
    emit('fe_begin2', lambda at: dispatch2_code(at, [(CODE_WRITE, layout['write_begin'])],
                                                STOCK_FE_BEGIN))
    emit('fe_rxc2', lambda at: dispatch2_code(at, [(CODE_WRITE, layout['rxc_stub'])],
                                              STOCK_FE_RXC))
    emit('fe_data2', lambda at: dispatch2_code(at, [(CODE_WRITE, layout['write_data'])],
                                               STOCK_FE_DATA))

    append = (bytes(append_at - (b.BASE + len(body))) + ranges_bytes(WRITE_RANGES)
              + ranges_bytes(CALL_RANGES) + b''.join(blobs))
    edits = [
        b.Edit(address - b.BASE, expected.to_bytes(4, 'little'),
               (layout[name] | 1).to_bytes(4, 'little'), f'usbwrite: {name}')
        for (address, expected), name in zip(PATCH_POINTS.items(),
                                             ('fd_begin2', 'fe_begin2', 'fe_rxc2', 'fe_data2'))
    ]
    image, report = b.apply_patch(source, edits, append, expected_sha256=SOURCE_SHA, base=b.BASE,
                                  capacity=len(body) + len(append))
    if binascii.crc_hqx(image, 0):
        raise ValueError('CRC failed')
    allowed = {e.offset + i for e in edits for i in range(4)}
    if any(x != y and i not in allowed for i, (x, y) in enumerate(zip(body, image[:len(body)]))):
        raise ValueError('Unexpected binary difference')
    report.update(
        step='S148-USBW', source='S144', source_sha256=SOURCE_SHA, sha256=b.sha(image), size=len(image),
        appended_bytes=len(append), camera_verified=False,
        layout={k: hex(v) for k, v in layout.items()},
        operation_records={'0x94FD begin': hex(SLOT_FD_BEGIN), '0x94FE begin': hex(SLOT_FE_BEGIN),
                           '0x94FE rxc (+0xC)': hex(SLOT_FE_RXC), '0x94FE data': hex(SLOT_FE_DATA),
                           '0x94FF untouched': 'record 2, S70R FEE0 read path'},
        sub_commands={hex(CODE_WRITE): '0x94FE write_mem param2/param3: begin validates and returns 1, '
                                       '+0xC fills the rx buffer/length out-pointers as the stock stub '
                                       '0x10328582 does, +0x14 revalidates, GET_RXBUF -> memcpy -> dsb '
                                       '+ cache_clean -> response',
                      hex(CODE_CALL): '0x94FD call(param2 Thumb func, param3 r0), movie gate + '
                                      'image-or-RAM window for func, arg unchecked, runs in the PTP task',
                      hex(CODE_PROBE): '0x94FD identity: magic UWS2, gate value, build number in '
                                       f'param[3] ({VERSION}), ungated'},
        write_ranges=[[hex(a), hex(c)] for a, c in WRITE_RANGES],
        call_ranges=[[hex(a), hex(c)] for a, c in CALL_RANGES],
        gate=f'setting({GATE_SETTING:#x}) == 1 via {SETTING_GET:#x} (as S70R)',
        unchanged='FEE0/FEE1/FEE2, the S73 override chain on 0x94FD and the stock F02E upload on '
                  '0x94FE go through their previous handlers; exactly four operation-table words '
                  'differ from S144',
        s146_defect='camera 2026-11-15: the transport receive-complete slot +0xC of 0x94FE (stock '
                    '0x1053d683 -> 0x10347bf4) looks the sub-command up in the sub-command table, '
                    'returns 0 for unknown codes and aborts the transaction (WPD 0x802A0006) before '
                    'the +0x14 data handler; S147 hooks +0xC to acknowledge FEE3 receives',
        s147_defect='camera 2026-11-15: acknowledging with a bare "return 1" left the transport '
                    'out-pointers (r2/r3) unfilled and the USB session wedged; S148 fills them '
                    'exactly as the stock stub does (GET_RXBUF/GET_RXLEN)',
        rollback='Re-flash the stock firmware or S144; the update path itself is untouched.')
    return image, report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--output', type=Path, default=HERE.parent / 'out' / 'usbw' / 'EG1630WI.BIN')
    a = p.parse_args()
    image, report = build(a.source.read_bytes())
    report['source_path'] = str(a.source.resolve())
    a.output.parent.mkdir(parents=True, exist_ok=True)
    if a.output.exists():
        p.error('Refusing to overwrite an existing artifact')
    a.output.write_bytes(image)
    a.output.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(artifact=str(a.output), sha256=report['sha256'], bytes=len(image),
                          layout=report['layout'])))


if __name__ == '__main__':
    main()
