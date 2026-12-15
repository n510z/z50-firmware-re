"""Mock-camera test for apps/usb/z50_console.py - the review of 2026-11-15 showed the console was
never run against anything, and it misparsed every response ((code, params) read as a flat tuple).

The mock implements exactly the transport semantics of z50_ptp.WpdCamera as observed on the camera
(S69/S70R lineage): send/write return (response_code, response_params) with the handler status in
params[0]; FEE2 returns four words; FEE3 lands bytes in RAM; a VDLAB 2 bridge mailbox sits armed and
executes IDENT/PEEK/INFO/LOG between the write and the first poll.

Checks:
  1  info   - both identities printed, no TypeError (the S145 console crashed here)
  2  words  - 4 words printed from mock memory
  3  modes  - 30 rows parsed and printed
  4  read   - file gets real bytes (the S145 console wrote 0 bytes)
  5  read --bulk - FEE0 path
  6  write  - FEE3 lands in memory, readback printed, --yes enforced
  7  call   - return value parsed
  8  bridge - discovery through the STATE[3] cell, bident/binfo/bpeek/blog round trips
  9  status - the full pipeline in one command
 10  bridge absent - clean error, not a traceback
"""
import contextlib
import io
import struct
import sys
import types
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / 'usb'))
import z50_console as zc

MB = 0xCB000000
PTP_OK = 0x2001


class MockCam:
    armed = True
    calls = []

    def __init__(self):
        self.mem = {}
        self.seq = 0
        # the mode table at the RAM-mapped image VA (S144 open-gate row 0: 3216x2160, 144M)
        row = struct.pack('<7I', 0x08700C90, 30000, 0x000F0001, 0, 15 << 16 | 1, 144000000, 120000000)
        for r in range(30):
            self.poke(zc.TABLE_VA + r * zc.RECORD, row)
        self.poke(0xC180A7E8, struct.pack('<4I', 0xC1E00000, 0x1234, 0x5678, 0))
        if MockCam.armed:
            self.poke(zc.BR_CELL, struct.pack('<I', MB))
            self.poke(MB, struct.pack('<4I', zc.BR_MAGIC, 0, 0, 0))

    # -- flat paged memory ------------------------------------------------
    def poke(self, addr, data):
        for off in range(0, len(data), 0x1000):
            page, sub = (addr + off) & ~0xFFF, (addr + off) & 0xFFF
            chunk = data[off:off + 0x1000]
            self.mem.setdefault(page, bytearray(0x1000))[sub:sub + len(chunk)] = chunk

    def peek(self, addr, n):
        out = bytearray()
        for off in range(0, n, 0x1000):
            page, sub = (addr + off) & ~0xFFF, (addr + off) & 0xFFF
            out += self.mem.get(page, bytearray(0x1000))[sub:sub + min(0x1000, n - off)]
        return bytes(out)

    def word(self, addr):
        return struct.unpack('<I', self.peek(addr, 4))[0]

    # -- transport -------------------------------------------------------
    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def device_info(self):
        return dict(model='Z 50', version='C2.60 0.76', serial='000000')

    def send(self, opcode, params=()):
        self.calls.append(('send', opcode, params))
        code, p2 = params[0], params[1]
        if opcode == 0x94FD and code == zc.FEE1:
            return PTP_OK, (0x2001, zc.S70R_MAGIC, 1, 0, 0)
        if opcode == 0x94FD and code == zc.FEE7:
            return PTP_OK, (0x2001, zc.USBW_MAGIC, 1, 0, 0)
        if opcode == 0x94FD and code == zc.FEE2:
            return PTP_OK, (0x2001,) + struct.unpack('<4I', self.peek(p2, 16))
        if opcode == 0x94FD and code == zc.FEE4:
            return PTP_OK, (0x2001, 0, 0x55AA, 0, 0)
        return PTP_OK, (0x2001, 0, 0, 0, 0)

    def read(self, opcode, params=()):
        self.calls.append(('read', opcode, params))
        return self.peek(params[1], params[2]), (PTP_OK, (0x2001, 0, 0, 0, 0))

    def write(self, opcode, params, data):
        self.calls.append(('write', opcode, params, len(data)))
        assert opcode == 0x94FE and params[0] == zc.FEE3
        self.poke(params[1], data)
        if params[1] == MB + 4:                     # seq written LAST: the "app task" runs now
            self.bridge_exec()
        return PTP_OK, (0x2001, 0, 0, 0, 0)

    # -- the VDLAB 2 app task, between the seq write and the first poll ---
    def bridge_exec(self):
        cmd = self.word(MB + 0x0C)
        arg = [self.word(MB + 0x10 + 4 * i) for i in range(4)]
        status, res, data = 0x201D, [0, 0, 0, 0], b''
        if cmd == zc.B_ident:
            status, res = zc.BR_OK, [zc.BR_MAGIC, 2, 0xCCA459CC, 0]
        elif cmd == zc.B_peek:
            status, res = zc.BR_OK, list(struct.unpack('<4I', self.peek(arg[0], 16)))
        elif cmd == zc.B_info:
            status, res = zc.BR_OK, [1, 0xCCA459CC, 0, 0xC1E00000]
        elif cmd == zc.B_log:
            data = b'VDLAB 2\r\nBRIDGE ARMED\r\nLADDER MAX 3840X2160\r\n'
            status, res = zc.BR_OK, [len(data), 0, 0, 0]
        elif cmd == zc.B_setting:
            status, res = zc.BR_OK, [1 if arg[0] == 0x158E else 0, 0, 0, 0]
        self.poke(MB + 0x20, struct.pack('<6I', status, *res, len(data)))
        if data:
            self.poke(MB + 0x38, data)
        self.poke(MB + 8, struct.pack('<I', self.word(MB + 4)))          # ack = seq


CURRENT = MockCam()          # one camera across commands: memory writes must persist


def run(console_args, armed=True):
    global CURRENT
    if armed != MockCam.armed:
        MockCam.armed = armed
        CURRENT = MockCam()  # rebuilt with/without the armed mailbox
    out, err = io.StringIO(), io.StringIO()
    zc.WpdCamera = lambda: CURRENT
    argv = sys.argv
    sys.argv = ['z50_console.py'] + console_args
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = 0
            try:
                zc.main()
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else 1
                if isinstance(e.code, str):
                    err.write(e.code + '\n')
    finally:
        sys.argv = argv
    return out.getvalue() + err.getvalue(), code


if __name__ == '__main__':
    checks = []

    def check(name, ok):
        checks.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name)

    text, code = run(['info'])
    check('1 info identities', code == 0 and 'S70R' in text and '0x32535755' in text
          and 'S146-USBW present' in text)

    text, code = run(['words', 'C180A7E8', '4'])
    check('2 words', code == 0 and 'C180A7E8: C1E00000 00001234 00005678 00000000' in text)

    text, code = run(['modes'])
    check('3 modes 30 rows', code == 0 and '0: 3216x2160 TS= 30000 GOP=15/1 max=144M' in text
          and ' 29:' in text)

    out_file = Path(__file__).parent / 'out' / 'mock_read.bin'
    text, code = run(['read', 'C180A7E8', '16', str(out_file)])
    check('4 read file', code == 0 and out_file.exists() and len(out_file.read_bytes()) == 16
          and out_file.read_bytes().startswith(struct.pack('<I', 0xC1E00000)))
    out_file.unlink()

    text, code = run(['read', 'C180A7E8', '8', '--bulk'])
    check('5 read --bulk', code == 0 and '8 bytes' in text)

    text, code = run(['write', 'D038CBE0', 'hex:000F0F00'])
    check('6a write needs --yes', code != 0 and 'would write' in text)
    text, code = run(['write', 'D038CBE0', 'hex:000F0F00', '--yes'])
    cam_ok = run(['words', 'D038CBE0', '1'])[0]
    check('6b write lands + readback', code == 0 and 'readback: 000F0F00' in text
          and '000F0F00' in cam_ok)

    text, code = run(['call', 'C9001001', '5', '--yes'])
    check('7 call return', code == 0 and 'return 0x55aa' in text)

    text, code = run(['bident'])
    check('8a bident', code == 0 and 'magic 0x314c4456' in text and 'version 2' in text)
    text, code = run(['binfo'])
    check('8b binfo', code == 0 and 'og_selected=1' in text and '0xcca459cc' in text)
    text, code = run(['bpeek', 'C180A7E8'])
    check('8c bpeek', code == 0 and 'C180A7E8: C1E00000' in text)
    text, code = run(['blog'])
    check('8d blog', code == 0 and 'LADDER MAX 3840X2160' in text)
    text, code = run(['bsetting', '158E'])
    check('8e bsetting', code == 0 and 'setting 0x158e = 1' in text)

    text, code = run(['status'])
    check('9 status pipeline', code == 0 and 'Z 50' in text and 'bridge: VDLAB 2 mailbox' in text
          and 'og=1' in text and ('live encoder: not recording' in text or 'live encoder:' in text))

    text, code = run(['binfo'], armed=False)
    check('10 no bridge -> clean error', code != 0 and 'bridge not armed' in text)

    failed = [n for n, ok in checks if not ok]
    print(f"{len(checks) - len(failed)}/{len(checks)} passed")
    sys.exit(1 if failed else 0)
