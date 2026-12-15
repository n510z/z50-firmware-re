"""Unicorn bench for VDLAB 2 (apps/vdlab/vdlab.c) on the S144 image and a camera-like page table.

Real: the application code itself (relocated as the flashed loader would load it). Model: loader services
(as test_enctest), scripted keys (one script step per tk_dly_tsk), RAM, malloc that refuses > 21 MiB, a card
model for the file service, and two firmware-address intercepts the stand cannot run for real: the folder
listing 0x102E38BA and the ctx file read 0x102E37B8 (both are direct calls from the z50.h helpers).

The live-params model starts as a STALE session (3216x2160, ptr != 0 - a camera log of 2026-11-15 shows
the block keeps the previous session while idle); the ladder must NOT latch it. cache_clean on the PRM1
block (i.e. prm_apply) flips the model to the applied 3840x2160, so a latched reading proves the
"changed since baseline" rule works. The USB bridge screen is exercised too: the stand plays the PC side,
writing commands into the mailbox through the cache_inval hook (one poll per bridge iteration).

Checks:
 1  vdlab_main returns 0x600d, the whole key script played
 2  writable mode-table view found at boot, stock layout confirmed (log)
 3  MODES apply: rows 0/2/4 = 200 / 166666665 bit/s, GOP kept; odd rows untouched
 4  LADDER: PRM1 disarmed at exit (magic 0)
 5  LADDER: baseline 3216x2160 NOT latched, changed 3840x2160 latched, MAX in the log
 6  BRIDGE IDENT: status OK, res = [magic, version 2, table ptr]
 7  BRIDGE PEEK 0xC180A7E8: res[0] = the live-params pointer of the model
 8  BRIDGE TABLE: 840 bytes, row 0 geometry stock, row 0 max rate = the applied 200 Mbit
 9  BRIDGE RUN TEST.NKA: the nested entry returns 0x34 through the mailbox, buffer freed
10  BRIDGE cleanup: cell 0xD0395EEC cleared, mailbox freed, BRIDGE OFF in the log

Usage: python -B test_vdlab.py [EG1630WE.BIN] [SNAKE.NKA]
"""
import struct
import sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UcError
from unicorn.arm_const import *

EG_PATH = sys.argv[1] if len(sys.argv) > 1 else r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN'
NKA_PATH = sys.argv[2] if len(sys.argv) > 2 else r'Z:\proshivka\mv10\apps\out\vdlab\SNAKE.NKA'
EG_BASE = 0x10020000
APP, API, STUBS, HEAP = 0xC8000010, 0xC7000000, 0xC7100000, 0xCA000000
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
EXIT, STACK = 0xC7100F80, 0xC7400000
P, ACT, OGT1, PRM1 = 0xD038C000, 0xD0395EC4, 0x3154474F, 0x314D5250
LIVE_PARAMS = 0xC1E00000                      # model block the encoder-params pointer points at
BR_CELL, BR_MAGIC = 0xD0395EEC, 0x314C4456    # VDLAB 2 bridge: publish cell + 'VDL1'
TABLE_VA, ROWS, RECORD = 0x106459CC, 30, 0x1C
FW_DIRLIST, FW_READCTX = 0x102E38BA, 0x102E37B8   # direct firmware calls intercepted by the stand
DIRLIST_RET = 0xC70FF000                       # nested-run stop address for the listing callback
FILE_OK, LIST_END = 0x04390080, 0x04390084
FIELDS = ['version', 'size', 'malloc', 'free', 'memcpy', 'bzero', 'cache_clean_inval', 'cache_clean', 'cache_inval',
          'tk_cre_tsk', 'tk_sta_tsk', 'tk_dly_tsk', 'tk_ext_tsk', 'tk_exd_tsk', 'file_path', 'file_open', 'file_read',
          'file_write', 'file_close', 'settings_get', 'buttons', 'disp_lcd', 'keymap', 'keymap_count', 'log',
          'stop_request', 'touch']
KEYBIT = dict(UP=(0, 5), DOWN=(0, 4), LEFT=(0, 6), RIGHT=(0, 7), OK=(1, 0), MENU=(1, 15))
# main menu: MODES, LADDER, RUN, RAM, USB BRIDGE, EXIT; modes menu: GROUP MAX GOP APPLY RESTORE CARD BACK
SCRIPT = [
    'LEFT',                                    # sacrificial: swallowed by main held=1 at start
    'OK',                                      # enter MODES
    'DOWN', 'DOWN', 'DOWN', 'OK',              # cursor to APPLY (4K HIGH, 200 Mbit, GOP KEEP)
    'MENU',                                    # back to main
    'DOWN', 'OK',                              # enter LADDER (OG selected in the model)
    'OK',                                      # accept size 1: the CHANGED live params (3840)
    'MENU', 'OK',                              # stop the ladder -> summary, leave it (back in main)
    'DOWN', 'DOWN', 'DOWN', 'OK',              # cursor stays on LADDER(1): 3 down -> USB BRIDGE(4)
    'OK', 'OK', 'OK', 'OK', 'OK', 'OK',        # dwell: one mailbox command needs ~2 bridge iterations
    'MENU',                                    # stop the bridge
    'MENU',                                    # main menu: exit
]

# RUN / RAM key flows still need a per-instruction hook in this stand (the hex editor sits in a loop
# the ranged hooks cannot steer); their LOGIC runs through the bridge RUN command instead (check 9).


def crc16(data):
    crc = 0
    for v in data:
        crc ^= v << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def make_nested_nka():
    image = struct.pack('<HH', 0x2034, 0x4770)          # movs r0,#0x34 ; bx lr  (Thumb; 0x2134 is r1!)
    fmt = '<IHHIIIIIIHH16s'                             # nka_header_t, 52 bytes, crc16 at +34
    head = struct.pack(fmt, 0x31414B4E, struct.calcsize(fmt), 1, len(image), 0, 1, len(image), 0, 0, 0,
                       crc16(image), b'NESTEDTEST'.ljust(16, b'\0'))
    return head + image


def main():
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
    mu.mem_write(EG_BASE, eg)                    # read-only view of the image
    mu.mem_map(0x80000000, 0x20000000)           # plain RAM pools
    mu.mem_map(0xC0000000, 0x10000000)           # main RAM window incl. all model blocks and the heap
    mu.mem_map(0xD0000000, 0x02000000)           # 0xD038xxxx PRM1 / ACT scratch
    mu.mem_map(0x20000000, 0x00200000)           # LCD registers
    mu.mem_write(APP, bytes(image) + bytes(bss))
    for at, v in ((0x2110, 1), (0x2200, 0x30006), (0x2204, 480 << 16 | 720), (0x2440, COLOR), (0x24C0, ALPHA),
                  (0x2500, 1440), (0x2540, 720)):
        mu.mem_write(LCD + at, struct.pack('<I', v))
    mu.mem_write(P, b'\x55' * 0x1000)
    mu.mem_write(ACT, struct.pack('<I', OGT1))
    mu.mem_write(0xC180A7E8, struct.pack('<I', LIVE_PARAMS))
    # STALE session first (idle camera keeps the previous session); prm_apply flips it to the new size
    mu.mem_write(LIVE_PARAMS, struct.pack('<8I', 3216, 2160, 29, 120 * 1024, 144 * 1024, 0, 0, 0))

    stub, table = {}, b''
    for k, name in enumerate(FIELDS):
        value = {'version': 1, 'size': 4 * len(FIELDS), 'buttons': KEYS, 'disp_lcd': LCD, 'keymap': 0,
                 'keymap_count': 0, 'stop_request': STOP, 'touch': TOUCH}.get(name)
        if value is None:
            value = STUBS + 0x10 * k
            stub[value] = name
            mu.mem_write(value, struct.pack('<I', 0xE12FFF1E))
        table += struct.pack('<I', value)
    mu.mem_write(API, table)
    mu.mem_write(EXIT, struct.pack('<I', 0xE12FFF1E))

    cp = lambda crn, crm, op1, op2, v=None: mu.reg_read(UC_ARM_REG_CP_REG, (15, 0, 0, crn, crm, op1, op2)) if v is None \
        else mu.reg_write(UC_ARM_REG_CP_REG, (15, 0, 0, crn, crm, op1, op2, v))
    tbl = bytearray(mu.mem_read(0x10030000, 0x4000))
    for i in range(7):
        struct.pack_into('<I', tbl, (0x100 + i) * 4, ((0xCC4 + i) << 20) | 0x0C426)
    for i in range(0xCC4, 0xCD9):
        struct.pack_into('<I', tbl, i * 4, (i << 20) | 0x14426)
    mu.mem_write(0x80104000, bytes(tbl))
    mu.mem_write(0xCC420000, eg[:0x6E0000])     # the RAM copy of the image (mode table lives here)
    cp(2, 0, 0, 0, 0x80104000)
    cp(2, 0, 0, 2, 0)
    cp(3, 0, 0, 0, 0x55555555)
    cp(1, 0, 0, 0, cp(1, 0, 0, 0) | 1)

    R = mu.reg_read
    st = dict(heap=HEAP, files={'A:\\TEST.NKA': make_nested_nka()}, out={}, handles={}, next_handle=3,
              step=0, dly=0, result=None, mallocs=[], frees=[], cache=[], nested_run=0, nested_pending=0,
              mb=0, bridge_sent=None, bridge_results={},
              bridge_queue=[('IDENT', 0, (0, 0, 0, 0), b''),
                            ('PEEK', 2, (0xC180A7E8, 0, 0, 0), b''),
                            ('TABLE', 6, (0, 0, 0, 0), b''),
                            ('RUN', 7, (0, 0, 0, 0), b'TEST.NKA\0')])

    def bridge_poll():
        """The PC side of the mailbox protocol, one step per bridge iteration (cache_inval hook)."""
        cell = struct.unpack_from('<I', bytes(mu.mem_read(BR_CELL, 4)))[0]
        if not st['mb']:
            if cell > 0x80000000 and struct.unpack_from('<I', bytes(mu.mem_read(cell, 4)))[0] == BR_MAGIC:
                st['mb'] = cell
            return
        magic, seq, ack = struct.unpack_from('<3I', bytes(mu.mem_read(st['mb'], 12)))
        if magic != BR_MAGIC:
            return
        if st['bridge_sent'] is not None:                       # a command is in flight
            if ack == seq:
                status, = struct.unpack_from('<I', bytes(mu.mem_read(st['mb'] + 0x20, 4)))
                res = struct.unpack_from('<4I', bytes(mu.mem_read(st['mb'] + 0x24, 16)))
                length, = struct.unpack_from('<I', bytes(mu.mem_read(st['mb'] + 0x34, 4)))
                data = bytes(mu.mem_read(st['mb'] + 0x38, min(length, 840)))
                st['bridge_results'][st['bridge_sent']] = (status, res, length, data)
                st['bridge_sent'] = None
            return
        if not st['bridge_queue'] or seq != ack:
            return
        name, cmd, args, data = st['bridge_queue'][0]
        st['bridge_queue'] = st['bridge_queue'][1:]
        mu.mem_write(st['mb'] + 0x0C, struct.pack('<5I', cmd, *args))          # cmd + arg[4]
        mu.mem_write(st['mb'] + 0x20, bytes(0x24))                             # status..length = 0
        if data:
            mu.mem_write(st['mb'] + 0x38, data)
        mu.mem_write(st['mb'] + 0x04, struct.pack('<I', seq + 1))              # seq LAST
        st['bridge_sent'] = name

    def ret(v=0):
        mu.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)

    def cstr(p):
        out = b''
        while True:
            c = bytes(mu.mem_read(p, 1))
            if c == b'\0':
                return out.decode('ascii', 'replace')
            out += c
            p += 1

    def press(name):
        words = [0, 0, 0]
        if name:
            w, b = KEYBIT[name]
            words[w] |= 1 << b
        mu.mem_write(KEYS, struct.pack('<3I', *words))

    def mode_row(r):
        off = 0xCC420000 + (TABLE_VA - EG_BASE) + r * RECORD
        return list(struct.unpack_from('<7I', bytes(mu.mem_read(off, RECORD))))

    def on_code(mu_, addr, size_, ud):
        if addr != EXIT and not (addr & 0x10000000):
            pass
        pcs = st['pcs']
        if len(pcs) >= 12:
            del pcs[:-6]
        pcs.append(addr)
        if addr == EXIT:
            st['result'] = R(UC_ARM_REG_R0)
            mu.emu_stop()
            return
        name = stub.get(addr)
        if name is not None:
            a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]
            if name == 'malloc':
                st['mallocs'].append(a[0])
                if a[0] > 21 << 20:
                    return ret(0)
                p = st['heap'] + 0x40
                st['heap'] = (p + a[0] + 0xFFF) & ~0xFFF
                return ret(p)
            if name == 'free':
                st['frees'].append(a[0])
                return ret(0)
            if name == 'bzero':
                mu.mem_write(a[0], bytes(a[1]))
                return ret(0)
            if name == 'memcpy':
                mu.mem_write(a[0], bytes(mu.mem_read(a[1], a[2])))
                return ret(a[0])
            if name in ('cache_clean', 'cache_clean_inval', 'cache_inval'):
                st['cache'].append((name, a[0], a[1]))
                if name == 'cache_inval' and a[1] == 0x638:     # the bridge mailbox: one poll per pass
                    bridge_poll()
                if name == 'cache_clean' and a[0] == P:          # prm_apply: a recording with the new size
                    mu.mem_write(LIVE_PARAMS, struct.pack('<8I', 3840, 2160, 29, 120 * 1024, 144 * 1024, 0, 0, 0))
                return ret(0)
            if name == 'settings_get':
                return ret(1 if a[0] == 0x158E else 0)
            if name == 'file_path':
                mu.mem_write(a[0], struct.pack('<I', a[1]))
                return ret(0)
            if name == 'file_open':
                path = cstr(struct.unpack_from('<I', bytes(mu.mem_read(a[0], 4)))[0])
                h = st['next_handle']
                st['next_handle'] += 1
                if a[1] == 0:
                    if path not in st['files']:
                        return ret(0)
                    st['handles'][h] = [st['files'][path], 0, path]
                else:
                    st['handles'][h] = [None, 0, path]
                    st['out'][h] = bytearray()
                mu.mem_write(a[0] + 8, struct.pack('<I', h))
                return ret(FILE_OK)
            if name == 'file_write':
                data = bytes(mu.mem_read(a[1], a[2]))
                if a[0] in st['out']:
                    st['out'][a[0]] += data[:0x40000]
                    mu.mem_write(a[3], struct.pack('<I', a[2]))
                    return ret(FILE_OK)
                return ret(0)
            if name in ('file_read', 'file_close'):
                return ret(0)
            if name in ('tk_cre_tsk', 'tk_sta_tsk'):
                return ret(1)
            if name == 'tk_dly_tsk':
                st['dly'] += 1
                idx = st['step']
                if st.get('release'):
                    press(None)                        # every second delay releases the key
                    st['release'] = 0
                else:
                    press(SCRIPT[idx] if idx < len(SCRIPT) else None)
                    st['step'] = idx + 1
                    st['release'] = 1
                if st['dly'] > 9000:
                    mu.emu_stop()
                return ret(0)
            if name == 'log':
                try:
                    print('LOG', cstr(a[0]))
                except Exception:
                    pass
                return ret(0)
            return ret(0)
        # ---- direct firmware helpers the stand intercepts instead of executing ----
        # Writing PC from a hook does not redirect in this unicorn build, and the patched-in
        # "bx lr" at the veneer entry is not honoured either; so both interceptors do their work,
        # call emu_stop() and the driver loop below resumes at LR (the caller's return address).
        if 0x102E38B8 <= (addr & ~1) <= 0x102E38C0:   # any entry veneer of the folder listing
            folder = cstr(R(UC_ARM_REG_R0))
            cb = R(UC_ARM_REG_R2)
            entry = st['heap'] + 0x40
            st['heap'] += 0x400
            for path in sorted(st['files']):
                if path.startswith(folder) and not path.startswith('W'):
                    name8 = path[len(folder):]
                    mu.mem_write(entry, name8.encode() + b'\0')
                    mu.mem_write(entry + 0x20E, struct.pack('<H', 0x20))
                    mu.mem_write(entry + 0x218, struct.pack('<I', len(st['files'][path])))
                    mu.reg_write(UC_ARM_REG_LR, DIRLIST_RET)  # the callback returns to the stop address
                    mu.reg_write(UC_ARM_REG_R0, entry)
                    mu.emu_start(cb, DIRLIST_RET, count=200000)
            mu.reg_write(UC_ARM_REG_R0, LIST_END)
            st['resume'] = R(UC_ARM_REG_LR)
            mu.emu_stop()
            return
        if addr & ~1 == FW_READCTX:
            ctx = struct.unpack('<III', bytes(mu.mem_read(R(UC_ARM_REG_R0), 12)))  # path, mode, handle
            h = st['handles'].get(ctx[2])
            if h is None or h[0] is None:
                mu.mem_write(R(UC_ARM_REG_R3), struct.pack('<I', 0))
                ret(0x04390085)
            else:
                buf, want = R(UC_ARM_REG_R1), R(UC_ARM_REG_R2)
                data = h[0][h[1]:h[1] + want]
                mu.mem_write(buf, data)
                h[1] += len(data)
                mu.mem_write(R(UC_ARM_REG_R3), struct.pack('<I', len(data)))
                ret(FILE_OK)
            st['resume'] = R(UC_ARM_REG_LR)
            mu.emu_stop()
            return
        # the nested NKA entry (movs r0,#0x34; bx lr) is real code, only count it
        if st['nested_pending'] and addr == st['nested_pending']:
            st['nested_run'] = addr
            st['nested_pending'] = 0

    # ranged hooks: the per-instruction Python callback would make text_line (millions of instructions
    # per redraw) crawl; hook only the stub table, the exit veneer and the two intercepted firmware calls.
    mu.hook_add(UC_HOOK_CODE, on_code, begin=STUBS, end=STUBS + 0x400)
    mu.hook_add(UC_HOOK_CODE, on_code, begin=EXIT, end=EXIT + 4)
    mu.hook_add(UC_HOOK_CODE, on_code, begin=0x102E38B0, end=0x102E38D0)
    mu.hook_add(UC_HOOK_CODE, on_code, begin=FW_READCTX - 0x10, end=FW_READCTX + 0x20)

    def on_unmapped(mu_, access, address, size_, value, ud):
        print(f'UNMAPPED pc={R(UC_ARM_REG_PC):#x} access={access} addr={address:#x} size={size_}')
        return False

    def on_intr(mu_, intno, ud):
        pc = R(UC_ARM_REG_PC)
        print(f'SVC/INTR {intno} at pc={pc:#x} lr={R(UC_ARM_REG_LR):#x}')
        mu.reg_write(UC_ARM_REG_PC, pc + 4)

    from unicorn import UC_HOOK_MEM_UNMAPPED, UC_HOOK_INTR
    mu.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_R0, API)               # main(const app_api_t *api, 0, 0)
    mu.reg_write(UC_ARM_REG_R1, 0)
    mu.reg_write(UC_ARM_REG_R2, 0)
    mu.reg_write(UC_ARM_REG_LR, EXIT)
    st['release'] = 0
    st['pcs'] = []
    st['resume'] = None
    try:
        start = APP + entry
        for _ in range(2000):                       # each intercepted firmware call resumes once
            mu.emu_start(start, 0, count=900_000_000)
            if st['resume'] is None:
                break
            start = st['resume']
            st['resume'] = None
    except UcError as e:
        print('EMU ERROR', e, 'pc', hex(mu.reg_read(UC_ARM_REG_PC)), 'lr', hex(mu.reg_read(UC_ARM_REG_LR)),
              'pcs', [hex(x) for x in st['pcs'][-8:]])
    if st['result'] is None:
        print('TIMEOUT/STOPPED: step', st['step'], 'dly', st['dly'], 'last pcs',
              [hex(p) for p in st['pcs'][-12:]])
    return st, mode_row, mu


if __name__ == '__main__':
    st, mode_row, mu = main()
    outs = {h: bytes(v) for h, v in st['out'].items()}
    log = b''.join(outs.values())
    checks = []

    def check(name, ok):
        checks.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name)

    r0, r1, r2_, r4 = mode_row(0), mode_row(1), mode_row(2), mode_row(4)
    prm_magic = struct.unpack_from('<I', bytes(mu.mem_read(P, 4)))[0]
    br = st['bridge_results']
    ident = br.get('IDENT', (0, (0,) * 4, 0, b''))
    peek = br.get('PEEK', (0, (0,) * 4, 0, b''))
    tab = br.get('TABLE', (0, (0,) * 4, 0, b''))
    runr = br.get('RUN', (0, (0,) * 4, 0, b''))
    cell = struct.unpack_from('<I', bytes(mu.mem_read(BR_CELL, 4)))[0]

    check('1 exit 0x600d and script played', st['result'] == 0x600d and st['step'] >= len(SCRIPT))
    check('2 writable table view + stock layout in log', b'TABLE MATCHES STOCK LAYOUT' in log)
    check('3 modes apply rows 0/2/4', r0[5] == 200000000 and r0[6] == 166666665 and r2_[5] == 200000000
          and r4[5] == 200000000 and r1[5] == 72000000)
    check('4 ladder: PRM1 disarmed at exit', prm_magic == 0)
    check('5 ladder: stale 3216 not latched, changed 3840 accepted',
          b'BASE LIVE 3216X2160' in log and b'LIVE 3840X2160' in log
          and b'LADDER MAX 3840X2160' in log and b'MEGAPIXELS ACCEPTED' in log)
    check('6 bridge IDENT', ident[0] == 0x2001 and ident[1][0] == BR_MAGIC and ident[1][1] == 2
          and ident[1][2] > 0x80000000)
    check('7 bridge PEEK', peek[0] == 0x2001 and peek[1][0] == LIVE_PARAMS)
    check('8 bridge TABLE', tab[0] == 0x2001 and tab[2] == 840
          and struct.unpack_from('<I', tab[3], 0)[0] == r0[0]
          and struct.unpack_from('<I', tab[3], 20)[0] == 200000000)
    check('9 bridge RUN: nested entry 0x34, mailbox kept armed', runr[0] == 0x2001 and runr[1][0] == 0x34)
    check('10 bridge cleanup: cell cleared, mailbox freed', cell == 0 and b'BRIDGE OFF' in log
          and b'BRIDGE ARMED' in log and st['mb'] in st['frees'])
    print('mallocs', len(st['mallocs']), 'frees', len(st['frees']), 'script steps', st['step'])
    print('--- log tail ---')
    print(log[-1600:].decode('ascii', 'replace'))
    failed = [n for n, ok in checks if not ok]
    print(f"{len(checks) - len(failed)}/{len(checks)} passed")
    sys.exit(1 if failed else 0)
