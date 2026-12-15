# SPDX-License-Identifier: GPL-3.0-or-later
"""Z50 USB console: full camera control over the Nikon service channel (0x94FD/FE/FF, FEE0..FEE7).

Transport: emulator/tools/z50_usb/z50_ptp.py (Windows WPD, read-only import). Camera USB = MTP,
movie mode selected for anything gated. Every cam.send()/cam.write() returns (response_code,
response_params); the handler's own status is params[0] and the data words are params[1:5].

Two layers:
  raw firmware ops   FEE0/FEE1/FEE2 (reads) work on the S70R-lineage firmware already on the
                     camera; FEE3 (RAM write, 0x94FE) / FEE4 (call, 0x94FD) / FEE7 (identity)
                     need S148-USBW (apps/fwpatch/build_usbwrite.py -> out/usbw/EG1630WI.BIN, camera-
                     verified 2026-11-15; S146/S147 broke the +0xC rx-buffer slot and wedged on writes).
  VDLAB 2 bridge     with the VDLAB 2 app running and its USB screen open, `b*` commands drive
                     the camera through the app task mailbox: ident/live/peek/poke/group/ladder/
                     table/run/log/info/read/write/settings. No hex editing on the camera.

  python -B z50_console.py status                # everything at a glance (model, builds, bridge)
  python -B z50_console.py words 106459CC 16     # 32-bit words (FEE2, 4 per request)
  python -B z50_console.py read C180A7E8 1000 out.bin [--bulk]
  python -B z50_console.py write D038CBE0 hex:000F0F00 --yes   # FEE3, <=32 KiB per request
  python -B z50_console.py call 10172348 5 --yes                # FEE4 (Thumb: bit 0 set)
  python -B z50_console.py modes                  # the live video mode table (30 rows)
  python -B z50_console.py binfo | blive | bpeek ADDR | bpoke ADDR VAL --yes | bgroup 0 200
  python -B z50_console.py bladder 3840 2160 --yes | bladder off | btable | brun X.NKA --yes
  python -B z50_console.py blog | bread ADDR LEN [out.bin] | bwrite ADDR hex:... --yes
"""
import argparse
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools/z50_usb')
from z50_ptp import WpdCamera, PtpError, PTP_OK

FEE0, FEE1, FEE2, FEE3, FEE4, FEE7 = 0xFEE0, 0xFEE1, 0xFEE2, 0xFEE3, 0xFEE4, 0xFEE7
TABLE_VA, ROWS, RECORD = 0x106459CC, 30, 0x1C
USBW_MAGIC = 0x32535755                                    # 'UWS2' of S146-USBW
S70R_MAGIC = 0x53373052                                    # 'S70R' identity of S144
# VDLAB 2 bridge mailbox (apps/vdlab/vdlab.c): published in the loader STATE[3] cell while armed
BR_CELL, BR_MAGIC = 0xD0395EEC, 0x314C4456                 # 'VDL1'
BR_OK = 0x2001
B_ident, B_live, B_peek, B_poke, B_group, B_ladder = 0, 1, 2, 3, 4, 5
B_table, B_run, B_log, B_info, B_read, B_write, B_setting = 6, 7, 8, 9, 10, 11, 12
GROUP_NAME = ('4K HIGH', '4K NORM/LOW', 'FHD HIGH', 'FHD NORM/LOW')


class ConsoleError(RuntimeError):
    pass


# ---------------------------------------------------------------- transport helpers
def _ok(resp, what):
    """resp = (code, params); the handler status is params[0]. Returns params."""
    code, params = resp
    if code != PTP_OK:
        raise PtpError(code, params)
    if not params:
        raise ConsoleError(f'{what}: empty response')
    if params[0] != 0x2001:
        raise ConsoleError(f'{what}: status 0x{params[0]:04X} ' + {0xA001: '(movie gate)', 0x201D: '(bad parameter)'}.get(params[0], ''))
    return params


def words_block(cam, addr, count):
    """count 32-bit words through FEE2 (4 words per request), returns bytes."""
    out = b''
    for i in range(0, count, 4):
        n = min(4, count - i)
        params = _ok(cam.send(0x94FD, (FEE2, addr + 4 * i, 0, 0, 0)), f'FEE2 at {addr + 4 * i:#x}')
        for w in params[1:1 + n]:
            out += struct.pack('<I', w)
    return out


def read_words(cam, addr, count):
    data = words_block(cam, addr, count)
    return list(struct.unpack(f'<{len(data) // 4}I', data))


def write_bytes(cam, addr, data):
    """FEE3 through the 0x94FE data-to-camera phase; <= 32 KiB per request."""
    off = 0
    while off < len(data):
        part = data[off:off + 0x8000]
        _ok(cam.write(0x94FE, (FEE3, addr + off, len(part), 0, 0), part), f'FEE3 at {addr + off:#x}')
        off += len(part)


# ---------------------------------------------------------------- bridge (VDLAB 2 app)
def bridge_find(cam):
    """Locate the armed mailbox through the publish cell; returns its address."""
    cell = read_words(cam, BR_CELL, 1)[0]
    if not 0x80000000 <= cell < 0xD1000000:
        raise ConsoleError('bridge not armed (cell empty): open the USB screen in VDLAB 2 on the camera')
    magic, seq, ack, _cmd = read_words(cam, cell, 4)
    if magic != BR_MAGIC:
        raise ConsoleError(f'bridge cell points to stale data ({cell:#x}, magic {magic:#x}); reopen the USB screen')
    return cell


def bridge_cmd(cam, mb, cmd, args=(0, 0, 0, 0), data=b'', timeout=15.0):
    """Play the PC side of the mailbox protocol; returns (status, res[4], length, data)."""
    write_bytes(cam, mb + 0x0C, struct.pack('<5I', cmd, *args))       # cmd + arg[4]
    write_bytes(cam, mb + 0x20, bytes(0x24))                           # status..length = 0
    if data:
        write_bytes(cam, mb + 0x38, data)
    seq = read_words(cam, mb + 4, 1)[0]
    write_bytes(cam, mb + 4, struct.pack('<I', seq + 1))               # seq LAST
    deadline = time.time() + timeout
    while time.time() < deadline:
        magic, s, ack = read_words(cam, mb, 3)
        if magic != BR_MAGIC:
            raise ConsoleError('bridge disappeared (app left the USB screen?)')
        if ack == seq + 1:
            break
        time.sleep(0.1)
    else:
        raise ConsoleError(f'bridge timeout on command {cmd} (app busy or stopped)')
    status, *res = read_words(cam, mb + 0x20, 5)[:5]
    length = read_words(cam, mb + 0x34, 1)[0]
    payload = words_block(cam, mb + 0x38, (length + 3) // 4)[:length] if length else b''
    return status, res, length, payload


def bridge(cam, a, cmd, args=(0, 0, 0, 0), data=b'', yes=False, timeout=15.0):
    if yes and not a.yes:
        kind = {B_poke: 'poke', B_ladder: 'ladder apply', B_run: 'run', B_write: 'write'}.get(cmd)
        if kind:
            raise ConsoleError(f'would {kind}; add --yes to do it')
    return bridge_cmd(cam, bridge_find(cam), cmd, args, data, timeout)


# ---------------------------------------------------------------- raw commands
def cmd_info(cam, a):
    info = cam.device_info()
    print('model:', info.get('model'), ' fw:', info.get('version'), ' serial:', info.get('serial'))
    for name, code in (('FEE1 S70R/S144 identity', FEE1), ('FEE7 S146-USBW identity', FEE7)):
        try:
            params = _ok(cam.send(0x94FD, (code, 0, 0, 0, 0)), name)
            print(f'{name}: magic {params[1]:#010x} gate {params[2]}')
            if code == FEE7 and params[1] == USBW_MAGIC:
                print('  -> S146-USBW present: write (FEE3) and call (FEE4) available')
        except (PtpError, ConsoleError) as e:
            print(f'{name}: {e} (needs S146-USBW)' if code == FEE7 else f'{name}: {e}')


def cmd_status(cam, a):
    cmd_info(cam, a)
    try:
        print('mode table row 0:', end=' ')
        row = struct.unpack('<7I', words_block(cam, TABLE_VA, 7))
        print(f'{row[0] & 0xFFFF}x{row[0] >> 16} TS={row[1]} GOP={row[4] >> 16}/{row[4] & 0xFFFF}'
              f' max={row[5] // 1000000}M avg={row[6] // 1000000}M')
    except PtpError as e:
        print('mode table: ', e)
    try:
        mb = bridge_find(cam)
        print(f'bridge: VDLAB 2 mailbox at {mb:#x}')
        status, res, _l, _d = bridge_cmd(cam, mb, B_info)
        print(f'  og={res[0]} table={res[1]:#x} prm1={res[2]:#x} encptr={res[3]:#x}')
        status, res, _l, _d = bridge_cmd(cam, mb, B_live)
        if status == BR_OK:
            print(f'  live encoder: {res[1]}x{res[2]} (block {res[0]:#x})')
        else:
            print('  live encoder: not recording (ptr 0)')
    except ConsoleError as e:
        print('bridge:', e)


def cmd_words(cam, a):
    data = words_block(cam, a.addr, a.count)
    for i in range(0, len(data), 16):
        part = data[i:i + 16]
        chunk = struct.unpack(f'<{len(part) // 4}I', part)
        print(f'{a.addr + i:08X}: ' + ' '.join(f'{w:08X}' for w in chunk))


def cmd_read(cam, a):
    if a.bulk:
        data, resp = cam.read(0x94FF, (FEE0, a.addr, a.length, 0, 0))
        _ok(resp, 'FEE0')
    else:
        data = words_block(cam, a.addr, (a.length + 3) // 4)[:a.length]
    if a.out:
        Path(a.out).write_bytes(data)
    print(f'{len(data)} bytes{" -> " + a.out if a.out else ""} (first 16: {data[:16].hex()})')


def payload_bytes(spec):
    if spec.lower().startswith('hex:'):
        return bytes.fromhex(spec[4:].replace(' ', ''))
    return Path(spec).read_bytes()


def cmd_write(cam, a):
    data = payload_bytes(a.payload)
    if not a.yes:
        raise ConsoleError(f'would write {len(data)} bytes to {a.addr:#x}; add --yes to do it')
    write_bytes(cam, a.addr, data)
    back = read_words(cam, a.addr, min(4, (len(data) + 3) // 4))
    print(f'wrote {len(data)} bytes to {a.addr:#x}; readback: ' + ' '.join(f'{w:08X}' for w in back))


def cmd_call(cam, a):
    if not a.yes:
        raise ConsoleError(f'would call {a.addr:#x} with r0={a.arg:#x}; add --yes to do it')
    params = _ok(cam.send(0x94FD, (FEE4, a.addr, a.arg, 0, 0)), 'FEE4')
    print(f'status 0x{params[0]:04X} return {params[2]:#x} ({params[2]})')


def cmd_modes(cam, a):
    print('live video mode table 0x106459CC (rows of 0x1C): W x H, TS, DUR, 0, GOP N/M, max, avg')
    data = words_block(cam, TABLE_VA, ROWS * RECORD // 4)
    for r in range(ROWS):
        w = struct.unpack_from('<7I', data, r * RECORD)
        mark = '' if w[3] == 0 else ' *'
        print(f'  {r:2d}: {w[0] & 0xFFFF:4d}x{w[0] >> 16:4d} TS={w[1]:6d} GOP={w[4] >> 16}/{w[4] & 0xFFFF}'
              f' max={w[5] // 1000000:3d}M avg={w[6] // 1000000:3d}M{mark}')


# ---------------------------------------------------------------- bridge commands
def cmd_bident(cam, a):
    status, res, _l, _d = bridge(cam, a, B_ident)
    print(f'status {status:#x} magic {res[0]:#x} version {res[1]} table {res[2]:#x}')


def cmd_binfo(cam, a):
    status, res, _l, _d = bridge(cam, a, B_info)
    print(f'og_selected={res[0]} table={res[1]:#x} prm1_armed={res[2]} enc_params_ptr={res[3]:#x}')


def cmd_blive(cam, a):
    status, res, length, data = bridge(cam, a, B_live)
    if status != BR_OK:
        print(f'not recording (enc params ptr {res[0]:#x})')
        return
    print(f'live: {res[1]}x{res[2]} block {res[0]:#x}: ' + ' '.join(f'{w:08x}' for w in struct.unpack('<8I', data)))


def cmd_bpeek(cam, a):
    status, res, _l, _d = bridge(cam, a, B_peek, (a.addr, 0, 0, 0))
    print(f'{a.addr:08X}: ' + ' '.join(f'{w:08X}' for w in res) + f'  (status {status:#x})')


def cmd_bpoke(cam, a):
    status, _res, _l, _d = bridge(cam, a, B_poke, (a.addr, a.value, 0, 0), yes=True)
    print(f'poke {a.addr:#x} = {a.value:#x}: status {status:#x}')


def cmd_bgroup(cam, a):
    status, _res, _l, _d = bridge(cam, a, B_group, (a.group, a.mbit, a.gop, 0))
    print(f'group {a.group} ({GROUP_NAME[a.group] if a.group < 4 else "?"}) max {a.mbit} Mbit gopidx {a.gop}: '
          f'status {status:#x} (0xA001 = table not writable)')


def cmd_bladder(cam, a):
    if a.off:
        status, _r, _l, _d = bridge(cam, a, B_ladder, (0, 0, 0, 0), yes=True)
        print(f'ladder off: status {status:#x} (PRM1 disarmed)')
        return
    status, _r, _l, _d = bridge(cam, a, B_ladder, (a.w, a.h, 0, 0), yes=True)
    print(f'ladder apply {a.w}x{a.h}: status {status:#x} (0xA001 = OG frame size not selected / size unfit);'
          ' now record ~5 s and check blive')


def cmd_btable(cam, a):
    status, _r, length, data = bridge(cam, a, B_table)
    if status != BR_OK or length != ROWS * RECORD:
        raise ConsoleError(f'table copy failed: status {status:#x} length {length}')
    for r in range(ROWS):
        w = struct.unpack_from('<7I', data, r * RECORD)
        print(f'  {r:2d}: {w[0] & 0xFFFF:4d}x{w[0] >> 16:4d} TS={w[1]:6d} GOP={w[4] >> 16}/{w[4] & 0xFFFF}'
              f' max={w[5] // 1000000:3d}M avg={w[6] // 1000000:3d}M')


def cmd_brun(cam, a):
    name = a.name.encode('ascii')[:12]
    status, res, _l, _d = bridge(cam, a, B_run, data=name + b'\0', yes=True, timeout=60.0)
    r = res[0] if res[0] < 0x80000000 else res[0] - 0x100000000
    print(f'run {name.decode("ascii")}: status {status:#x} entry result {r} ({res[0]:#x}); freed')


def cmd_blog(cam, a):
    status, _r, length, data = bridge(cam, a, B_log)
    print(f'--- VDLAB.TXT tail ({length} of {_r[0]} bytes) ---')
    sys.stdout.write(data.decode('ascii', 'replace'))


def cmd_bread(cam, a):
    status, _r, length, data = bridge(cam, a, B_read, (a.addr, a.length, 0, 0))
    if status != BR_OK:
        raise ConsoleError(f'read refused: status {status:#x} (window: image + RAM, word aligned)')
    if a.out:
        Path(a.out).write_bytes(data)
    print(f'{length} bytes from {a.addr:#x} (first 16: {data[:16].hex()})')


def cmd_bwrite(cam, a):
    data = payload_bytes(a.payload)
    if len(data) > 0x600 or len(data) & 3:
        raise ConsoleError('bridge write: 4-byte aligned, up to 0x600 bytes (split bigger writes)')
    status, _r, _l, _d = bridge(cam, a, B_write, (a.addr, len(data), 0, 0), data=data, yes=True)
    print(f'bridge wrote {len(data)} bytes to {a.addr:#x}: status {status:#x}')


def cmd_bsetting(cam, a):
    status, res, _l, _d = bridge(cam, a, B_setting, (a.id, 0, 0, 0))
    print(f'setting {a.id:#x} = {res[0]} ({res[0]:#x})  [0x158e = movie gate]')


# ---------------------------------------------------------------- main
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)

    def hexaddr(s):
        return int(s, 16)

    sub.add_parser('status').set_defaults(fn=cmd_status)
    sub.add_parser('info').set_defaults(fn=cmd_info)

    w = sub.add_parser('words')
    w.add_argument('addr', type=hexaddr)
    w.add_argument('count', type=int, nargs='?', default=4)
    w.set_defaults(fn=cmd_words)

    r = sub.add_parser('read')
    r.add_argument('addr', type=hexaddr)
    r.add_argument('length', type=int)
    r.add_argument('out', nargs='?')
    r.add_argument('--bulk', action='store_true', help='FEE0 single data phase (hung once on camera, S76)')
    r.set_defaults(fn=cmd_read)

    wr = sub.add_parser('write')
    wr.add_argument('addr', type=hexaddr)
    wr.add_argument('payload', help='file.bin or hex:AABBCCDD')
    wr.add_argument('--yes', action='store_true')
    wr.set_defaults(fn=cmd_write)

    c = sub.add_parser('call')
    c.add_argument('addr', type=hexaddr, help='entry address (bit 0 set = Thumb)')
    c.add_argument('arg', type=hexaddr, nargs='?', default=0)
    c.add_argument('--yes', action='store_true')
    c.set_defaults(fn=cmd_call)

    sub.add_parser('modes').set_defaults(fn=cmd_modes)

    bi = sub.add_parser('bident'); bi.set_defaults(fn=cmd_bident)
    binf = sub.add_parser('binfo'); binf.set_defaults(fn=cmd_binfo)
    bl = sub.add_parser('blive'); bl.set_defaults(fn=cmd_blive)
    bp = sub.add_parser('bpeek'); bp.add_argument('addr', type=hexaddr); bp.set_defaults(fn=cmd_bpeek)
    bpo = sub.add_parser('bpoke'); bpo.add_argument('addr', type=hexaddr)
    bpo.add_argument('value', type=hexaddr); bpo.add_argument('--yes', action='store_true'); bpo.set_defaults(fn=cmd_bpoke)
    bg = sub.add_parser('bgroup'); bg.add_argument('group', type=int, choices=range(4))
    bg.add_argument('mbit', type=int); bg.add_argument('gop', type=int, nargs='?', default=0); bg.set_defaults(fn=cmd_bgroup)
    bla = sub.add_parser('bladder'); bla.add_argument('w', type=int, nargs='?')
    bla.add_argument('h', type=int, nargs='?'); bla.add_argument('--off', action='store_true')
    bla.add_argument('--yes', action='store_true'); bla.set_defaults(fn=cmd_bladder)
    bt = sub.add_parser('btable'); bt.set_defaults(fn=cmd_btable)
    br = sub.add_parser('brun'); br.add_argument('name', help='8.3 file name in A:\\')
    br.add_argument('--yes', action='store_true'); br.set_defaults(fn=cmd_brun)
    blo = sub.add_parser('blog'); blo.set_defaults(fn=cmd_blog)
    brd = sub.add_parser('bread'); brd.add_argument('addr', type=hexaddr)
    brd.add_argument('length', type=int); brd.add_argument('out', nargs='?'); brd.set_defaults(fn=cmd_bread)
    bwr = sub.add_parser('bwrite'); bwr.add_argument('addr', type=hexaddr)
    bwr.add_argument('payload'); bwr.add_argument('--yes', action='store_true'); bwr.set_defaults(fn=cmd_bwrite)
    bs = sub.add_parser('bsetting'); bs.add_argument('id', type=hexaddr); bs.set_defaults(fn=cmd_bsetting)

    a = p.parse_args()
    with WpdCamera() as cam:
        try:
            a.fn(cam, a)
        except (ConsoleError, PtpError) as e:
            raise SystemExit(str(e))


if __name__ == '__main__':
    main()
