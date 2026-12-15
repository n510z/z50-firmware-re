#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unicorn bench for LUTLAB 2 (apps/lutlab/lutlab2.c): the built application, relocated as the flashed loader
would load it, on the firmware image with its own page table (MMU on, the code runs from the RAM copy).

Real: the application; the firmware function 0x100e271e (stock, then replaced by the application's stub) and
the table loader 0x10112a10 / 0x1011385c writing into the IMP table memories. Model: loader services, scripted
keys (one step per two tk_dly_tsk), a card with the LUT folder (long names NAME.cube as the camera's card gives
them, and one 8.3 alias), the folder listing
0x102E38BA, the ctx file read 0x102E37B8, the clock 0x10036174, the two processor objects at 0xc180afc4.

The "firmware loads its tables" event is the bench calling 0x100e271e for processor 0 and 1 with six source
tables (the curve of the Picture Control that is set), between the sessions of the application.

Usage: python -B test_lutlab2.py [EG image] [SNAKE.NKA]
"""
import struct
import sys
from pathlib import Path

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_UNMAPPED, UC_HOOK_INTR
from unicorn.arm_const import *

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import make_luts                                                     # noqa: E402  (reference curves)
import make_np3                                                      # noqa: E402  (reference .NP3 files)

EG_PATH = sys.argv[1] if len(sys.argv) > 1 else r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN'
NKA_PATH = sys.argv[2] if len(sys.argv) > 2 else str(HERE.parent / 'out' / 'lutlab2' / 'SNAKE.NKA')
LUT = HERE / 'LUT'
EG_BASE = 0x10020000
APP, API, STUBS, HEAP = 0xC8000010, 0xC7000000, 0xC7100000, 0xCA000000
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
EXIT, FWRET, STACK = 0xC7100F80, 0xC7100FA0, 0xC7400000
TARGET, CLOCK = 0x100e271e, 0x10036174
ORIGINAL = bytes.fromhex('70b50c00054638d02368')
TARGET2 = 0x100e279a                                                 # the colour function (handle, G)
ORIGINAL2 = bytes.fromhex('70b50c0005463ad030f0')
GREC = 0xC1A10000                                                    # a colour record: the matrix seen on the camera, a pattern
FW_MATRIX = [189, 325, -3, -43, -564, 608, 501, -515, 14]
GREC_BYTES = struct.pack('<10H', *[v & 0xfff for v in FW_MATRIX], 0) + bytes((i * 7 + 3) & 0xff for i in range(0xb0 - 20))
MATRIX_REG = 0x20380b00
CELL = 0xD0395EF0
G, H0, H1, SRC = 0xC180AFC4, 0xC1900000, 0xC1900100, 0xC1A00000
FW_DIRLIST, FW_READCTX = 0x102E38BA, 0x102E37B8
# the firmware's custom Picture Control calls (modelled): list the card, entry of a file, its curve block, set a slot
PC_SCAN, PC_RECORD, PC_CURVE, PC_SET_CURVE, PC_SET = 0x101e956a, 0x1041e796, 0x101ae248, 0x101ed302, 0x1041e66e
PC_BUSY, PC_BLOCK = 0xc18e86fc, 0xc28b10d2
# the cell store, call by call (modelled): ids of a cell, second id, validity, setting writes, the lists
PC_IDS, PC_ID2, PC_VALID, PC_WRITE, PC_WRITE1, PC_LISTS = 0x101e642c, 0x101ad958, 0x101e69c6, 0x101727e4, 0x1017294a, 0x101ad7f0
DIRLIST_RET = 0xC70FF000
FILE_OK, LIST_END = 0x04390080, 0x04390084
FIELDS = ['version', 'size', 'malloc', 'free', 'memcpy', 'bzero', 'cache_clean_inval', 'cache_clean', 'cache_inval',
          'tk_cre_tsk', 'tk_sta_tsk', 'tk_dly_tsk', 'tk_ext_tsk', 'tk_exd_tsk', 'file_path', 'file_open', 'file_read',
          'file_write', 'file_close', 'settings_get', 'buttons', 'disp_lcd', 'keymap', 'keymap_count', 'log',
          'stop_request', 'touch']
KEYBIT = dict(UP=(0, 5), DOWN=(0, 4), LEFT=(0, 6), RIGHT=(0, 7), OK=(1, 0), MENU=(1, 15), DELETE=(1, 14))
TABLE_BASE = {0: 0x20383900, 1: 0x20383aa0, 2: 0x20383c40, 3: 0x20383de0, 4: 0x20383f80, 5: 0x20384120}  # k = channel*2+set

STOCK = make_luts.STOCK
LOOKS = make_luts.looks()


def look(name):
    return [make_luts.table(LOOKS[name][1], c) for c in range(3)]


def card():
    """Keys are upper case (the application asks in capitals, the card does not care about case)."""
    files = {}
    for path in sorted(LUT.iterdir()):
        if path.suffix in ('.cube', '.NKC'):
            files['A:\\LUT\\' + path.name.upper()] = path.read_bytes()
    files['A:\\LUT\\ALIAS~1.CUB'] = (LUT / 'CROSS.cube').read_bytes()
    files['A:\\LUT\\A NAME THAT IS MUCH TOO LONG FOR THE MENU.CUBE'] = b'x'
    files['A:\\LUT\\MYLOOK.NKC'] = b'NKC1' + b'MYLOOK'.ljust(12, b'\0') + (LUT / 'GOLDEN.NKC').read_bytes()[16:]
    files['A:\\LUT\\INDEX.TXT'] = b'x'
    return files


class Bench:
    def __init__(self):
        eg = open(EG_PATH, 'rb').read()
        self.nka = open(NKA_PATH, 'rb').read()
        assert eg[TARGET - EG_BASE:TARGET - EG_BASE + 10] == ORIGINAL, 'the image does not have the stock function'
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        mu.mem_map(EG_BASE & ~0xFFFFF, (len(eg) + (EG_BASE & 0xFFFFF) + 0xFFFFF) & ~0xFFFFF)
        mu.mem_write(EG_BASE, eg)
        mu.mem_map(0x80000000, 0x20000000)
        mu.mem_map(0xC0000000, 0x10000000)
        mu.mem_map(0xD0000000, 0x02000000)
        mu.mem_map(0x20000000, 0x00400000)           # LCD registers and both IMP blocks
        for at, v in ((0x2110, 1), (0x2200, 0x30006), (0x2204, 480 << 16 | 720), (0x2440, COLOR), (0x24C0, ALPHA),
                      (0x2500, 1440), (0x2540, 720)):
            mu.mem_write(LCD + at, struct.pack('<I', v))
        stub, table = {}, b''
        for k, name in enumerate(FIELDS):
            value = {'version': 1, 'size': 4 * len(FIELDS), 'buttons': KEYS, 'disp_lcd': LCD, 'keymap': 0,
                     'keymap_count': 0, 'stop_request': STOP, 'touch': TOUCH}.get(name)
            if value is None:
                value = STUBS + 0x10 * k
                stub[value] = name
                mu.mem_write(value, struct.pack('<I', 0xE12FFF1E))
            table += struct.pack('<I', value)
        self.stub = stub
        mu.mem_write(API, table)
        mu.mem_write(EXIT, struct.pack('<I', 0xE12FFF1E))
        mu.mem_write(FWRET, b'\x00\xbf' * 8)
        cp = lambda crn, crm, op1, op2, v=None: mu.reg_read(UC_ARM_REG_CP_REG, (15, 0, 0, crn, crm, op1, op2)) if v is None \
            else mu.reg_write(UC_ARM_REG_CP_REG, (15, 0, 0, crn, crm, op1, op2, v))
        tbl = bytearray(mu.mem_read(0x10030000, 0x4000))
        for i in range(7):
            struct.pack_into('<I', tbl, (0x100 + i) * 4, ((0xCC4 + i) << 20) | 0x0C426)
        for i in range(0xCC4, 0xCD9):
            struct.pack_into('<I', tbl, i * 4, (i << 20) | 0x14426)
        mu.mem_write(0x80104000, bytes(tbl))
        mu.mem_write(0xCC420000, eg[:0x6E0000])      # the RAM copy the code runs from
        cp(2, 0, 0, 0, 0x80104000)
        cp(2, 0, 0, 2, 0)
        cp(3, 0, 0, 0, 0x55555555)
        cp(1, 0, 0, 0, cp(1, 0, 0, 0) | 1)
        # the two processor objects and the firmware's temporary source tables
        mu.mem_write(H0, struct.pack('<2I', 0x11111111, 0))
        mu.mem_write(H1, struct.pack('<2I', 0x22222222, 1))
        mu.mem_write(G, struct.pack('<3I', 0, H0, H1))
        for k in range(6):
            mu.mem_write(SRC + k * 0x200, struct.pack('<205H', *STOCK) + b'\0\0')
        self.imp = {}
        self.heap = HEAP
        self.files = card()
        self.saved = []
        self.ms = 0
        mu.hook_add(UC_HOOK_MEM_WRITE, self.on_imp, begin=0x20380000, end=0x203FFFFF)
        mu.hook_add(UC_HOOK_CODE, self.on_code, begin=STUBS, end=STUBS + 0x400)
        mu.hook_add(UC_HOOK_CODE, self.on_code, begin=EXIT, end=EXIT + 4)
        mu.hook_add(UC_HOOK_CODE, self.on_code, begin=0x102E38B0, end=0x102E38D0)
        mu.hook_add(UC_HOOK_CODE, self.on_code, begin=FW_READCTX - 0x10, end=FW_READCTX + 0x20)
        mu.hook_add(UC_HOOK_CODE, self.on_code, begin=CLOCK, end=CLOCK + 4)
        for at in (PC_SCAN, PC_RECORD, PC_CURVE, PC_SET_CURVE, PC_SET, PC_IDS, PC_ID2, PC_VALID, PC_WRITE, PC_WRITE1, PC_LISTS):
            mu.hook_add(UC_HOOK_CODE, self.on_code, begin=at, end=at + 1)
        self.pc_listed, self.pc_curve, self.pc_record, self.pc_order, self.pc_settings = False, {}, {}, [], []
        mu.hook_add(UC_HOOK_MEM_UNMAPPED, self.on_unmapped)
        mu.hook_add(UC_HOOK_INTR, self.on_intr)
        self.problems = []

    # ---- memory helpers (mem_read is physical: the code and its RAM copy) ----
    @staticmethod
    def phys(va):
        return va - 0x10000000 + 0xCC400000 if 0x10000000 <= va < 0x10700000 else va

    def read(self, va, n):
        return bytes(self.mu.mem_read(self.phys(va), n))

    def word(self, va):
        return struct.unpack('<I', self.read(va, 4))[0]

    def cstr(self, p):
        out = b''
        while True:
            c = self.read(p, 1)
            if c == b'\0':
                return out.decode('ascii', 'replace')
            out += c
            p += 1

    def on_imp(self, mu, access, address, size, value, ud):
        assert size == 4, size
        self.imp[address] = value & 0xffffffff

    def imp_table(self, processor, k):
        base = TABLE_BASE[k] + (processor << 18)
        words = [self.imp.get(base + 4 * i) for i in range(103)]
        if any(w is None for w in words):
            return None
        return list(struct.unpack('<206H', struct.pack('<103I', *words)))

    def on_unmapped(self, mu, access, address, size, value, ud):
        self.problems.append('UNMAPPED pc=%#x addr=%#x' % (mu.reg_read(UC_ARM_REG_PC), address))
        return False

    def on_intr(self, mu, intno, ud):
        pc = mu.reg_read(UC_ARM_REG_PC)
        self.problems.append('SVC/INTR %d at %#x' % (intno, pc))
        mu.reg_write(UC_ARM_REG_PC, pc + 4)

    def press(self, name):
        words = [0, 0, 0]
        if name:
            w, b = KEYBIT[name]
            words[w] |= 1 << b
        self.mu.mem_write(KEYS, struct.pack('<3I', *words))

    def on_code(self, mu, addr, size, ud):
        R = mu.reg_read
        ret = lambda v=0: mu.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
        if addr == EXIT:
            self.result = R(UC_ARM_REG_R0)
            mu.emu_stop()
            return
        name = self.stub.get(addr)
        if name is not None:
            a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]
            if name == 'malloc':
                p = self.heap + 0x40
                self.heap = (p + a[0] + 0xFFF) & ~0xFFF
                return ret(p)
            if name == 'bzero':
                mu.mem_write(a[0], bytes(a[1]))
                return ret(0)
            if name == 'memcpy':
                mu.mem_write(a[0], bytes(mu.mem_read(a[1], a[2])))
                return ret(a[0])
            if name == 'file_path':
                mu.mem_write(a[0], struct.pack('<I', a[1]))
                return ret(0)
            if name == 'file_open':
                path = self.cstr(self.word(a[0]))
                h = self.next_handle
                self.next_handle += 1
                if a[1] == 0:
                    if path not in self.files:
                        return ret(0)
                    self.handles[h] = [self.files[path], 0, path]
                else:
                    self.handles[h] = [None, 0, path]
                    self.out[h] = bytearray()
                mu.mem_write(a[0] + 8, struct.pack('<I', h))
                return ret(FILE_OK)
            if name == 'file_write':
                if a[0] in self.out:
                    self.out[a[0]] += bytes(mu.mem_read(a[1], a[2]))
                    mu.mem_write(a[3], struct.pack('<I', a[2]))
                    return ret(FILE_OK)
                return ret(0)
            if name == 'file_close':
                h = self.word(a[0] + 8)
                if h in self.out:                                    # a written file appears on the card
                    path = self.handles[h][2]
                    self.files[path] = bytes(self.out.pop(h))
                    self.saved.append(path)
                return ret(0)
            if name == 'tk_dly_tsk':
                self.dly += 1
                if self.release:
                    self.press(None)
                    self.release = 0
                else:
                    item = self.script[self.step] if self.step < len(self.script) else None
                    if isinstance(item, tuple):                      # (key, number of delays it stays down)
                        self.press(item[0])
                        self.hold = self.hold + 1 if self.hold else 1
                        if self.hold < item[1]:
                            return ret(0)
                        self.hold = 0
                    else:
                        self.press(item)
                    if self.step >= len(self.script) and self.stop_at_end:
                        mu.mem_write(STOP, struct.pack('<I', 1))     # the loader asks the application to leave
                    self.step += 1
                    self.release = 1
                if self.dly > 4000:
                    mu.emu_stop()
                return ret(0)
            return ret(1 if name in ('tk_cre_tsk', 'tk_sta_tsk') else 0)
        if addr in (PC_IDS, PC_ID2, PC_VALID, PC_WRITE, PC_WRITE1, PC_LISTS):
            a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]
            self.pc_order.append(addr)
            if addr == PC_IDS:
                mu.mem_write(a[1], struct.pack('<H', 0x700 + a[0] - 0x1c + 8))
                mu.mem_write(a[2], bytes([a[0] & 0xff]))
                mu.mem_write(a[3], bytes(1))
                ret(1)
            elif addr == PC_ID2:
                ret(0x1246 + a[0] - 0x708)
            elif addr == PC_VALID:
                ret(1)
            elif addr == PC_WRITE:
                self.pc_settings.append((a[0], bytes(mu.mem_read(a[1], a[2]))))
                ret(0)
            elif addr == PC_WRITE1:
                self.pc_settings.append((a[1], bytes(mu.mem_read(a[2], a[3]))))
                ret(0)
            else:
                ret(0)
            self.resume = R(UC_ARM_REG_LR)
            mu.emu_stop()
            return
        if addr in (PC_SCAN, PC_RECORD, PC_CURVE, PC_SET_CURVE, PC_SET):
            a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1)]
            data = self.files.get('A:' + chr(92) + 'NIKON' + chr(92) + 'CUSTOMPC' + chr(92) + 'PICCON%02d.NP3' % ((a[0] - 0xc7) & 0xff))
            self.pc_order.append(addr)
            if addr == PC_SCAN:
                self.pc_listed = True
                ret(0)
            elif addr == PC_RECORD:
                if self.pc_listed and data is not None and len(data) == 0x342:
                    mu.mem_write(a[1], data[0x18:0x2c] + bytes(6) + bytes(range(1, 0x13)))
                    ret(1)
                else:
                    ret(0)
            elif addr == PC_CURVE:
                if data is None or self.word(PC_BUSY):
                    ret(0)
                else:
                    mu.mem_write(PC_BLOCK, data[0xfc:0x33e])
                    mu.mem_write(PC_BUSY, struct.pack('<I', 1))
                    ret(PC_BLOCK)
            elif addr == PC_SET_CURVE:
                self.pc_curve[a[0]] = bytes(mu.mem_read(a[1], 0x242))
                ret(0)
            else:
                self.pc_record[a[0]] = bytes(mu.mem_read(a[1], 0x60))
                ret(0)
            self.resume = R(UC_ARM_REG_LR)
            mu.emu_stop()
            return
        if addr == CLOCK:                                            # tk_get_otm(SYSTIM *)
            self.ms += 7
            mu.mem_write(R(UC_ARM_REG_R0), struct.pack('<2I', 0, self.ms))
            ret(0)
            self.resume = R(UC_ARM_REG_LR)
            mu.emu_stop()
            return
        if 0x102E38B8 <= (addr & ~1) <= 0x102E38C0:                  # folder listing
            folder, cb = self.cstr(R(UC_ARM_REG_R0)), R(UC_ARM_REG_R2)
            lr = R(UC_ARM_REG_LR)
            entry = self.heap + 0x40
            self.heap += 0x1000
            for path in sorted(self.files):
                name8 = path[len(folder):]
                if path.startswith(folder) and '\\' not in name8:
                    mu.mem_write(entry, bytes(0x220))
                    if name8.endswith('.CUBE'):
                        name8 = name8[:-5] + '.cube'                 # the card gives the name as it was written
                    mu.mem_write(entry, name8.encode() + b'\0')
                    mu.mem_write(entry + 0x20E, struct.pack('<H', 0x20))
                    mu.mem_write(entry + 0x218, struct.pack('<I', len(self.files[path])))
                    mu.reg_write(UC_ARM_REG_LR, DIRLIST_RET)
                    mu.reg_write(UC_ARM_REG_R0, entry)
                    mu.emu_start(cb, DIRLIST_RET, count=200000)
            mu.reg_write(UC_ARM_REG_R0, LIST_END)
            self.resume = lr
            mu.emu_stop()
            return
        if addr & ~1 == FW_READCTX:
            ctx = struct.unpack('<III', bytes(mu.mem_read(R(UC_ARM_REG_R0), 12)))
            h = self.handles.get(ctx[2])
            if h is None or h[0] is None:
                mu.mem_write(R(UC_ARM_REG_R3), struct.pack('<I', 0))
                ret(0x04390085)
            else:
                data = h[0][h[1]:h[1] + R(UC_ARM_REG_R2)]
                mu.mem_write(R(UC_ARM_REG_R1), data)
                h[1] += len(data)
                mu.mem_write(R(UC_ARM_REG_R3), struct.pack('<I', len(data)))
                ret(FILE_OK)
            self.resume = R(UC_ARM_REG_LR)
            mu.emu_stop()

    def session(self, script, stop_at_end=False):
        """One run of the application from its entry to its return."""
        mu = self.mu
        magic, hdr, ver, image_size, bss, entry, reloc_off, reloc_count = struct.unpack_from('<IHHIIIII', self.nka, 0)
        image = bytearray(self.nka[hdr:hdr + image_size])
        for i in range(reloc_count):
            site, = struct.unpack_from('<I', image, reloc_off + 4 * i)
            struct.pack_into('<I', image, site, struct.unpack_from('<I', image, site)[0] + APP)
        mu.mem_write(APP, bytes(image) + bytes(bss))
        self.script, self.step, self.dly, self.release, self.result, self.resume = ['LEFT'] + script, 0, 0, 0, None, None
        self.handles, self.out, self.next_handle = {}, {}, 3
        self.hold, self.stop_at_end = 0, stop_at_end
        mu.mem_write(STOP, bytes(4))
        self.press(None)
        for reg, v in ((UC_ARM_REG_SP, STACK), (UC_ARM_REG_R0, API), (UC_ARM_REG_R1, 0), (UC_ARM_REG_R2, 0), (UC_ARM_REG_LR, EXIT)):
            mu.reg_write(reg, v)
        start = APP + entry
        try:
            for _ in range(400000):
                mu.emu_start(start, 0, count=2_000_000_000)
                if self.resume is None:
                    break
                start, self.resume = self.resume, None
        except UcError as e:
            self.problems.append('EMU ERROR %s pc %#x lr %#x' % (e, mu.reg_read(UC_ARM_REG_PC), mu.reg_read(UC_ARM_REG_LR)))
        if self.step < len(self.script):
            self.problems.append('script not played: step %d of %d' % (self.step, len(self.script)))
        return self.result

    def picture_control(self, curve):
        """Another Picture Control is set: the firmware's six source tables hold its curve."""
        for k in range(6):
            self.mu.mem_write(SRC + k * 0x200, struct.pack('<205H', *curve) + b'\0\0')

    def power_cycle(self):
        """Camera off and on: stock code, no resident block."""
        self.mu.mem_write(self.phys(TARGET), ORIGINAL)
        self.mu.mem_write(self.phys(TARGET2), ORIGINAL2)
        self.mu.mem_write(CELL, bytes(8))
        self.mu.ctl_flush_tb()                                       # the translated code of the old bytes

    def firmware_colour(self, processors=(0, 1)):
        """The firmware loads the colour of a Picture Control: 0x100e279a(handle, G). -> the register writes."""
        mu = self.mu
        mu.mem_write(GREC, GREC_BYTES)
        keep, self.imp = self.imp, {}
        for p in processors:
            regs = {UC_ARM_REG_R4: 0x44444444, UC_ARM_REG_R5: 0x55555555, UC_ARM_REG_R6: 0x66666666,
                    UC_ARM_REG_R7: 0x77777777, UC_ARM_REG_R8: 0x88888888, UC_ARM_REG_SP: STACK - 0x10000}
            for reg, v in regs.items():
                mu.reg_write(reg, v)
            mu.reg_write(UC_ARM_REG_R0, (H0, H1)[p])
            mu.reg_write(UC_ARM_REG_R1, GREC)
            mu.reg_write(UC_ARM_REG_LR, FWRET | 1)
            mu.emu_start(TARGET2 | 1, FWRET, count=2000000)
            assert mu.reg_read(UC_ARM_REG_PC) == FWRET, hex(mu.reg_read(UC_ARM_REG_PC))
            for reg, v in regs.items():
                assert mu.reg_read(reg) == v, 'callee-saved register or stack changed'
        assert self.read(GREC, 0xb0) == GREC_BYTES, 'G was changed'
        wrote, self.imp = self.imp, keep
        self.imp.update(wrote)
        return wrote

    def matrix(self, p):
        """The nine numbers of the matrix registers of a processor."""
        w = [self.imp.get(MATRIX_REG + (p << 18) + 4 * i) for i in range(5)]
        if None in w:
            return None
        u = [w[0] & 0xffff, w[1] >> 16, w[1] & 0xffff, w[2] >> 16, w[2] & 0xffff, w[3] >> 16, w[3] & 0xffff, w[4] >> 16, w[4] & 0xffff]
        return [x - 0x1000 if x & 0x800 else x for x in u]

    def firmware_load(self, processors=(0, 1), tables=range(6)):
        """The firmware loads its tables: 0x100e271e(handle, S) with stock sources."""
        mu = self.mu
        s = SRC + 0x2000
        mu.mem_write(s, struct.pack('<6I', *[SRC + k * 0x200 if k in tables else 0 for k in range(6)]))
        for p in processors:
            regs = {UC_ARM_REG_R4: 0x44444444, UC_ARM_REG_R5: 0x55555555, UC_ARM_REG_R6: 0x66666666,
                    UC_ARM_REG_R7: 0x77777777, UC_ARM_REG_R8: 0x88888888, UC_ARM_REG_SP: STACK - 0x10000}
            for reg, v in regs.items():
                mu.reg_write(reg, v)
            mu.reg_write(UC_ARM_REG_R0, (H0, H1)[p])
            mu.reg_write(UC_ARM_REG_R1, s)
            mu.reg_write(UC_ARM_REG_LR, FWRET | 1)
            mu.emu_start(TARGET | 1, FWRET, count=2000000)
            assert mu.reg_read(UC_ARM_REG_PC) == FWRET, hex(mu.reg_read(UC_ARM_REG_PC))
            for reg, v in regs.items():
                assert mu.reg_read(reg) == v, 'callee-saved register or stack changed'
        assert self.read(s, 24) == struct.pack('<6I', *[SRC + k * 0x200 if k in tables else 0 for k in range(6)]), 'S was changed'


def mixed(c):
    """C (six numbers, 1024 = 1) times the firmware matrix, as colour_apply does it."""
    out = [0] * 9
    for i in range(3):
        y = FW_MATRIX[i] + ((c[0] * FW_MATRIX[3 + i] + c[1] * FW_MATRIX[6 + i] + 512) >> 10)
        cb = (c[2] * FW_MATRIX[3 + i] + c[3] * FW_MATRIX[6 + i] + 512) >> 10
        cr = (c[4] * FW_MATRIX[3 + i] + c[5] * FW_MATRIX[6 + i] + 512) >> 10
        out[i], out[3 + i], out[6 + i] = [max(-2047, min(2047, v)) for v in (y, cb, cr)]
    return out


def colour_reference(path):
    """The colour of a 3D .cube in floating point: M (rows add up to 1) over a 9-point lattice -> C in Y, Cb, Cr."""
    import numpy as np
    size, rows = 0, []
    for line in Path(path).read_text().splitlines():
        t = line.split()
        if t and t[0] == 'LUT_3D_SIZE':
            size = int(t[1])
        elif len(t) == 3 and t[0][0] in '-.0123456789':
            rows.append([float(x) for x in t])
    lut = np.clip(np.array(rows).reshape(size, size, size, 3), 0, 1)             # [b][g][r]
    grid = min(size, 9)
    at = [(k * (size - 1) + (grid - 1) // 2) // (grid - 1) for k in range(grid)]
    f = np.array([[lut[i, i, i, c] for i in at] for c in range(3)])
    m = np.zeros((3, 3))
    for c in range(3):
        a, bb = (c + 1) % 3, (c + 2) % 3
        u, w, y = [], [], []
        for kb in range(grid):
            for kg in range(grid):
                for kr in range(grid):
                    k = (kr, kg, kb)
                    u.append(f[a][k[a]] - f[c][k[c]]); w.append(f[bb][k[bb]] - f[c][k[c]])
                    y.append(lut[at[kb], at[kg], at[kr], c] - f[c][k[c]])
        (ma, mb), *_ = np.linalg.lstsq(np.array([u, w]).T, np.array(y), rcond=None)
        m[c][a], m[c][bb], m[c][c] = ma, mb, 1 - ma - mb
    k709 = np.array([[0.2126, 0.7152, 0.0722], [-0.2126 / 1.8556, -0.7152 / 1.8556, 0.5], [0.5, -0.7152 / 1.5748, -0.0722 / 1.5748]])
    c = k709 @ m @ np.linalg.inv(k709)
    return [round(float(v) * 1024) for v in (c[0][1], c[0][2], c[1][1], c[1][2], c[2][1], c[2][2])]


def close(a, b, tolerance):
    return a is not None and len(a) >= 205 and max(abs(x - y) for x, y in zip(a[:205], b)) <= tolerance


def main():
    b = Bench()
    checks = []

    def check(name, ok):
        checks.append(bool(ok))
        print(('PASS ' if ok else 'FAIL ') + name)

    def imp_is(processor, tables, tolerance=0):
        """Every table of the processor holds tables[channel] (and the closing zero)."""
        return all(close(b.imp_table(processor, k), tables[k >> 1], tolerance) and b.imp_table(processor, k)[205] == 0
                   for k in range(6))

    def both(tables, tolerance=0):
        return imp_is(0, tables, tolerance) and imp_is(1, tables, tolerance)

    stock3 = [STOCK] * 3
    PC2 = [v * 85 // 100 for v in STOCK]                              # two other Picture Controls
    PC3 = [v * 70 // 100 for v in STOCK]
    NEAR = [max(0, v - 20) for v in STOCK]                            # the first one, a little different (a slider)
    # entries: 0 MODE, 1 LIVE, 2 BACKGROUND, 3 OFF, 4.. the built-in curves, the card files by name, the tools
    names = list(LOOKS)
    cubes = [n[len('A:\\LUT\\'):] for n in b.files if n.endswith(('.CUB', '.CUBE')) and len(n) < 7 + 28]
    shown = sorted(cubes + ['MYLOOK.NKC'])
    first_file = 4 + len(names)
    index = {n: 4 + i for i, n in enumerate(names)}
    index.update({n: first_file + i for i, n in enumerate(shown)})
    unbind = first_file + len(shown)
    convert, save, window, install, remove = unbind + 1, unbind + 2, unbind + 3, unbind + 4, unbind + 5
    colour, ctest, preview = remove + 1, remove + 2, remove + 3
    total = preview + 2
    at = [3]

    def go(to):
        steps = (to - at[0]) % total
        at[0] = to
        return ['DOWN'] * steps if steps <= total // 2 else ['UP'] * (total - steps)

    # ---- before anything: the stock function
    colour_ref = b.firmware_colour()
    b.imp.clear()
    b.firmware_load()
    check('stock function: both processors get the six stock tables', both(stock3))
    stock_writes = dict(b.imp)

    # ---- session 1: choose LOG10 (installs the hook), leave
    r = b.session(go(index['LOG10']) + ['OK', 'MENU'])
    check('session 1 returns 0x600d', r == 0x600d)
    block = b.word(CELL + 4)
    patch = b.read(TARGET, 10)
    check('hook: jump to the stub in the block, cells published',
          b.word(CELL) == 0x3354554c and patch == bytes.fromhex('dff804f000bf') + struct.pack('<I', (block + 0x200) | 1)
          and b.word(block) == 0x5234554c)
    stock_code = open(EG_PATH, 'rb').read()
    check('the code after the 10 bytes of each hook is untouched',
          b.read(TARGET + 10, TARGET2 - TARGET - 10) == stock_code[TARGET + 10 - EG_BASE:TARGET2 - EG_BASE]
          and b.read(TARGET2 + 10, 0x80) == stock_code[TARGET2 + 10 - EG_BASE:][:0x80]
          and b.read(TARGET2, 10) == bytes.fromhex('dff804f000bf') + struct.pack('<I', (block + 0x39a0) | 1))
    check('LOG10 armed for all Picture Controls, no live write before the firmware has loaded',
          b.word(block + 4) == 0 and b.word(block + 0x38) == 1 and b.word(block + 0x3c) == 1 and b.imp == stock_writes)
    log10 = look('LOG10')
    first = b.files.get(r'A:\NIKON\CUSTOMPC\PICCON01.NP3', b'')
    check('first start: the Picture Control files of the built-in curves are written (PICCON01.NP3 = LOG10, byte for byte)',
          first == make_np3.np3('LOG10', log10[1]) and r'A:\NIKON\CUSTOMPC\PICCON16.NP3' in b.files
          and r'A:\NIKON\CUSTOMPC\PICCON17.NP3' not in b.files)
    b.imp.clear()
    b.firmware_load()
    check('firmware load: both processors get LOG10', both(log10))
    check('stub: loads 1/1, handles, six stock tables captured, signature of the Picture Control',
          struct.unpack('<2I', b.read(block + 0xc, 8)) == (1, 1) and struct.unpack('<2I', b.read(block + 0x14, 8)) == (H0, H1)
          and b.word(block + 0x34) == 0x3f
          and all(list(struct.unpack('<205H', b.read(block + 0x400 + k * 0x1a0, 410))) == STOCK for k in range(6))
          and list(struct.unpack('<4H', b.read(block + 0x40, 8))) == [STOCK[40], STOCK[90], STOCK[132], STOCK[190]])
    b.imp.clear()
    b.firmware_load(processors=(0,), tables=(0, 3))
    check('firmware load of two tables only: just those two are written',
          sorted(b.imp) == sorted([TABLE_BASE[0] + 4 * i for i in range(103)] + [TABLE_BASE[3] + 4 * i for i in range(103)]))
    b.picture_control(PC2)
    b.imp.clear()
    b.firmware_load()
    check('mode ALL: another Picture Control gets LOG10 too', both(log10))
    b.picture_control(STOCK)
    b.firmware_load()

    # ---- session 2: a .cube, convert all, save, OFF, a user .NKC, then BY PICTURE CONTROL and a binding
    at[0] = index['LOG10']                                           # the cursor starts on the armed curve
    marks = {}
    script = []

    def mark(name):
        marks[len(script) + 1] = name                                # + the sacrificial first key

    snapshots = {}
    script += go(index['SUNSET.CUBE']) + ['OK']; mark('sunset')
    script += go(convert) + ['OK']; mark('converted')
    script += go(save) + ['OK']; mark('saved')
    script += go(3) + ['OK']; mark('off')
    script += go(index['MYLOOK.NKC']) + ['OK']; mark('mylook')
    script += go(index['NLOG']) + ['OK']; mark('nlog')
    script += go(0) + ['OK']; mark('bypc')
    script += go(index['LOG8']) + ['OK']; mark('bound')
    script += go(window) + ['OK']
    script += ['MENU']

    # take a snapshot of the IMP model when the key after a marked one is about to be pressed
    real_press = b.press

    def press(name):
        if name is not None and b.step in marks and marks[b.step] not in snapshots:   # once (a held key presses again)
            snapshots[marks[b.step]] = dict(b.imp)
        real_press(name)
    b.press = press
    b.imp.clear()
    r = b.session(script)
    b.press = real_press
    check('session 2 returns 0x600d, the whole script played', r == 0x600d and not b.problems)

    def snap_is(name, processor, tables, tolerance=0):
        keep, b.imp = b.imp, snapshots.get(name, {})
        try:
            return imp_is(processor, tables, tolerance)
        finally:
            b.imp = keep

    def snap_both(name, tables, tolerance=0):
        return snap_is(name, 0, tables, tolerance) and snap_is(name, 1, tables, tolerance)

    golden_table = look('GOLDEN')[1]
    reference = {n: make_luts.cube_to_tables(LUT / (n + '.cube'), stock3) for n in make_luts.samples()}
    reference['ALIAS~1'] = reference['CROSS']
    check('SUNSET.cube chosen: converted in the camera, both processors get it (reference within 3 of 29271)',
          snap_both('sunset', reference['SUNSET'], 3))
    worst = 0
    converted = 0
    for n, tables in reference.items():
        data = b.files.get('A:\\LUT\\' + n + '.NKC')
        if data is None or len(data) != 1272 or data[:4] != b'NKC2':
            continue
        got = [list(struct.unpack_from('<206H', data, 16 + c * 412)) for c in range(3)]
        worst = max([worst] + [abs(x - y) for c in range(3) for x, y in zip(got[c][:205], tables[c])])
        converted += all(got[c][205] == 0 for c in range(3))
    check('CONVERT ALL: %d of %d .cube saved as .NKC, worst difference to the reference %d' % (converted, len(reference), worst),
          converted == len(reference) and worst <= 3)
    capture = b.files.get('A:\\LUT\\CAPTURE.NKC', b'')
    check('SAVE CAPTURE: LUTLAB.BIN, LUTLAB.LCD and CAPTURE.NKC = the stock curve',
          len(b.files.get('A:\\LUTLAB.BIN', b'')) == 0x3f04 and len(b.files.get('A:\\LUTLAB.LCD', b'')) == 0x400
          and capture[16:16 + 410] == struct.pack('<205H', *STOCK))
    check('OFF, live: both processors stock again', snap_both('off', stock3))
    np3_ok, np3_worst = 0, 0
    wanted = [(n, look(n)[1]) for n in names]
    for n in shown:
        base = n.rsplit('.', 1)[0]
        wanted.append((base, golden_table if base == 'MYLOOK' else reference[base][1]))
    for i, (n, table) in enumerate(wanted, 1):
        data = b.files.get(r'A:\NIKON\CUSTOMPC\PICCON%02d.NP3' % i, b'')
        want = make_np3.np3(n, table)
        if len(data) != 0x342 or data[:0x13c] != want[:0x13c] or data[-4:] != bytes(4):
            continue
        got, ref = struct.unpack('>257H', data[0x13c:0x33e]), struct.unpack('>257H', want[0x13c:0x33e])
        np3_worst = max([np3_worst] + [abs(x - y) for x, y in zip(got, ref)])
        np3_ok += i > len(names) or data == want
    check('WRITE PIC.CONTROL FILES: %d of %d .NP3 as make_np3.py writes them (the built-in ones byte for byte, the .cube ones '
          'within %d of 32767)' % (np3_ok, len(wanted), np3_worst), np3_ok == len(wanted) and np3_worst <= 8)
    golden = look('GOLDEN')
    check('MYLOOK.NKC (a curve file of the card): loaded and applied', snap_both('mylook', golden))
    check('NLOG applied', snap_both('nlog', look('NLOG')))
    log8 = look('LOG8')
    check('MODE: BY PICTURE CONTROL with no binding: stock on the screen at once', snap_both('bypc', stock3))
    check('LOG8 chosen in that mode: bound to the Picture Control that is set, live', snap_both('bound', log8) and b.word(block + 4) == 1)
    b.picture_control(PC2)
    b.imp.clear()
    b.firmware_load()
    check('another Picture Control (not bound) stays stock', both([PC2] * 3))
    b.picture_control(NEAR)
    b.imp.clear()
    b.firmware_load()
    check('the bound Picture Control again (20 of 29271 away): LOG8', both(log8))

    # ---- session 3: the second Picture Control gets NLOG, the third a curve file of the card
    b.picture_control(PC2)
    b.firmware_load()
    at[0] = 3
    r = b.session(go(index['NLOG']) + ['OK', 'MENU'])
    check('session 3: NLOG bound to the second Picture Control, live', r == 0x600d and both(look('NLOG')))
    b.picture_control(PC3)
    b.firmware_load()
    at[0] = 3
    r = b.session(go(index['MYLOOK.NKC']) + ['OK', 'MENU'])
    check('session 3b: MYLOOK.NKC bound to the third Picture Control', r == 0x600d and both(golden))
    seen = []
    for curve, want in ((STOCK, log8), (PC2, look('NLOG')), (PC3, golden), (STOCK, log8)):
        b.picture_control(curve)
        b.imp.clear()
        b.firmware_load()
        seen.append(both(want))
    check('switching the Picture Control switches the curve: LOG8 / NLOG / MYLOOK / LOG8', all(seen))
    config = b.files.get('A:\\LUT\\LUTLAB.CFG', b'')
    check('settings saved on the card (mode, the curve for all, three bindings)',
          len(config) == 360 and config[:4] == b'LCF4' and struct.unpack_from('<I', config, 4)[0] == 1
          and sum(struct.unpack_from('<I', config, 40 + 40 * i + 8)[0] for i in range(8)) == 3)

    # ---- power off and on, one bound file deleted from the card: the first start restores the rest
    b.power_cycle()
    del b.files['A:\\LUT\\MYLOOK.NKC']
    b.picture_control(STOCK)
    b.imp.clear()
    b.firmware_load()
    check('after power-on the firmware is stock', both(stock3) and b.read(TARGET, 10) == ORIGINAL)
    r = b.session(['MENU'])
    block2 = b.word(CELL + 4)
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('first start after power-on: hook installed again from LUTLAB.CFG, the missing file dropped',
          r == 0x600d and block2 != block and b.read(TARGET, 10)[:6] == bytes.fromhex('dff804f000bf')
          and 'DROPPED, NOT ON THE CARD: MYLOOK.NKC' in log and log.count('  RESTORED ') == 3)
    seen = []
    for curve, want in ((STOCK, log8), (PC2, look('NLOG')), (PC3, [PC3] * 3)):
        b.picture_control(curve)
        b.imp.clear()
        b.firmware_load()
        seen.append(both(want))
    check('restored bindings work: LOG8 / NLOG, the dropped one is stock', all(seen))
    config = b.files.get('A:\\LUT\\LUTLAB.CFG', b'')
    check('the dropped binding is gone from the settings',
          sum(struct.unpack_from('<I', config, 40 + 40 * i + 8)[0] for i in range(8)) == 2)

    # ---- session 5: CLEAR ALL BINDINGS, mode ALL, a curve, the background mode with its hot keys, ended by the loader
    at[0] = 3
    b.imp.clear()
    marks.clear()
    snapshots.clear()
    script = []
    script += go(unbind) + ['OK']; mark('unbound')
    script += go(0) + ['OK']; mark('mode all')
    script += go(index['GOLDEN']) + ['OK'] + go(2) + ['OK']; mark('golden')
    script += ['DELETE']; mark('bg off')
    script += ['DELETE']; mark('bg log10')
    script += [('OK', 130)]; mark('bg log8')                         # OK held for more than 0.7 s
    script += ['OK']; mark('bg short ok')                            # a short OK does nothing
    script += ['LEFT']
    b.press = press
    r = b.session(script, stop_at_end=True)
    b.press = real_press
    check('session 5 (background) returns 0x600d when the loader asks', r == 0x600d and not b.problems)
    check('CLEAR ALL BINDINGS: stock; MODE ALL: the curve kept for all (NLOG) is back',
          snap_both('unbound', [PC3] * 3) and snap_both('mode all', look('NLOG')))
    check('background: GOLDEN stays when the menu is left', snap_both('golden', golden))
    check('background: DELETE -> OFF -> LOG10', snap_is('bg off', 0, [PC3] * 3) and snap_is('bg log10', 1, log10))
    check('background: OK held -> LOG8, a short OK changes nothing',
          snap_is('bg log8', 0, log8) and snap_is('bg short ok', 1, log8) and imp_is(0, log8))
    check('background: the camera screen is as it was (label removed)',
          not any(b.read(COLOR, 1440 * 32)) and not any(b.read(ALPHA, 720 * 32)))
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('the log keeps the earlier runs and has the background session',
          log.count('==== LUTLAB 2.8') >= 3 and 'BACKGROUND END, SWITCHES 00000003' in log)

    # ---- colour: the second hook, COLOR TEST, the matrix of a .cube, COLOR FROM LUT
    block = b.word(CELL + 4)
    b.imp.clear()
    through = b.firmware_colour()
    stubs = b.read(block + 0x200, 0x200) + b.read(block + 0x39a0, 0x380)
    check('colour hook: the jump at 0x100e279a; the firmware call writes what the stock function wrote; G kept; no stub refers to the application',
          b.read(TARGET2, 10) == bytes.fromhex('dff804f000bf') + struct.pack('<I', (block + 0x39a0) | 1)
          and through == colour_ref and len(colour_ref) > 20 and b.matrix(0) == FW_MATRIX == b.matrix(1)
          and b.read(block + 0x3d20, 0x160) == GREC_BYTES * 2 and b.word(block + 0x3e80) == 3
          and not any(APP <= struct.unpack_from('<I', stubs, i)[0] < APP + 0x40000 for i in range(0, len(stubs), 4)))
    b.firmware_load()
    check('a curve without colour: the firmware matrix is left alone', b.matrix(0) == FW_MATRIX == b.matrix(1) and both(log8)
          and b.word(block + 0x3e94) == 0)
    mono = FW_MATRIX[:3] + [0] * 6
    at[0] = index['LOG8']
    r = b.session(go(ctest) + ['OK', 'MENU'])
    live_mono = b.matrix(0) == mono == b.matrix(1)
    b.imp.clear(); b.firmware_colour(); b.firmware_load()
    check('COLOR TEST: MONO: the chroma rows are zero, at once and after a firmware load; the Y row and the curve stay',
          r == 0x600d and live_mono and b.matrix(0) == mono == b.matrix(1) and both(log8))
    at[0] = index['LOG8']
    r = b.session(go(ctest) + ['OK', 'MENU'])
    double = mixed([0, 0, 2048, 0, 0, 2048])
    check('COLOR TEST: X2: the chroma rows doubled %s' % double[3:], r == 0x600d and b.matrix(0) == double == b.matrix(1)
          and double[3:] == [-86, -1128, 1216, 1002, -1030, 28])
    at[0] = index['LOG8']
    r = b.session(go(ctest) + ['OK', 'MENU'])
    check('COLOR TEST: OFF: the firmware matrix is back', r == 0x600d and b.matrix(0) == FW_MATRIX == b.matrix(1))
    at[0] = index['LOG8']
    shot = {}
    script = go(index['BLEACH.CUBE']) + [(None, 60), 'OK', 'MENU']
    idle = len(script) - 2 + 1                                       # the step of OK (+ the sacrificial first key)

    def press_shot(name):
        if b.step == idle and not shot:
            shot['rows'] = b.read(COLOR + 11 * 32 * 1440, 64 * 1440)
        real_press(name)
    b.press = press_shot
    r = b.session(script)
    b.press = real_press
    cm = list(struct.unpack('<6h', b.read(block + 0x3e98, 12)))
    want = colour_reference(LUT / 'BLEACH.cube')
    rows = shot.get('rows', bytes(64 * 1440))
    org, lut = rows[:30 * 1440], rows[32 * 1440:62 * 1440]
    check('menu: the cursor rests on BLEACH.CUBE -> two rows of patches, the LUT row differs from the ORG row',
          any(org[96 * 2:]) and any(lut[96 * 2:]) and org[96 * 2:1440] != lut[96 * 2:1440] and org[96 * 2:1440] == org[-1440 + 96 * 2:])
    check('BLEACH.cube: colour matrix %s, floating point reference %s, written at once' % (cm, want),
          r == 0x600d and max(abs(x - y) for x, y in zip(cm, want)) <= 8 and b.matrix(0) == mixed(cm) == b.matrix(1)
          and b.word(block + 0x3e90) & 1 and 250 < cm[2] < 800 and 250 < cm[5] < 800)
    b.imp.clear(); b.firmware_colour(); b.firmware_load()
    check('BLEACH.cube after a firmware load: its curves and its colour', b.matrix(0) == mixed(cm) == b.matrix(1)
          and both(reference['BLEACH'], 3))
    at[0] = index['BLEACH.CUBE']
    r = b.session(go(colour) + ['OK', 'MENU'])
    config = b.files.get('A:\\LUT\\LUTLAB.CFG', b'')
    check('COLOR FROM LUT: OFF: the firmware matrix, the curves stay, kept in the settings',
          r == 0x600d and b.matrix(0) == FW_MATRIX == b.matrix(1) and both(reference['BLEACH'], 3)
          and struct.unpack_from('<I', config, 8)[0] == 3)
    at[0] = index['BLEACH.CUBE']
    r = b.session(go(colour) + ['OK'] + go(index['MATRIX']) + ['OK', 'MENU'])
    film = list(struct.unpack('<6h', b.read(block + 0x3e98, 12)))
    check('COLOR FROM LUT: ON; MATRIX (built in) has saturation 0.8: %s' % film,
          r == 0x600d and b.matrix(0) == mixed(film) == b.matrix(1) and abs(film[2] - 819) <= 3 and abs(film[5] - 819) <= 3
          and max(abs(v) for v in (film[0], film[1], film[3], film[4])) <= 3)
    at[0] = index['MATRIX']
    r = b.session(go(index['LOG8']) + ['OK', 'MENU'])
    check('LOG8 again: no colour, the firmware matrix', r == 0x600d and b.matrix(0) == FW_MATRIX == b.matrix(1) and both(log8))

    # ---- the preview on live view: every curve, DELETE = next, DELETE held = back, OK held = without the LUT
    at[0] = index['LOG8']
    b.imp.clear()
    marks.clear()
    snapshots.clear()
    script = []
    script += go(preview) + ['OK']
    script += ['DELETE']; mark('p next')
    script += [('OK', 130)]; mark('p without')
    script += [('OK', 130)]; mark('p with')
    script += [('DELETE', 130)]; mark('p back')
    script += ['LEFT']
    b.press = press
    r = b.session(script, stop_at_end=True)
    b.press = real_press
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('preview: DELETE -> LOG12, OK held -> without the LUT, OK held -> LOG12, DELETE held -> LOG8',
          r == 0x600d and not b.problems and snap_both('p next', look('LOG12')) and snap_both('p without', [PC3] * 3)
          and snap_both('p with', look('LOG12')) and snap_both('p back', log8) and 'PREVIEW END, SWITCHES 00000002' in log
          and not any(b.read(COLOR, 1440 * 32)))

    # ---- session 6: REMOVE HOOK
    at[0] = index['LOG8']
    r = b.session(go(remove) + ['OK', 'MENU'])
    check('REMOVE HOOK: stock bytes back, the firmware tables written back',
          r == 0x600d and b.read(TARGET, 10) == ORIGINAL and b.read(TARGET2, 10) == ORIGINAL2 and both([PC3] * 3))
    b.imp.clear()
    b.firmware_load()
    check('after REMOVE the firmware loads its own tables', both([PC3] * 3))
    # ---- session 7: ADD LUTS TO PIC.CONTROL. C-2 is used by somebody else, C-5 already carries NOIR
    PC_TABLE = 0xc292e418
    b.mu.mem_write(PC_TABLE + 0x1d * 0x58, b'\x01\0\0\0' + b'MINE'.ljust(20, b'\0'))
    b.mu.mem_write(PC_TABLE + 0x20 * 0x58, b'\x01\0\0\0' + b'NOIR'.ljust(20, b'\0'))
    at[0] = index['LOG8']
    r = b.session(go(install) + ['OK'])
    for k in range(0x1c, 0x25):                                      # the cells as the program left them in the table
        if b.read(PC_TABLE + k * 0x58, 1)[0] == 1 and b.read(PC_TABLE + k * 0x58 + 4, 4) != b'MINE':
            b.pc_record[k] = bytes(b.read(PC_TABLE + k * 0x58 + 4, 0x54))
    got = {k: v[:20].rstrip(b'\0').decode() for k, v in b.pc_record.items()}
    new = {k: v for k, v in b.pc_record.items() if k != 0x20}
    order = [got[k] for k in sorted(got) if k != 0x20]
    card = sorted({n[len('A:' + chr(92) + 'LUT' + chr(92)):].rsplit('.', 1)[0] for n in b.files
                   if n.startswith('A:' + chr(92) + 'LUT' + chr(92)) and n.endswith(('.CUB', '.CUBE', '.NKC'))})
    builtin = ['LOG10', 'MATRIX', 'NLOG', 'LOG12', 'LOG8', 'FLAT', 'CINE', 'FADE', 'PUNCH']
    files_in = [n for n in order if n in card]
    rest = [n for n in order if n not in card]
    print('cells', {hex(k): v for k, v in sorted(got.items())}, 'card', card)
    check('ADD LUTS: the card listed first; the used cell C-2 is not written; NOIR goes to the cell that has it',
          r == 0x600d and not b.problems and b.pc_order[0] == PC_SCAN and 0x1d not in b.pc_curve and PC_SET not in b.pc_order
          and got.get(0x20) == 'NOIR' and set(b.pc_record) == set(range(0x1c, 0x25)) - {0x1d})
    check('the LUT files of the card first, under their own names, then the built-in curves',
          len(files_in) >= 1 and order[:len(files_in)] == files_in == sorted(files_in)
          and rest == builtin[:len(rest)])
    check('each cell: a curve block, the settings copied as the menu does, nothing left busy',
          all(len(b.pc_curve.get(k, b'')) == 0x242 for k in b.pc_record)
          and any(v[0x18:0x1d] == b'NOIR' + bytes(1) and v[0xfc:0x33e] == b.pc_curve.get(0x20) for k, v in b.files.items() if k.endswith('.NP3'))
          and all(g[0x2c:0x3e] == g[0x1a:0x2c] == bytes(range(1, 0x13)) and g[0x14:0x1a] == bytes([1, 0, 0, 0, 0, 0]) for g in new.values())
          and all(sorted(i for i, d in b.pc_settings if d == g) == [0x708 + k - 0x1c] * 2 + [0x1246 + k - 0x1c] for k, g in new.items())
          and all(b.read(0xc292fd88 + k * 0x58, 0x58) == b'\x01\0\0\0' + g for k, g in new.items())
          and b.pc_order.count(PC_LISTS) == len(new) == 7 and b.read(PC_TABLE + 0x20 * 0x58 + 24, 0x40) == bytes(0x40)
          and b.word(PC_BUSY) == 0 and not any(b.read(COLOR, 1440 * 32)))
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('the log tells it', 'PICTURE CONTROL: LOADED 8 OF 9, CELLS LEFT AS THEY WERE 1' in log and 'C-2 USED MINE' in log
          and '4 CELL STORED' in log and '4E LISTS' in log and 'T1 DONE' in log and '+500 MS, ALIVE' in log and 'ITS CURVE ONLY' in log and 'NO FREE CELL FOR' in log)
    print('---- A:\\LUTLAB.TXT (the last 8 KB) ----')
    print(log)
    for p in b.problems:
        print('PROBLEM', p)
    print('%d of %d checks passed' % (sum(checks), len(checks)))
    return 0 if all(checks) and not b.problems else 1


if __name__ == '__main__':
    sys.exit(main())
