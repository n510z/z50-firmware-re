"""Unicorn bench for VTEST (apps/vtest/vtest.c).

Real: the application's code on a Cortex-A7 model with the MMU on and the stock translation table of the EG image
(0x10030000); the mode table is the real stock one at 0x106459CC. Model: loader services, keys (a scripted press
sequence, one step per tk_dly_tsk), Generic Timer (fixed step per read), the display registers, RAM.
Checks: the table is accepted, APPLY writes exactly the 4K High rows (max/avg/GOP), the card test writes 128 MiB
in 1 MiB calls, RESTORE puts back every byte of the stock table, the log tells all of it, the application returns.
Usage: python -B test_vtest.py <z50-eg-stock.bin> <SNAKE.NKA>
"""
import struct, sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UcError, UC_PROT_ALL
from unicorn.arm_const import *

EG_BASE, TABLE = 0x10020000, 0x106459CC
APP, API, STUBS, HEAP = 0xC8000010, 0xC7000000, 0xC7100000, 0xCA000000
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
EXIT, STACK = 0xC7100F80, 0xC7400000
FIELDS = ['version', 'size', 'malloc', 'free', 'memcpy', 'bzero', 'cache_clean_inval', 'cache_clean', 'cache_inval',
          'tk_cre_tsk', 'tk_sta_tsk', 'tk_dly_tsk', 'tk_ext_tsk', 'tk_exd_tsk', 'file_path', 'file_open', 'file_read',
          'file_write', 'file_close', 'settings_get', 'buttons', 'disp_lcd', 'keymap', 'keymap_count', 'log',
          'stop_request', 'touch']
KEYBIT = dict(UP=(0, 5), DOWN=(0, 4), LEFT=(0, 6), RIGHT=(0, 7), OK=(1, 0), MENU=(1, 15))
SCRIPT = ['DOWN', 'RIGHT', 'RIGHT', 'RIGHT', 'DOWN', 'RIGHT', 'DOWN', 'OK',      # max 224, GOP 1, APPLY
          'DOWN', 'DOWN', 'OK',                                                  # CARD SPEED
          'UP', 'OK', 'MENU']                                                    # RESTORE, exit


def main():
    eg = bytearray(open(sys.argv[1], 'rb').read())
    nka = open(sys.argv[2], 'rb').read()
    magic, hdr, ver, image_size, bss, entry, reloc_off, reloc_count = struct.unpack_from('<IHHIIIII', nka, 0)
    image = bytearray(nka[hdr:hdr + image_size])
    for i in range(reloc_count):
        site, = struct.unpack_from('<I', image, reloc_off + 4 * i)
        struct.pack_into('<I', image, site, struct.unpack_from('<I', image, site)[0] + APP)
    timer_sites = {}
    for at in range(0, image_size - 3, 2):
        h1, h2 = struct.unpack_from('<HH', image, at)
        if h1 & 0xFFF0 == 0xEC50 and h2 & 0x0FFF == 0x0F0E:
            timer_sites[APP + at] = (h2 >> 12, h1 & 15)
            struct.pack_into('<HH', image, at, 0xDFFF, 0xBF00)
    stock_table = bytes(eg[TABLE - EG_BASE:TABLE - EG_BASE + 30 * 0x1C])        # the table of the image under test
    nikon = open(r'Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin', 'rb').read()
    nikon_table = nikon[TABLE - EG_BASE:TABLE - EG_BASE + 30 * 0x1C]
    expected_restore = bytearray(stock_table)                                    # widths kept, GOP and rates Nikon
    for r in range(30):
        expected_restore[r * 0x1C + 16:r * 0x1C + 28] = nikon_table[r * 0x1C + 16:r * 0x1C + 28]
    expected_restore = bytes(expected_restore)
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    mu.mem_map(EG_BASE & ~0xFFFFF, (len(eg) + (EG_BASE & 0xFFFFF) + 0xFFFFF) & ~0xFFFFF)
    mu.mem_write(EG_BASE, bytes(eg))
    mu.mem_map(0x80000000, 0x80000000)
    mu.mem_map(0x20000000, 0x00200000)
    mu.mem_write(APP, bytes(image) + bytes(bss))
    for at, v in ((0x2110, 1), (0x2200, 0x30006), (0x2204, 480 << 16 | 720), (0x2440, COLOR), (0x24C0, ALPHA),
                  (0x2500, 1440), (0x2540, 720)):
        mu.mem_write(LCD + at, struct.pack('<I', v))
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
    boot_table = '--boot-table' in sys.argv
    if boot_table:                                     # the image's own table: the code region is read-only there
        cp(2, 0, 0, 0, 0x10030000)
    else:                                              # camera-like (HWPROBE 2-4 MAP lines, TTBR0 0xC29A4000)
        tbl = bytearray(mu.mem_read(0x10030000, 0x4000))
        for i in range(7):                             # 0x10000000..0x106FFFFF -> 0xCC400000.., ATTR 0C426
            struct.pack_into('<I', tbl, (0x100 + i) * 4, ((0xCC4 + i) << 20) | 0x0C426)
        for i in range(0xCC4, 0xCD9):                  # 0xCC400000..0xCD8FFFFF identity, ATTR 14426
            struct.pack_into('<I', tbl, i * 4, (i << 20) | 0x14426)
        mu.mem_write(0x80104000, bytes(tbl))
        mu.mem_write(0xCC420000, bytes(eg[:0x6E0000]))  # the RAM copy of the code, as the start code leaves it
        cp(2, 0, 0, 0, 0x80104000)
    PHYS = TABLE if boot_table else TABLE + 0xBC400000
    cp(2, 0, 0, 2, 0); cp(3, 0, 0, 0, 0x55555555); cp(1, 0, 0, 0, cp(1, 0, 0, 0) | 1)
    cp(14, 0, 0, 0, 48000000)
    R = mu.reg_read
    st = dict(heap=HEAP, files={}, sizes={}, writes={}, open=None, ticks=0x1000, step=0, phase=0, dly=0, result=None,
              log=[], cleans=[])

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

    def on_code(mu_, addr, size_, ud):
        if addr == EXIT:
            st['result'] = R(UC_ARM_REG_R0); mu.emu_stop(); return
        name = stub.get(addr)
        if name is None:
            return
        a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]
        if name == 'malloc':
            p = st['heap'] + 0x40; st['heap'] = (p + a[0] + 0xFFF) & ~0xFFF; return ret(p)
        if name in ('free', 'cache_inval', 'cache_clean_inval', 'log'):
            return ret(0)
        if name == 'cache_clean':
            st['cleans'].append((a[0], a[1])); return ret(0)
        if name == 'bzero':
            mu.mem_write(a[0], bytes(a[1])); return ret(0)
        if name == 'memcpy':
            mu.mem_write(a[0], bytes(mu.mem_read(a[1], a[2]))); return ret(a[0])
        if name == 'tk_dly_tsk':
            st['dly'] += 1; st['ticks'] += a[0] * 48000
            if st['dly'] > 20000:
                st['log'].append('too many delays'); mu.emu_stop(); return
            if st['step'] < len(SCRIPT):             # press for one delay, release for two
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
            st['open'] = path; st['files'][path] = b''; st['sizes'][path] = 0; st['writes'][path] = []
            mu.mem_write(a[0] + 8, struct.pack('<I', 5)); return ret(0x04390080)
        if name == 'file_write':
            path = st['open']
            st['sizes'][path] += a[2]; st['writes'][path].append(a[2])
            if not path.endswith('.BIN'):
                st['files'][path] += bytes(mu.mem_read(a[1], a[2]))
            mu.mem_write(a[3], struct.pack('<I', a[2])); st['ticks'] += a[2] // 25; return ret(0)
        if name == 'file_close':
            return ret(0)
        return ret(0)

    def on_intr(mu_, intno, ud):
        pc = R(UC_ARM_REG_PC)
        site = timer_sites.get(pc - 2) or timer_sites.get(pc)
        if not site:
            st['log'].append(f'exception {intno} at {pc:#x}'); mu.emu_stop(); return
        st['ticks'] += 4800
        mu.reg_write(UC_ARM_REG_R0 + site[0], st['ticks'] & 0xFFFFFFFF)
        mu.reg_write(UC_ARM_REG_R0 + site[1], 0)

    for at in list(stub) + [EXIT]:
        mu.hook_add(UC_HOOK_CODE, on_code, begin=at, end=at)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    press(None)
    mu.reg_write(UC_ARM_REG_SP, STACK); mu.reg_write(UC_ARM_REG_LR, EXIT); mu.reg_write(UC_ARM_REG_R0, API)
    mu.reg_write(UC_ARM_REG_CPSR, 0x13 | 0x20)
    applied_rows = {}

    def snapshot_after_apply(mu_, addr, size_, ud):
        if st['step'] == 8 and not applied_rows:                # after the APPLY press: rows as written
            for r in range(6):
                applied_rows[r] = struct.unpack('<7I', bytes(mu.mem_read(PHYS + r * 0x1C, 0x1C)))
    mu.hook_add(UC_HOOK_CODE, snapshot_after_apply, begin=STUBS + 0x10 * FIELDS.index('tk_dly_tsk'),
                end=STUBS + 0x10 * FIELDS.index('tk_dly_tsk'))
    try:
        mu.emu_start(APP + (entry & ~1) | 1, 0xFFFFFFF0)
    except UcError as e:
        st['log'].append(f'UcError {e} pc={R(UC_ARM_REG_PC):#x}')
    text = st['files'].get('A:\\VTEST.TXT', b'').decode('ascii', 'replace')
    lines = text.splitlines()
    after = bytes(mu.mem_read(PHYS, 30 * 0x1C))
    if boot_table:
        refused = {
            'returned 0x600d': st['result'] == 0x600D, 'no emulation error': not st['log'],
            'refused: no writable mapping': 'NO WRITABLE MAPPING OF THE TABLE: NOTHING WILL BE WRITTEN' in lines,
            'table untouched': after == stock_table, 'no card file': 'A:\\VTEST.BIN' not in st['writes'],
        }
        for k, v in refused.items():
            print(('PASS ' if v else 'FAIL ') + k)
        print(chr(10).join(lines))
        sys.exit(0 if all(refused.values()) else 1)
    want_max, want_avg = 224000000, 224000000 // 6 * 5
    checks = {
        'returned 0x600d': st['result'] == 0x600D,
        'no emulation error': not st['log'],
        'table accepted': 'TABLE MATCHES STOCK LAYOUT' in lines,
        'APPLY wrote 4K High rows 0/2/4 = 224/186 Mbit, GOP 1/1':
            all(applied_rows.get(r, (0,) * 7)[4:] == (0x00010001, want_max, want_avg) for r in (0, 2, 4)),
        'APPLY left the Normal rows 1/3/5 stock':
            all(applied_rows.get(r) == struct.unpack_from('<7I', stock_table, r * 0x1C) for r in (1, 3, 5)),
        'log has the applied rows': sum(1 for l in lines if l.startswith('ROW') and 'MAX=224 AVG=186' in l and 'GOP=1/1' in l) == 3,
        'card test: 128 calls of 1 MiB to A:\\VTEST.BIN': st['writes'].get('A:\\VTEST.BIN') == [0x100000] * 128,
        'card result logged': any(l.startswith('CARD: WROTE 128 MIB') for l in lines),
        'RESTORE: widths kept, GOP and rates = Nikon stock': after == expected_restore
            and 'RESTORE: GOP AND RATES OF ALL 30 RECORDS = NIKON STOCK (WIDTHS KEPT)' in lines,
        'all 30 rows logged at start': sum(1 for l in lines[:34] if l.startswith('ROW') and not l.startswith('ROW* =')) == 30,
        'cache cleaned for every written record': all(any(a <= PHYS + r * 0x1C < a + n for a, n in st['cleans']) for r in range(30)),
        'log ends with EXIT': bool(lines) and lines[-1] == 'EXIT',
    }
    for k, v in checks.items():
        print(('PASS ' if v else 'FAIL ') + k)
    print('log:', st['log'])
    print('\n'.join(lines))
    sys.exit(0 if all(checks.values()) else 1)


main()
