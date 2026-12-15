"""Unicorn behavioural bench for the S148-USBW dispatchers (apps/fwpatch/build_usbwrite.py).

The review of 2026-11-15 showed the S145 builder verified only bytes, never behaviour - and shipped
an unreachable write path. The camera session of the same day showed S146's missing piece: the
receive-complete slot +0xC of 0x94FE must acknowledge FEE3 or the transport aborts. This bench RUNS
the emitted Thumb code: the real dispatchers and the real S70R range checker CHK from the image;
only the firmware calls the handlers make are stubbed (bx lr + hook): SETTING_GET, SEND_RESP,
GET_RXBUF, the ARM memcpy, CACHE_CLEAN, and the fallback targets (the S73 0x94FD chain and the
stock 0x94FE F02E handlers), which must be reached untouched for every sub-command not ours.

Checks:
  1  build() reproduces the artifact file byte-for-byte; body differs from S144 in exactly 4 words
  2  FEE4 even func -> refused (0x201D), payload never executes
  3  FEE4 odd RAM func, arg 0 -> runs, return value in the response   (S145: Thumb test broken)
  4  FEE4 func in the image window, arg 0x1234 -> runs, arg passed    (S145: arg 0 impossible)
  5  FEE4 func outside every window -> refused
  6  FEE7 identity -> params [0x2001, 'UWS2', gate, 0, 0]
  7  FEE1 (stock, 0x94FD) -> falls through to the S73 dispatcher, no response of ours
  8  non-32-byte container on 0x94FD -> fallback, no response of ours
  9  FEE3 begin, RAM addr -> returns 1, no response (data phase starts)
 10  FEE3 begin, image-VA addr -> 0x201D (write window excludes the image)
 11  FEE3 begin, gate off -> 0xA001;  len 0 / > 0x8000 -> 0x201D
 12  F02E (stock, 0x94FE begin/rxc) -> falls through to the stock handlers
 13  FEE3 rxc (+0xC): returns 1, no response
 13a FEE3 rxc fills [r2]=GET_RXBUF, [r3]=GET_RXLEN like the stock stub 0x10328582 (S147 did not)
 13b F02E rxc falls to the stock slot with r2/r3 intact
 13c the transport's command-phase check (container_len - 12 <= cap, 0x102e2e34) passes
 14  FEE3 data: copy from the received buffer lands at the target, cache_clean(addr,len), resp OK
 15  FEE3 data with the gate flipped off after begin -> 0xA001, memcpy NOT called (revalidation)
 16  FEE3 data with the addr moved out of the window after begin -> 0x201D, memcpy NOT called

Usage: python -B test_usbwrite.py [EG1630WE.BIN] [EG1630WI.BIN]
"""
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UcError
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE / 'fwpatch'))
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_usbwrite as uw

S144 = Path(sys.argv[1] if len(sys.argv) > 1 else r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN')
S146 = Path(sys.argv[2] if len(sys.argv) > 2 else HERE / 'out' / 'usbw' / 'EG1630WI.BIN')
EG_BASE = 0x10020000
CTX, RX, DST, PAYLOAD, IMGFUNC = 0xC9400000, 0xC9600000, 0xCB000000, 0xC9001000, 0x10172348
STACK, RET = 0xC7800000, 0xC7000000
RXCAP, OUTBUF, OUTLEN = 0x7FFF4, 0xC7900000, 0xC7900004   # stock GET_RXLEN = 0x80080 - 0x8c
THUMB_RET = b'pG'                                  # bx lr
ARM_RET = struct.pack('<I', 0xE12FFF1E)


def make_ctx(sub, param2, param3, length=32):
    return struct.pack('<8I', length, 0, 0, sub, param2, param3, 0, 0)


def main():
    image, report = uw.build(S144.read_bytes())
    layout = {k: int(v, 16) for k, v in report['layout'].items()}

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    mu.mem_map(EG_BASE & ~0xFFFFF, (len(image) + (EG_BASE & 0xFFFFF) + 0xFFFFF) & ~0xFFFFF)
    mu.mem_write(EG_BASE, image)
    mu.mem_map(0x80000000, 0x60000000)             # the whole FEE3 write window + scratch

    st = dict(gate=1, resp=[], cache=[], memcpy=0, marker={})
    R = mu.reg_read

    def ret(v=0):
        mu.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)

    def mark(name):
        st['marker'][name] = st['marker'].get(name, 0) + 1

    def stub_thumb(addr, fn):
        mu.mem_write(addr, THUMB_RET)
        mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: fn(m, a), begin=addr, end=addr + 2)

    def stub_arm(addr, fn):
        mu.mem_write(addr, ARM_RET)
        mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: fn(m, a), begin=addr, end=addr + 4)

    stub_thumb(uw.SETTING_GET & ~1, lambda m, a: ret(st['gate']))
    stub_thumb(uw.SEND_RESP & ~1, lambda m, a: st['resp'].append(
        (R(UC_ARM_REG_R1), list(struct.unpack('<5I', bytes(m.mem_read(R(UC_ARM_REG_R3), 20)))))))
    stub_thumb(uw.GET_RXBUF & ~1, lambda m, a: ret(RX))
    stub_thumb(uw.GET_RXLEN & ~1, lambda m, a: ret(RXCAP))
    stub_arm(uw.MEMCPY, lambda m, a: (m.mem_write(R(UC_ARM_REG_R0),
        bytes(m.mem_read(R(UC_ARM_REG_R1), R(UC_ARM_REG_R2)))),
        st.__setitem__('memcpy', st['memcpy'] + 1), ret(R(UC_ARM_REG_R0))))
    stub_thumb(uw.CACHE_CLEAN & ~1, lambda m, a: (st['cache'].append((R(UC_ARM_REG_R0), R(UC_ARM_REG_R1))), ret(0)))
    stub_thumb(uw.OLD_FD_BEGIN, lambda m, a: mark('old_fd'))
    stub_thumb(uw.STOCK_FE_BEGIN, lambda m, a: mark('stock_fe_begin'))
    stub_thumb(uw.STOCK_FE_RXC, lambda m, a: (mark('stock_fe_rxc'), st.__setitem__(
        'stock_rxc_args', (R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)))))
    stub_thumb(uw.STOCK_FE_DATA, lambda m, a: mark('stock_fe_data'))
    stub_thumb(IMGFUNC, lambda m, a: mark('imgfunc'))
    mu.mem_write(PAYLOAD, b'\x34\x21pG')           # movs r0,#0x55 ; bx lr
    mu.hook_add(UC_HOOK_CODE, lambda m, a, s, u: (mark('payload'), ret(0x55)), begin=PAYLOAD, end=PAYLOAD + 4)

    def on_unmapped(m, access, address, size_, value, ud):
        print(f'UNMAPPED pc={R(UC_ARM_REG_PC):#x} addr={address:#x}')
        return False

    mu.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)

    def run(handler, ctx):
        mu.mem_write(CTX, ctx)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_R0, 0x111)         # opaque usb
        mu.reg_write(UC_ARM_REG_R1, CTX)
        mu.mem_write(OUTBUF, bytes(8))             # transport out-pointers, zeroed as 0x102e2e2a does
        mu.reg_write(UC_ARM_REG_R2, OUTBUF)
        mu.reg_write(UC_ARM_REG_R3, OUTLEN)
        mu.reg_write(UC_ARM_REG_LR, RET)
        mu.emu_start(layout[handler] | 1, RET, count=2_000_000)
        return R(UC_ARM_REG_R0)

    results = {}

    def case(name, handler, ctx, gate=None):
        if gate is not None:
            st['gate'] = gate
        st['resp'].clear()
        before = dict(st['marker'])
        r0 = run(handler, ctx)
        st['gate'] = 1
        results[name] = dict(r0=r0, resp=list(st['resp']), marker=dict(st['marker'])),
        results[name][0]['marker_delta'] = {k: v - before.get(k, 0) for k, v in results[name][0]['marker'].items()}
        results[name] = results[name][0]
        return results[name]

    fd, feb, fer, fed = 'fd_begin2', 'fe_begin2', 'fe_rxc2', 'fe_data2'
    FEE1, FEE3, FEE4, FEE7, F02E = 0xFEE1, 0xFEE3, 0xFEE4, 0xFEE7, 0xF02E

    case('even', fd, make_ctx(FEE4, PAYLOAD, 0))
    case('odd0', fd, make_ctx(FEE4, PAYLOAD | 1, 0))
    case('imgwin', fd, make_ctx(FEE4, IMGFUNC | 1, 0x1234))
    case('nowhere', fd, make_ctx(FEE4, 0x50000001, 0))
    case('probe', fd, make_ctx(FEE7, 0, 0))
    case('stockfd', fd, make_ctx(FEE1, 0, 0))
    case('shortfd', fd, make_ctx(FEE4, PAYLOAD | 1, 0, length=16))
    case('begin_ok', feb, make_ctx(FEE3, DST, 0x20))
    case('begin_img', feb, make_ctx(FEE3, 0x10100000, 0x20))
    case('begin_gate', feb, make_ctx(FEE3, DST, 0x20), gate=0)
    case('begin_len0', feb, make_ctx(FEE3, DST, 0))
    case('begin_big', feb, make_ctx(FEE3, DST, 0x9000))
    case('stockfe', feb, make_ctx(F02E, 0, 0))
    case('rxc_fee3', fer, make_ctx(FEE3, DST, 0x20))
    st['rxc_out'] = struct.unpack('<2I', bytes(mu.mem_read(OUTBUF, 8)))
    case('rxc_stock', fer, make_ctx(F02E, 0, 0))

    mu.mem_write(RX, bytes(range(0x40)))
    mu.mem_write(DST, b'\xEE' * 0x40)
    case('data_ok', fed, make_ctx(FEE3, DST, 0x20))
    data_ok_dst = bytes(mu.mem_read(DST, 0x40))
    memcpy_after_ok = st['memcpy']

    case('data_gate', fed, make_ctx(FEE3, DST, 0x20), gate=0)
    case('data_moved', fed, make_ctx(FEE3, 0x50000000, 0x20))
    return image, report, layout, results, st, data_ok_dst, memcpy_after_ok, mu


if __name__ == '__main__':
    image, report, layout, r, st, dst, memcpy_ok, mu = main()
    checks = []

    def check(name, ok):
        checks.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name)

    def resp_of(name):
        return r[name]['resp'][0][1] if r[name]['resp'] else None

    s144 = S144.read_bytes()
    changed_words = sum(1 for a, b in zip(struct.unpack(f'<{(len(s144) - 2) // 4}I', s144[:-2]),
                                          struct.unpack(f'<{(len(s144) - 2) // 4}I', image[:len(s144) - 2]))
                        if a != b)
    check('1 rebuild == artifact file, 4 body words changed',
          image == S146.read_bytes() and changed_words == 4)

    check('2 even func refused', r['even']['r0'] == 0 and resp_of('even')[0] == 0x201D
          and r['even']['marker_delta'].get('payload', 0) == 0)
    check('3 odd func, arg 0, return in response', r['odd0']['r0'] == 0
          and resp_of('odd0')[0] == 0x2001 and resp_of('odd0')[2] == 0x55)
    check('4 image-window func, arg passes', resp_of('imgwin')[0] == 0x2001
          and resp_of('imgwin')[2] == 0x1234 and r['imgwin']['marker_delta'].get('imgfunc', 0) >= 1)
    check('5 func outside windows refused', resp_of('nowhere')[0] == 0x201D)
    check('6 FEE7 identity', resp_of('probe')[:3] == [0x2001, uw.MAGIC, 1] and r['probe']['r0'] == 0)
    check('7 FEE1 falls to the S73 chain', r['stockfd']['marker_delta'].get('old_fd', 0) >= 1
          and not r['stockfd']['resp'])
    check('8 short container falls back', r['shortfd']['marker_delta'].get('old_fd', 0) >= 1
          and not r['shortfd']['resp'])
    check('9 FEE3 begin ok -> 1, no response', r['begin_ok']['r0'] == 1 and not r['begin_ok']['resp'])
    check('10 FEE3 begin image VA refused', r['begin_img']['r0'] == 0 and resp_of('begin_img')[0] == 0x201D)
    check('11 gate/len failures', resp_of('begin_gate')[0] == 0xA001 and resp_of('begin_len0')[0] == 0x201D
          and resp_of('begin_big')[0] == 0x201D)
    check('12 F02E falls to the stock begin/rxc', r['stockfe']['marker_delta'].get('stock_fe_begin', 0) >= 1
          and not r['stockfe']['resp'])
    check('13 FEE3 rxc acknowledges', r['rxc_fee3']['r0'] == 1 and not r['rxc_fee3']['resp'])
    check('13a FEE3 rxc fills [r2]=GET_RXBUF, [r3]=GET_RXLEN (stock stub 0x10328582)',
          st['rxc_out'] == (RX, RXCAP))
    # transport 0x102e2e34..0x102e2e40: container_len - 12 must be <= [r3], else 0x2007 and no begin
    check('13c transport command-phase check passes (32 - 12 <= cap)', 32 - 12 <= st['rxc_out'][1])
    check('13b F02E rxc falls to stock, r2/r3 intact', r['rxc_stock']['marker_delta'].get('stock_fe_rxc', 0) >= 1
          and st.get('stock_rxc_args') == (OUTBUF, OUTLEN))
    check('14 FEE3 data copies + cache clean', r['data_ok']['r0'] == 0
          and dst[:0x20] == bytes(range(0x20)) and dst[0x20:] == b'\xEE' * 0x20
          and (DST, 0x20) in st['cache'] and resp_of('data_ok')[0] == 0x2001 and st['memcpy'] == memcpy_ok == 1)
    check('15 data gate revalidation', resp_of('data_gate')[0] == 0xA001 and st['memcpy'] == 1)
    check('16 data window revalidation', resp_of('data_moved')[0] == 0x201D and st['memcpy'] == 1)
    print('record 2 (0x94FF) words:', [hex(struct.unpack_from('<I', image, a - EG_BASE)[0])
                                       for a in (uw.OP_TABLE + 2 * 0x1c + 0x10, uw.OP_TABLE + 2 * 0x1c + 0x14)])
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        if not ok:
            print('  detail', n, r.get(n.split()[0].lower(), ''))
    print(f"{len(checks) - len(failed)}/{len(checks)} passed")
    sys.exit(1 if failed else 0)
