"""Unicorn bench for ENCTEST (apps/enctest/enctest.c).

Real: the application's code and the S144 image's own encoder-size hooks (b.w islands at 0x10293602/06 ->
0x11e1691c / 0x11e1695c ACT check -> PRM1 stubs 0x11e15c08 / 0x11e15dc8) on a Cortex-A7 model with the MMU on and
a camera-like translation table. Model: loader services, keys (scripted, one step per tk_dly_tsk), RAM, malloc
that refuses blocks above 21 MiB.
Checks: APPLY clears the 0x55-filled block, writes width/height and the magic; OFF clears the magic; the native
hooks give the applied size with 'OGT1' + 'PRM1', else 3216 x 2160 (OG); not OG: width 3840 but the height
hook still takes PRM1 (no ACT check in the image) - the reason for the OFF warning.
Usage: python -B test_enctest.py [EG1630WE.BIN] [SNAKE.NKA]
"""
import struct, sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UcError
from unicorn.arm_const import *

EG_PATH = sys.argv[1] if len(sys.argv) > 1 else r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN'
NKA_PATH = sys.argv[2] if len(sys.argv) > 2 else r'Z:\proshivka\mv10\apps\out\enctest\SNAKE.NKA'
EG_BASE = 0x10020000
APP, API, STUBS, HEAP = 0xC8000010, 0xC7000000, 0xC7100000, 0xCA000000
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
EXIT, STACK = 0xC7100F80, 0xC7400000
P, ACT, OGT1, PRM1 = 0xD038C000, 0xD0395EC4, 0x3154474F, 0x314D5250
FIELDS = ['version', 'size', 'malloc', 'free', 'memcpy', 'bzero', 'cache_clean_inval', 'cache_clean', 'cache_inval',
          'tk_cre_tsk', 'tk_sta_tsk', 'tk_dly_tsk', 'tk_ext_tsk', 'tk_exd_tsk', 'file_path', 'file_open', 'file_read',
          'file_write', 'file_close', 'settings_get', 'buttons', 'disp_lcd', 'keymap', 'keymap_count', 'log',
          'stop_request', 'touch']
KEYBIT = dict(UP=(0, 5), DOWN=(0, 4), LEFT=(0, 6), RIGHT=(0, 7), OK=(1, 0), MENU=(1, 15))
SCRIPT = ['RIGHT', 'RIGHT', 'DOWN', 'OK',        # size 3456x2304, APPLY
          'DOWN', 'OK',                          # OFF
          'UP', 'OK', 'MENU']                    # APPLY again (stays armed), exit
APPLY_STEP, OFF_STEP = 4, 6                      # script step reached right after each OK


def main(act=OGT1):
    eg = open(EG_PATH, 'rb').read()
    nka = open(NKA_PATH, 'rb').read()
    magic, hdr, ver, image_size, bss, entry, reloc_off, reloc_count = struct.unpack_from('<IHHIIIII', nka, 0)
    image = bytearray(nka[hdr:hdr + image_size])
    for i in range(reloc_count):
        site, = struct.unpack_from('<I', image, reloc_off + 4 * i)
        struct.pack_into('<I', image, site, struct.unpack_from('<I', image, site)[0] + APP)
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    mu.mem_map(EG_BASE & ~0xFFFFF, (len(eg) + (EG_BASE & 0xFFFFF) + 0xFFFFF) & ~0xFFFFF)
    mu.mem_write(EG_BASE, eg)
    mu.mem_map(0x80000000, 0x80000000)
    mu.mem_map(0x20000000, 0x00200000)
    mu.mem_write(APP, bytes(image) + bytes(bss))
    for at, v in ((0x2110, 1), (0x2200, 0x30006), (0x2204, 480 << 16 | 720), (0x2440, COLOR), (0x24C0, ALPHA),
                  (0x2500, 1440), (0x2540, 720)):
        mu.mem_write(LCD + at, struct.pack('<I', v))
    mu.mem_write(P, b'\x55' * 0x1000)                       # uninitialised fill, as on the camera
    mu.mem_write(ACT, struct.pack('<I', act))
    for at, v in ((0xC1D77218, 0x0002), (0xC1D7722C, 0xD78E2800), (0xC1D77230, 3 << 26), (0xC1D7723C, 0xF5553400),
                  (0xC1D77244, 0xF6D0E400)):
        mu.mem_write(at, struct.pack('<I', v))
    stub, table = {}, b''
    for k, name in enumerate(FIELDS):
        value = {'version': 1, 'size': 4 * len(FIELDS), 'buttons': KEYS, 'disp_lcd': LCD, 'keymap': 0, 'keymap_count': 0,
                 'stop_request': STOP, 'touch': TOUCH}.get(name)
        if value is None:
            value = STUBS + 0x10 * k
            stub[value] = name
            mu.mem_write(value, struct.pack('<I', 0xE12FFF1E))
        table += struct.pack('<I', value)
    mu.mem_write(API, table)
    mu.mem_write(EXIT, struct.pack('<I', 0xE12FFF1E))
    cp = lambda crn, crm, op1, op2, v=None: mu.reg_read(UC_ARM_REG_CP_REG, (15, 0, 0, crn, crm, op1, op2)) if v is None \
        else mu.reg_write(UC_ARM_REG_CP_REG, (15, 0, 0, crn, crm, op1, op2, v))
    tbl = bytearray(mu.mem_read(0x10030000, 0x4000))        # camera-like (HWPROBE 2-4 MAP lines)
    for i in range(7):
        struct.pack_into('<I', tbl, (0x100 + i) * 4, ((0xCC4 + i) << 20) | 0x0C426)
    for i in range(0xCC4, 0xCD9):
        struct.pack_into('<I', tbl, i * 4, (i << 20) | 0x14426)
    mu.mem_write(0x80104000, bytes(tbl))
    mu.mem_write(0xCC420000, eg[:0x6E0000])                 # the RAM copy of the code
    cp(2, 0, 0, 0, 0x80104000)
    cp(2, 0, 0, 2, 0); cp(3, 0, 0, 0, 0x55555555); cp(1, 0, 0, 0, cp(1, 0, 0, 0) | 1)
    R = mu.reg_read
    st = dict(heap=HEAP, files={}, open=None, step=0, phase=0, dly=0, result=None, log=[], snaps={}, mallocs=[])

    def ret(v=0):
        mu.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)

    def cstr(p):
        out = b''
        while True:
            c = bytes(mu.mem_read(p, 1))
            if c == b'\0':
                return out.decode()
            out += c; p += 1

    def press(name):
        words = [0, 0, 0]
        if name:
            w, b = KEYBIT[name]; words[w] |= 1 << b
        mu.mem_write(KEYS, struct.pack('<3I', *words))

    def block():
        return struct.unpack('<1024I', bytes(mu.mem_read(P, 0x1000)))

    def on_code(mu_, addr, size_, ud):
        if addr == EXIT:
            st['result'] = R(UC_ARM_REG_R0); mu.emu_stop(); return
        name = stub.get(addr)
        if name is None:
            return
        a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]
        if name == 'malloc':
            st['mallocs'].append(a[0])
            if a[0] > 21 << 20:
                return ret(0)
            p = st['heap'] + 0x40; st['heap'] = (p + a[0] + 0xFFF) & ~0xFFF; return ret(p)
        if name == 'settings_get':
            return ret(1 if a[0] == 0x158E else 0)
        if name == 'bzero':
            mu.mem_write(a[0], bytes(a[1])); return ret(0)
        if name == 'tk_dly_tsk':
            st['dly'] += 1
            if st['dly'] > 5000:
                st['log'].append('too many delays'); mu.emu_stop(); return
            if st['step'] in (APPLY_STEP, OFF_STEP) and st['step'] not in st['snaps']:
                st['snaps'][st['step']] = block()
            if st['step'] < len(SCRIPT):
                st['phase'] = (st['phase'] + 1) % 3
                if st['phase'] == 1:
                    press(SCRIPT[st['step']])
                elif st['phase'] == 2:
                    press(None); st['step'] += 1
            return ret(0)
        if name == 'file_path':
            mu.mem_write(a[0], struct.pack('<I', a[1])); return ret(0)
        if name == 'file_open':
            path = cstr(struct.unpack('<I', bytes(mu.mem_read(a[0], 4)))[0])
            st['open'] = path; st['files'][path] = b''
            mu.mem_write(a[0] + 8, struct.pack('<I', 5)); return ret(0x04390080)
        if name == 'file_write':
            st['files'][st['open']] += bytes(mu.mem_read(a[1], a[2]))
            mu.mem_write(a[3], struct.pack('<I', a[2])); return ret(0)
        return ret(0)

    def on_intr(mu_, intno, ud):
        st['log'].append(f'exception {intno} at {R(UC_ARM_REG_PC):#x}'); mu.emu_stop()

    for at in list(stub) + [EXIT]:
        mu.hook_add(UC_HOOK_CODE, on_code, begin=at, end=at)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    press(None)
    mu.reg_write(UC_ARM_REG_SP, STACK); mu.reg_write(UC_ARM_REG_LR, EXIT); mu.reg_write(UC_ARM_REG_R0, API)
    mu.reg_write(UC_ARM_REG_CPSR, 0x13 | 0x20)
    try:
        mu.emu_start(APP + (entry & ~1) | 1, 0xFFFFFFF0)
    except UcError as e:
        st['log'].append(f'UcError {e} pc={R(UC_ARM_REG_PC):#x}')
    text = st['files'].get('A:\\ENCTEST.TXT', b'').decode('ascii', 'replace')
    lines = text.splitlines()
    applied, off, final = st['snaps'].get(APPLY_STEP), st['snaps'].get(OFF_STEP), block()

    def armed_ok(b, w, h):
        return b is not None and b[0] == PRM1 and b[0xBE0 // 4] == w and b[0xBE4 // 4] == h and \
            all(v == 0 for i, v in enumerate(b) if i not in (0, 0xBE0 // 4, 0xBE4 // 4))

    def hooks(act, words):
        """Run the image's own sites 0x10293602 (width -> lr) and 0x10293606 (height -> r3)."""
        mu.mem_write(ACT, struct.pack('<I', act))
        for off_, v in words.items():
            mu.mem_write(P + off_, struct.pack('<I', v))
        mu.reg_write(UC_ARM_REG_SP, STACK - 0x1000)
        mu.reg_write(UC_ARM_REG_LR, 0x1234); mu.reg_write(UC_ARM_REG_R3, 0x5678)
        mu.reg_write(UC_ARM_REG_CPSR, 0x13 | 0x20)
        try:
            mu.emu_start(0x10293602 | 1, 0x1029360A, count=400)
        except UcError as e:
            return ('error', str(e), hex(R(UC_ARM_REG_PC)))
        if R(UC_ARM_REG_PC) != 0x1029360A:
            return ('stopped', hex(R(UC_ARM_REG_PC)))
        return (R(UC_ARM_REG_LR), R(UC_ARM_REG_R3))

    if act != OGT1:                                       # the app run in 1080p / plain 4K
        checks = {'returned 0x600d': st['result'] == 0x600D, 'no emulation error': not st['log'],
                  'APPLY refused: never armed, fields untouched (OFF may clear the magic)': final[0] != PRM1 and final[1:] == (0x55555555,) * 1023,
                  'log: refusal': 'APPLY REFUSED: OG FRAME SIZE NOT SELECTED' in lines}
        for k, v in checks.items():
            print(('PASS ' if v else 'FAIL ') + 'not OG: ' + k)
        return all(checks.values())
    native_armed = hooks(OGT1, {0: PRM1, 0xBE0: 3456, 0xBE4: 2304})
    native_zero = hooks(OGT1, {0: PRM1, 0xBE0: 0, 0xBE4: 0})
    native_off = hooks(OGT1, {0: 0, 0xBE0: 3456, 0xBE4: 2304})
    native_not_og = hooks(0, {0: PRM1, 0xBE0: 3456, 0xBE4: 2304})
    checks = {
        'returned 0x600d': st['result'] == 0x600D,
        'no emulation error': not st['log'],
        'APPLY: block cleared, 3456x2304, magic PRM1': armed_ok(applied, 3456, 2304),
        'OFF: magic cleared, size kept': off is not None and off[0] == 0 and off[0xBE0 // 4] == 3456,
        'APPLY again at exit: armed 3456x2304': armed_ok(final, 3456, 2304),
        'log: OG selected, config words, six sizes FITS': 'OG FRAME SIZE SELECTED' in lines
            and any(l.startswith('CFG REF BASE C1D7723C = F5553400') for l in lines)
            and sum(1 for l in lines if l.startswith('SIZE ') and l.endswith(' FITS')) == 6,
        'log: malloc probe 21 MiB then 21 MiB': 'MALLOC LARGEST 21 MIB, THEN 21 MIB (FREED)' in lines,
        'log: APPLY and AFTER lines': 'APPLY 3456X2304' in lines
            and any(l.startswith('AFTER PRM MAGIC 314D5250') and l.endswith('W 3456 H 2304') for l in lines),
        'native hooks, OG + PRM1 armed: 3456 x 2304': native_armed == (3456, 2304),
        'native hooks, PRM1 with zero size: OG 3216 x 2160': native_zero == (3216, 2160),
        'native hooks, PRM1 off: OG 3216 x 2160': native_off == (3216, 2160),
        'native hooks, not OG: width stock 3840, height still PRM1 (0x11e15dc8 has no ACT check)': native_not_og == (3840, 2304),
        'log and screen warn: OFF before plain 4K': 'WARNING: HEIGHT HOOK IGNORES ACT: OFF BEFORE PLAIN 4K' in lines,
    }
    for k, v in checks.items():
        print(('PASS ' if v else 'FAIL ') + k)
    print('native', native_armed, native_zero, native_off, native_not_og)
    print('log:', st['log'])
    print('\n'.join(lines))
    return all(checks.values())


ok = main()
ok = main(act=0) and ok
sys.exit(0 if ok else 1)
