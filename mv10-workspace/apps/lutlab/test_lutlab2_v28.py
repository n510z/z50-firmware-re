#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unicorn bench for LUTLAB V28 (apps/lutlab/lutlab2_v28.c): the built application, relocated as the flashed
loader would load it, on the firmware image with its own page table (MMU on, the code runs from the RAM copy).

Real: the application; the firmware functions 0x100e271e (curves), 0x100e279a (colour), the WHOLE imp_config
0x100e19f2 with a synthetic P (the FROM ZERO hook is its entry), the table loaders and the applier writers.
Model: loader services, scripted keys, a card with the LUT folder and the stale PICCON files, the folder
listing 0x102E38BA, the ctx file read 0x102E37B8, the clock 0x10036174, the two processor objects, the
camera's own Picture Control calls (the cells, the curve blocks) and the LCD registers.

The "firmware builds a picture" event is the bench calling imp_config(handle, P, 0, 0) with a synthetic P
(53 pointers, only the slots B3 located are non-zero), between the sessions of the application. FROM ZERO:
with OFF every MMIO write must equal the stock run byte in byte; with ON and the MONOCHROME P on input the
mono registers are off, the matrix is C x the BASE one, the tables are the BASE ones.

Usage: python -B test_lutlab2_v28.py [EG image] [SNAKE.NKA]
"""
import re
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

EG_PATH = sys.argv[1] if len(sys.argv) > 1 else r'C:\tmp\z50-r2\work\b6\eg1630_026000.bi'
NKA_PATH = sys.argv[2] if len(sys.argv) > 2 else str(HERE.parent / 'out' / 'lutlab2_v28' / 'SNAKE.NKA')
LUT = HERE / 'LUT'
EG_BASE = 0x10020000
APP, API, STUBS, HEAP = 0xC8000010, 0xC7000000, 0xC7100000, 0xCA000000
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
EXIT, FWRET, STACK = 0xC7100F80, 0xC7100FA0, 0xC7400000
TARGET, CLOCK = 0x100e271e, 0x10036174
ORIGINAL = bytes.fromhex('70b50c00054638d02368')
TARGET2 = 0x100e279a                                                 # the colour function (handle, G)
ORIGINAL2 = bytes.fromhex('70b50c0005463ad030f0')
IMPCFG = 0x100e19f2                                                  # imp_config (handle, P, init, p4)
ORIGINAL3 = bytes.fromhex('2de9f0410d460446 4ff0'.replace(' ', ''))  # the first 10 bytes of the entry
MONO_REG = 0x20380018
GREC = 0xC1A10000                                                    # a colour record: the matrix seen on the camera, a pattern
FW_MATRIX = [189, 325, -3, -43, -564, 608, 501, -515, 14]
# the synthetic P of a job: 53 pointers, only the slots of the B3 report are non-zero
PDATA = 0xC1B00000
P_APPLIER, P_G, P_SPTRS, P_STBL = PDATA + 0x100, PDATA + 0x200, PDATA + 0x400, PDATA + 0x500
P_19PTRS, P_19TBL = PDATA + 0x1100, PDATA + 0x1300         # the tables of S end at +0x109c: no overlap
P_22CELL, P_T257 = PDATA + 0x1C10, PDATA + 0x1A00
P_129CELLS, P_129TBL = PDATA + 0x2300, PDATA + 0x2400      # 5 x 0x108 -> up to +0x2928
P_10PTRS, P_10A, P_10B = PDATA + 0x2A00, PDATA + 0x2B00, PDATA + 0x2D00
P_11PTRS, P_11A, P_11B = PDATA + 0x2E00, PDATA + 0x2F00, PDATA + 0x3100
LTBL_BASE = 0x2014A000
LTBLASET = [0x20142100, 0x20144604, 0x20144770]
B5 = Path(r'Z:\proshivka\isledovania\2026-12-03-round2-lut-opengate\b5-lut-fit\out')
HASSEY_TABLE = [int(v) for v in re.findall(r'\d+', (B5 / 'lut_builtin_hasselblad.h').read_text(encoding='utf-8')
                                           .split('HASSEY_CURVE[205]')[1].split('};')[0])][:205]
GREC_BYTES = struct.pack('<10H', *[v & 0xfff for v in FW_MATRIX], 0) + bytes((i * 7 + 3) & 0xff for i in range(0xb0 - 20))
MATRIX_REG = 0x20380b00
CELL = 0xD0395EF0
G, H0, H1, SRC = 0xC180AFC4, 0xC1900000, 0xC1900100, 0xC1A00000
FW_DIRLIST, FW_READCTX = 0x102E38BA, 0x102E37B8
# the firmware's custom Picture Control calls (modelled): list the card, entry of a file, its curve block, set a slot
PC_SCAN, PC_RECORD, PC_CURVE, PC_SET_CURVE, PC_SET = 0x101e956a, 0x1041e796, 0x101ae248, 0x101ed302, 0x1041e66e
PC_BUSY, PC_BLOCK = 0xc18e86fc, 0xc28b10d2
PC_OWN = 0xc28a31ec                                                  # the curve blocks of C-1.. as the camera holds them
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
    """Keys are upper case (the application asks in capitals, the card does not care about case).
    The curve files of agent B5 (NKC2, 1272 bytes) and 120 generated files go here too (FILES_MAX 512)."""
    files = {}
    for path in sorted(LUT.iterdir()):
        if path.suffix in ('.cube', '.NKC'):
            files['A:\\LUT\\' + path.name.upper()] = path.read_bytes()
    files['A:\\LUT\\ALIAS~1.CUB'] = (LUT / 'CROSS.cube').read_bytes()
    files['A:\\LUT\\A NAME THAT IS MUCH TOO LONG FOR THE MENU.CUBE'] = b'x'
    files['A:\\LUT\\MYLOOK.NKC'] = b'NKC1' + b'MYLOOK'.ljust(12, b'\0') + (LUT / 'GOLDEN.NKC').read_bytes()[16:]
    files['A:\\LUT\\INDEX.TXT'] = b'x'
    files['A:' + chr(92) + 'NIKON' + chr(92) + 'CUSTOMPC' + chr(92) + 'PICCON97.NP3'] = b'NCP\0' + bytes(0x33e)
    files['A:' + chr(92) + 'NIKON' + chr(92) + 'CUSTOMPC' + chr(92) + 'PICCON99.NP3'] = b'NCP\0' + bytes(0x33e)
    return files


class Bench:
    def __init__(self):
        eg = open(EG_PATH, 'rb').read()
        self.nka = open(NKA_PATH, 'rb').read()
        assert eg[TARGET - EG_BASE:TARGET - EG_BASE + 10] == ORIGINAL, 'the image does not have the stock function'
        assert eg[IMPCFG - EG_BASE:IMPCFG - EG_BASE + 10] == ORIGINAL3, 'the image does not have the stock imp_config'
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        mu.mem_map(EG_BASE & ~0xFFFFF, (len(eg) + (EG_BASE & 0xFFFFF) + 0xFFFFF) & ~0xFFFFF)
        mu.mem_write(EG_BASE, eg)
        mu.mem_map(0x80000000, 0x20000000)
        mu.mem_map(0xC0000000, 0x10000000)
        mu.mem_map(0xD0000000, 0x02000000)
        mu.mem_map(0x20000000, 0x00400000)           # LCD registers and both IMP blocks
        mu.mem_map(0x0, 0x1000)                      # the table copy machine dereferences one null [S]; a page of zeros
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
        self.p_bank = 0
        self.lcd_writes = []
        self.heap = HEAP
        self.files = card()
        self.saved = []
        self.ms = 0
        self.reject_slots = set()
        mu.hook_add(UC_HOOK_MEM_WRITE, self.on_imp, begin=0x20380000, end=0x203FFFFF)
        mu.hook_add(UC_HOOK_MEM_WRITE, self.on_imp, begin=LTBL_BASE, end=LTBL_BASE + 0x1000)   # the LCD LUT memory
        for at in LTBLASET:
            mu.hook_add(UC_HOOK_MEM_WRITE, self.on_imp, begin=at, end=at + 4)                  # the LTBLASET candidates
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
        mask = (1 << (8 * size)) - 1                                        # the applier writes bytes too
        if size == 4:
            self.imp[address] = value & 0xffffffff
        else:
            keep = self.imp.get(address, 0)
            shift = 8 * (address & (4 - size))                              # a sub-word write of a mapped word
            base = address & ~3
            keep = self.imp.get(base, mu.mem_read(base, 4)[0] if False else 0)
            self.imp[base] = (keep & ~(0xffffffff << shift) & 0xffffffff) | ((value & mask) << shift)
        if 0x20140000 <= address < 0x20150000:
            self.lcd_writes.append((address, value))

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
                if self.dly > 20000:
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
                if (a[0] - 0x1c) not in self.reject_slots:               # the model of a silent discard
                    mu.mem_write(PC_OWN + (a[0] - 0x1c) * 0x248, self.pc_curve[a[0]])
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
        mu.ctl_flush_tb()                                        # the patched entries must be retranslated
        return self.result

    def picture_control(self, curve):
        """Another Picture Control is set: the firmware's six source tables hold its curve."""
        for k in range(6):
            self.mu.mem_write(SRC + k * 0x200, struct.pack('<205H', *curve) + b'\0\0')

    def power_cycle(self):
        """Camera off and on: stock code, no resident block."""
        self.mu.mem_write(self.phys(TARGET), ORIGINAL)
        self.mu.mem_write(self.phys(TARGET2), ORIGINAL2)
        self.mu.mem_write(self.phys(IMPCFG), ORIGINAL3)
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
        mu.ctl_flush_tb()
        return wrote

    def matrix(self, p):
        """The nine numbers of the matrix registers of a processor."""
        w = [self.imp.get(MATRIX_REG + (p << 18) + 4 * i) for i in range(5)]
        if None in w:
            return None
        u = [w[0] & 0xffff, w[1] >> 16, w[1] & 0xffff, w[2] >> 16, w[2] & 0xffff, w[3] >> 16, w[3] & 0xffff, w[4] >> 16, w[4] & 0xffff]
        return [x - 0x1000 if x & 0x800 else x for x in u]

    def build_p(self, applier, matrix, t65=100, t129=8, t162=0x30, t130=0x40, t257=0, curves=None, bank=None):
        """A synthetic P of a job (53 pointers, only the located slots are non-zero):
        applier = the six bytes +0x26..+0x2b, matrix = the nine signed numbers of the CSC matrix A
        (12-bit, units of 512), the tables are deterministic so the registers can be checked.
        Every P gets its own PDATA bank of 0x4000 bytes: the tables and the applier of one job are
        not overwritten by another build (round 6: the shared PDATA made every later job read the
        last built P)."""
        mu = self.mu
        if bank is None:
            bank = self.p_bank
            self.p_bank += 1
        base = PDATA + bank * 0x4000
        p = [0] * 53
        p[0] = base + 0x100; p[0x10] = base + 0x2A00; p[0x11] = base + 0x2E00; p[0x15] = base + 0x200; p[0x17] = base + 0x400
        p[0x19] = base + 0x1100; p[0x22] = base + 0x1C10                # P[0x22] -> a cell with the pointer
        for k in range(5):
            p[0x23 + k] = base + 0x2300 + 4 * k                         # one cell each
        mu.mem_write(base + 0x100, bytes(0x40))
        mu.mem_write(base + 0x100 + 0x26, bytes(applier))
        g = bytearray(0xb0)
        for i, v in enumerate(list(matrix) + [0]):
            struct.pack_into('<H', g, i * 2, v & 0xfff)
        mu.mem_write(base + 0x200, bytes(g))
        if curves is None:
            curves = [make_luts.STOCK] * 3
        mu.mem_write(base + 0x400, struct.pack('<6I', *[base + 0x500 + k * 0x200 for k in range(6)]))
        for k in range(6):
            mu.mem_write(base + 0x500 + k * 0x200, struct.pack('<205H', *curves[k >> 1]) + b'\0\0')
        mu.mem_write(base + 0x1100, struct.pack('<6I', *[base + 0x1300 + k * 0x108 for k in range(6)]))  # direct pointers
        for k in range(6):
            mu.mem_write(base + 0x1300 + k * 0x108, struct.pack('<66H', *([t65 + k] * 65 + [0])))
        mu.mem_write(base + 0x1C10, struct.pack('<I', base + 0x1A00))
        mu.mem_write(base + 0x1A00, struct.pack('<258H', *[t257 + i * 32 for i in range(257)] + [0]))
        for k in range(5):
            mu.mem_write(base + 0x2300 + 4 * k, struct.pack('<I', base + 0x2400 + k * 0x108))
            mu.mem_write(base + 0x2400 + k * 0x108, struct.pack('<130H', *([t129 + k] * 129 + [0])))
        mu.mem_write(base + 0x2A00, struct.pack('<2I', base + 0x2B00, base + 0x2D00))
        mu.mem_write(base + 0x2B00, struct.pack('<162H', *([t162] * 162)))
        mu.mem_write(base + 0x2D00, struct.pack('<130H', *([t130] * 130)))
        mu.mem_write(base + 0x2E00, struct.pack('<2I', base + 0x2F00, base + 0x3100))
        mu.mem_write(base + 0x2F00, struct.pack('<162H', *([t162 + 1] * 162)))
        mu.mem_write(base + 0x3100, struct.pack('<130H', *([t130 + 1] * 130)))
        return struct.pack('<53I', *p)

    def imp_config(self, p_bytes, processors=(0,), init=0, hooked=True):
        """The firmware builds a job: the WHOLE native imp_config runs on a synthetic P. -> the MMIO writes.
        The FROM ZERO hook is the patched entry of imp_config; the bench stops at its resume point
        0x100e19fe (a plain thumb bx on the camera) and continues with a new emu_start - the same state,
        only the unicorn translation boundary."""
        mu = self.mu
        bank = (struct.unpack_from('<I', p_bytes, 0)[0] - PDATA) // 0x4000   # p[0] = the applier pointer of its bank
        mu.mem_write(PDATA + bank * 0x4000, p_bytes)
        keep, self.imp = self.imp, {}
        for p in processors:
            regs = {UC_ARM_REG_R4: 0x44444444, UC_ARM_REG_R5: 0x55555555, UC_ARM_REG_R6: 0x66666666,
                    UC_ARM_REG_R7: 0x77777777, UC_ARM_REG_R8: 0x88888888, UC_ARM_REG_SP: STACK - 0x10000}
            for reg, v in regs.items():
                mu.reg_write(reg, v)
            mu.reg_write(UC_ARM_REG_R0, (H0, H1)[p])
            mu.reg_write(UC_ARM_REG_R1, PDATA + bank * 0x4000)   # the P of this job: its own bank
            mu.reg_write(UC_ARM_REG_R2, init)
            mu.reg_write(UC_ARM_REG_R3, 0)
            mu.reg_write(UC_ARM_REG_LR, FWRET | 1)
            # imp_config's callers bl to it, so [sp] must hold the return address for its epilogue
            sp0 = STACK - 0x10000 - 4
            mu.mem_write(sp0, struct.pack('<I', FWRET))
            mu.reg_write(UC_ARM_REG_SP, sp0)
            # stage A: the trampoline (stash, the displaced prologue, zero_edit) and imp_config up to the
            # applier call; unicorn stops cleanly on arrival at 0x100e1a2a (until) - no stale chain runs
            mu.emu_start(IMPCFG | 1, 0x100e1a2a, count=4000000)
            assert mu.reg_read(UC_ARM_REG_PC) == 0x100e1a2a, 'stage A: %#x' % mu.reg_read(UC_ARM_REG_PC)
            if hooked:
                assert mu.reg_read(UC_ARM_REG_R4) == (H0, H1)[p] and mu.reg_read(UC_ARM_REG_R5) == PDATA + bank * 0x4000                     and mu.reg_read(UC_ARM_REG_R7) == 0, 'the displaced prologue is wrong'
                assert mu.reg_read(UC_ARM_REG_SP) == sp0 - 56, 'the trampoline frame is wrong'
            else:
                assert mu.reg_read(UC_ARM_REG_SP) == sp0 - 24, 'the stock frame is wrong'
            mu.reg_write(UC_ARM_REG_LR, FWRET | 1)
            mu.emu_start(0x100e1a2a | 1, FWRET, count=4000000)
            assert mu.reg_read(UC_ARM_REG_PC) == FWRET, 'imp_config did not return: %#x' % mu.reg_read(UC_ARM_REG_PC)
            assert mu.reg_read(UC_ARM_REG_SP) == sp0, 'the stack is not back'
            for reg, v in regs.items():
                if reg == UC_ARM_REG_SP:
                    assert mu.reg_read(reg) == sp0, 'the stack is not back'
                else:
                    assert mu.reg_read(reg) == v, 'callee-saved register changed in imp_config'
        wrote, self.imp = self.imp, keep
        self.imp.update(wrote)
        mu.ctl_flush_tb()
        return wrote

    def applier_regs(self, writes=None):
        w = self.imp if writes is None else writes
        return [w.get(0x203800f8 + 4 * i) for i in range(6)]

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
    return mixed_over(c, FW_MATRIX)


def mixed_over(c, s):
    """C times the matrix s (the BASE one in FROM ZERO), as colour_apply does it."""
    out = [0] * 9
    for i in range(3):
        y = s[i] + ((c[0] * s[3 + i] + c[1] * s[6 + i] + 512) >> 10)
        cb = (c[2] * s[3 + i] + c[3] * s[6 + i] + 512) >> 10
        cr = (c[4] * s[3 + i] + c[5] * s[6 + i] + 512) >> 10
        out[i], out[3 + i], out[6 + i] = [max(-2047, min(2047, v)) for v in (y, cb, cr)]
    return out


def colour_yc(m):
    """lut_core.h colour_yc: a 3x3 matrix in R'G'B' (1024 = 1) -> the six numbers in Y, Cb, Cr."""
    k = [3483, 11718, 1183, -1877, -6315, 8192, 8192, -7441, -751]
    back = [16384, 0, 25802, 16384, -3069, -7670, 16384, 30402, 0]
    t = [(m[i * 3] * back[j] + m[i * 3 + 1] * back[3 + j] + m[i * 3 + 2] * back[6 + j] + 8192) >> 14
         for i in range(3) for j in range(3)]
    full = [(k[i * 3] * t[j] + k[i * 3 + 1] * t[3 + j] + k[i * 3 + 2] * t[6 + j] + 8192) >> 14
            for i in range(3) for j in range(3)]
    return [full[1], full[2], full[4], full[5], full[7], full[8]]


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
    # entries: 0 MODE, 1 LIVE, 2 BACKGROUND, 3 OFF, 4..20 the built-in curves (17 with HASSEY), the card files
    # by name, the tools, then the FROM ZERO block and the exit
    names = list(LOOKS)
    nb = len(names) + 1                                               # the built-ins of the menu, HASSEY included
    cubes = [n[len('A:\\LUT\\'):] for n in b.files if n.endswith(('.CUB', '.CUBE')) and len(n) < 7 + 28]
    shown = sorted(cubes + ['MYLOOK.NKC'])
    first_file = 4 + nb
    index = {n: 4 + i for i, n in enumerate(names + ['HASSEY'])}
    index.update({n: first_file + i for i, n in enumerate(shown)})
    unbind = first_file + len(shown)
    convert, save, window, install, remove = unbind + 1, unbind + 2, unbind + 3, unbind + 4, unbind + 5
    colour, ctest, preview = remove + 1, remove + 2, remove + 3
    zero, basea, baseb, baseuse, flat, pcbind, view, ramp = (preview + k for k in range(1, 9))
    total = ramp + 2
    at = [3]

    def go(to):
        steps = (to - at[0]) % total
        at[0] = to
        return ['DOWN'] * steps if steps <= total // 2 else ['UP'] * (total - steps)

    # ---- before anything: the stock function and the stock imp_config on a synthetic P
    colour_ref = b.firmware_colour()
    b.imp.clear()
    b.firmware_load()
    check('stock function: both processors get the six stock tables', both(stock3))
    stock_writes = dict(b.imp)
    P_STD = b.build_p([0x10, 0x11, 0x12, 0x13, 0x14, 0x15], FW_MATRIX, curves=[PC2, PC2, PC2])
    b.imp.clear()
    imp_std = b.imp_config(P_STD, hooked=False)
    stock_imp = dict(imp_std)
    check('stock imp_config (the whole native function, synthetic P): the applier bytes in 0x203800f8..10c, '
          'the matrix like on the camera, the tables and the gain slots loaded, the mono register untouched',
          len(stock_imp) > 300 and b.applier_regs(imp_std) == [0x10, 0x11, 0x12, 0x13, 0x14, 0x15]
          and b.matrix(0) == FW_MATRIX and imp_std.get(MONO_REG) is None
          and b.imp_table(0, 0)[:205] == PC2 and b.imp_table(0, 3)[:205] == PC2
          and imp_std.get(0x203844c8) == 0x00080008
          and imp_std.get(0x203842c0) == 0x00200000)                         # the t257 table
    b.imp = dict(stock_writes)                                              # the baseline for the session checks

    # ---- session 1: choose LOG10 (installs the hooks), leave
    r = b.session(go(index['LOG10']) + ['OK', 'MENU'])
    check('session 1 returns 0x600d', r == 0x600d)
    block = b.word(CELL + 4)
    patch = b.read(TARGET, 10)
    check('hooks: jump to the stubs in the block, cells published',
          b.word(CELL) == 0x3854344c and patch == bytes.fromhex('dff804f000bf') + struct.pack('<I', (block + 0x200) | 1)
          and b.word(block) == 0x3852344c)
    stock_code = open(EG_PATH, 'rb').read()
    check('the code after the 10 bytes of each hook is untouched',
          b.read(TARGET + 10, TARGET2 - TARGET - 10) == stock_code[TARGET + 10 - EG_BASE:TARGET2 - EG_BASE]
          and b.read(TARGET2 + 10, 0x80) == stock_code[TARGET2 + 10 - EG_BASE:][:0x80]
          and b.read(TARGET2, 10) == bytes.fromhex('dff804f000bf') + struct.pack('<I', (block + 0x39a0) | 1)
          and b.read(IMPCFG, 10) == bytes.fromhex('dff804f000bf') + struct.pack('<I', (block + 0x4000) | 1)
          and b.read(IMPCFG + 10, 0x40) == stock_code[IMPCFG + 10 - EG_BASE:][:0x40])
    check('LOG10 armed for all Picture Controls, no live write before the firmware has loaded',
          b.word(block + 4) == 0 and b.word(block + 0x38) == 1 and b.word(block + 0x3c) == 1 and b.imp == stock_writes)
    log10 = look('LOG10')
    first = b.files.get(r'A:\NIKON\CUSTOMPC\PICCON01.NP3', b'')
    check('first start: the Picture Control files of the built-in curves are written (PICCON01.NP3 = LOG10, byte for byte, '
          'PICCON17 = HASSEY), the stale PICCON25/27 are blanked',
          first == make_np3.np3('LOG10', log10[1]) and r'A:\NIKON\CUSTOMPC\PICCON17.NP3' in b.files
          and b.files[r'A:\NIKON\CUSTOMPC\PICCON97.NP3'] == b'NCPX'
          and b.files[r'A:\NIKON\CUSTOMPC\PICCON99.NP3'] == b'NCPX')
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('the cleanup of the stale PICCON files is in the log', 'OLD PICCON FILES BLANKED' in log)
    b.imp.clear()
    b.imp_config(P_STD, processors=(0,))
    check('imp_config through the hooks: processor 0 gets LOG10, the firmware matrix is left alone, G captured',
          b.imp_table(0, 0)[:205] == log10[0] and b.imp_table(0, 1)[:205] == log10[0] and b.matrix(0) == FW_MATRIX
          and b.read(block + 0x3d20, 20) == b.read(P_G, 20) and b.word(block + 0x3e80) == 1)
    b.imp.clear()
    b.firmware_load()
    check('firmware load: both processors get LOG10', both(log10))
    check('stub: loads 1/1, handles, six stock tables captured, signature of the Picture Control',
          struct.unpack('<2I', b.read(block + 0xc, 8)) == (2, 1) and struct.unpack('<2I', b.read(block + 0x14, 8)) == (H0, H1)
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
    gam22_green = look('GAMMA22')[1]
    for dst, src in (('B5HASSEY', 'HASSEY.NKC'), ('B5ARCTIC', 'ARCTIC.NKC'), ('B5TEALOR', 'TEAL_ORANGE.NKC')):
        data5 = (B5 / src).read_bytes()                              # the NKC2 files of agent B5, curve for curve
        reference[dst] = [list(struct.unpack_from('<205H', data5, 16 + c * 412)) for c in range(3)]
    reference['B5HASSEY'] = [list(HASSEY_TABLE)] * 3                 # the curve of the file, and the matrix is checked below
    check('SUNSET.cube chosen: converted in the camera, both processors get it (reference within 3 of 29271)',
          snap_both('sunset', reference['SUNSET'], 3))
    worst = 0
    converted = 0
    convert_keys = [n for n in reference if not n.startswith('B5')]      # B5*.NKC join the card later (checked there)
    for n, tables in reference.items():
        if n.startswith('B5'):
            continue
        data = b.files.get('A:\\LUT\\' + n + '.NKC')
        if data is None or len(data) != 1272 or data[:4] != b'NKC2':
            continue
        got = [list(struct.unpack_from('<206H', data, 16 + c * 412)) for c in range(3)]
        worst = max([worst] + [abs(x - y) for c in range(3) for x, y in zip(got[c][:205], tables[c])])
        converted += all(got[c][205] == 0 for c in range(3))
    check('CONVERT ALL: %d of %d .cube saved as .NKC, worst difference to the reference %d' % (converted, len(convert_keys), worst),
          converted == len(convert_keys) and worst <= 3)
    capture = b.files.get('A:\\LUT\\CAPTURE.NKC', b'')
    check('SAVE CAPTURE: LUTLAB.BIN (the v28 block, 0x8054), LUTLAB.LCD, the BASE dump and CAPTURE.NKC = the stock curve',
          len(b.files.get('A:\\LUTLAB.BIN', b'')) == 0x8054 and len(b.files.get('A:\\LUTLAB.LCD', b'')) == 0x400
          and capture[16:16 + 410] == struct.pack('<205H', *STOCK))
    check('OFF, live: both processors stock again', snap_both('off', stock3))
    np3_ok, np3_worst = 0, 0
    wanted = ([(n, look(n)[1]) for n in names] + [('HASSEY', HASSEY_TABLE)])
    for n in shown:
        base = n.rsplit('.', 1)[0]
        if base.startswith('GEN'):
            tbl = gam22_green
        elif base in reference:
            tbl = reference[base][1]
        else:
            tbl = golden_table
        wanted.append((base, tbl))
    wanted = wanted[:96]                                              # the app numbers PICCON01..96 at most (n < 97)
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
          len(config) == 384 and config[:4] == b'LCF5' and struct.unpack_from('<I', config, 4)[0] == 1
          and sum(struct.unpack_from('<I', config, 40 + 40 * i + 8)[0] for i in range(8)) == 3)

    # ---- power off and on, one bound file deleted from the card: the first start restores the rest
    b.power_cycle()
    del b.files['A:\\LUT\\MYLOOK.NKC']
    # the app's menu drops the deleted file at the next scan (one entry fewer, everything after
    # MYLOOK shifts one up) - the model mirrors the application, it does not weaken anything
    shown.remove('MYLOOK.NKC'); index.pop('MYLOOK.NKC', None)
    unbind -= 1; convert -= 1; save -= 1; window -= 1; install -= 1; remove -= 1
    colour -= 1; ctest -= 1; preview -= 1
    zero -= 1; basea -= 1; baseb -= 1; baseuse -= 1; flat -= 1; pcbind -= 1; view -= 1; ramp -= 1
    total -= 1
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
          log.count('==== LUTLAB V28') >= 3 and 'BACKGROUND END, SWITCHES 00000003' in log)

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
    check('REMOVE HOOK: stock bytes back on all three hooks, the firmware tables written back',
          r == 0x600d and b.read(TARGET, 10) == ORIGINAL and b.read(TARGET2, 10) == ORIGINAL2
          and b.read(IMPCFG, 10) == ORIGINAL3 and both([PC3] * 3))
    b.imp.clear()
    b.firmware_load()
    check('after REMOVE the firmware loads its own tables', both([PC3] * 3))
    # ---- session 7: ADD LUTS TO PIC.CONTROL. C-2 is used by somebody else, C-5 already carries NOIR.
    # The hook is disarmed for the test (fix 1 of doc 14), the curves are read back (fix 2), C-9 discards
    # its curve (the model of the silent discard of Z30), the probe file with the sliders 01 01 is written.
    PC_TABLE = 0xc292e418
    b.mu.mem_write(PC_TABLE + 0x1d * 0x58, b'\x01\0\0\0' + b'MINE'.ljust(20, b'\0'))
    b.mu.mem_write(PC_TABLE + 0x20 * 0x58, b'\x01\0\0\0' + b'NOIR'.ljust(20, b'\0'))
    b.reject_slots = {8}                                                 # C-9: the cell does not hold the curve
    at[0] = index['LOG8']
    r = b.session(go(index['LOG8']) + ['OK'] + go(install) + ['OK'])
    block = b.word(CELL + 4)     # the re-install moves the resident block: the checks read the new one
    check('ADD LUTS: the hook is disarmed for the camera test (armed 0, bindings cleared)',
          r == 0x600d and b.word(block + 0x38) == 0
          # bind_t in the resident block is {u16 sig[4]; u32 used} = 12 bytes (round 8: the stride
          # 40 belonged to config_bind_t on the card, not to the block, and read sig[0..1] instead)
          and sum(struct.unpack_from('<I', b.read(block + 0x50 + 12 * i + 8, 4), 0)[0] != 0 for i in range(8)) == 0)
    b.picture_control(STOCK)
    b.imp.clear()
    b.firmware_load()
    check('after the disarm the firmware loads its own tables (the hook is on, the LUT is not)',
          both(stock3))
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
    check('the readbacks of fix 2: every file read back, the curve of C-9 rejected by the cell, the probe 01 01 written',
          # 8 files reach cells, C-9 (VINTAGE) is rejected by the modelled silent discard -> 7 OK (round 8)
          'FILE READBACK DIFFERS' not in log and log.count('3 CURVE READBACK OK') == 7
          and 'CURVE REJECTED: THE CELL DOES NOT HOLD THE CURVE' in log and b.word(block + 0x3f30) == 1
          and 'PROBE PICCON98.NP3: THE LAST CURVE WITH THE SLIDERS 01 01' in log)
    probe = b.files.get(r'A:\NIKON\CUSTOMPC\PICCON98.NP3', b'')
    check('the probe file holds the sliders 01 01 of doc 03 (ours are ff/80)',
          len(probe) == 0x342 and all(probe[0x48 + 10 * i:0x4a + 10 * i] == b'\x01\x01' for i in range(18)))
    print('---- A:\\LUTLAB.TXT (the last 8 KB) ----')
    # ---- the new-block card: GEN files (the FILES_MAX test) and the B5 NKC2 files join the card now;
    # a session makes the app rescan, so the menu grows - this block navigates with its own counter
    gam22 = make_luts.table(make_luts.looks()['GAMMA22'][1], 1)
    for src, dst in (('HASSEY.NKC', 'B5HASSEY.NKC'), ('ARCTIC.NKC', 'B5ARCTIC.NKC'), ('TEAL_ORANGE.NKC', 'B5TEALOR.NKC')):
        b.files['A:\\LUT\\' + dst] = (B5 / src).read_bytes()
    for i in range(300):    # GEN000..GEN299: FILES_MAX 512, the entries beyond the old 255
        gen = gam22 if i <= 5 else [(v * (i + 1)) // 301 for v in gam22]   # every file its own curve
        b.files['A:\\LUT\\GEN%03d.NKC' % i] = b'NKC1' + ('GEN%03d' % i).ljust(12, chr(0)).encode() + \
            b''.join(struct.pack('<206H', *gen + [0]) for _ in range(3))
    r = b.session(['MENU'])                                              # rescan
    allnames = [n[len('A:\\LUT\\'):] for n in b.files
                if n.startswith('A:\\LUT\\') and n.endswith(('.CUB', '.CUBE', '.NKC')) and len(n) < 7 + 28]
    cubes2 = sorted(n for n in allnames if n.endswith(('.CUB', '.CUBE')))
    shown2 = []
    for n in sorted(allnames):
        base2 = n.rsplit('.', 1)[0]
        if n.endswith(('.CUB', '.CUBE')):
            shown2.append(n)
        # STOCK.NKC is hidden by the application (hidden(): a curve file that is built in) - the
        # model mirrors that rule (round 8: the extra entry shifted every go2 beyond GEN005 by one)
        elif not any(base2 == c.rsplit('.', 1)[0] for c in cubes2) and base2 not in names and base2 not in ('HASSEY', 'CAPTURE', 'STOCK'):
            shown2.append(n)
    total2 = total + len(shown2) - len(shown)
    d = len(shown2) - len(shown)      # the menu grew: every entry after the files moves after them
    unbind += d; convert += d; save += d; window += d; install += d; remove += d
    colour += d; ctest += d; preview += d
    zero += d; basea += d; baseb += d; baseuse += d; flat += d; pcbind += d; view += d; ramp += d
    total += d
    at2 = [at[0]]

    def go2(to):
        steps = (to - at2[0]) % total2
        at2[0] = to
        return ['DOWN'] * steps if steps <= total2 // 2 else ['UP'] * (total2 - steps)
    idx2 = {}
    for i, n in enumerate(shown2):
        idx2[n] = first_file + i

    SIG_NEAR = 64                                                   # the tolerance of the application

    def sig_near(a, c):
        return all(abs(x - y) <= SIG_NEAR for x, y in zip(a, c))

    def sync(t):
        """The menu start cursor by the rule of the application (slot_for_now + the start loop;
        the identical rule exists in 2.8, so this is the intended behaviour, the model mirrors it):
        the bound curve of the current Picture Control, the curve for all in mode ALL/FROM ZERO,
        otherwise OFF."""
        slot = -1
        if b.word(block + 0x3f04) or b.word(block + 4) == 0:        # FROM ZERO or mode ALL
            slot = 0 if b.word(block + 0x38) else -1                # armed: the curve for all
        else:
            sig = struct.unpack('<4H', b.read(block + 0x40, 8))
            found = -1
            for i in range(8):
                if b.word(block + 0x50 + 12 * i + 8) and sig_near(sig, struct.unpack('<4H', b.read(block + 0x50 + 12 * i, 8))):
                    found = i
            slot = found + 1 if found >= 0 else -1
        t[0] = 3                                                    # OFF
        if slot >= 0:
            nm = b.read(block + 0xb0 + 28 * slot, 28).split(b'\0')[0].decode('ascii', 'replace')
            t[0] = idx2.get(nm, index.get(nm, 3))

    # ---- FROM ZERO: OFF equals the stock run byte in byte; SET BASE A/B; a MONOCHROME PC on the input
    P_FLAT = b.build_p([0x20, 0x21, 0x22, 0x23, 0x24, 0x25], [201, 309, -7, -21, -580, 590, 520, -530, 10],
                       t65=200, t129=40, t162=0x50, t130=0x60, t257=0x4000, curves=[PC3, PC3, PC3])
    P_BASEB = b.build_p([0x30, 0x31, 0x32, 0x33, 0x34, 0x35], FW_MATRIX, t65=300, t129=80, t162=0x70, t130=0x80)
    P_MONO = b.build_p([0x10, 0x01, 0x12, 0x13, 0x14, 0x15], [189, 325, -3, 0, 0, 0, 0, 0, 0],
                       t65=110, t129=90, t162=0x90, t130=0xa0)
    sync(at2)
    r = b.session(go2(3) + ['OK', 'MENU'])                                # OFF: armed 0, no binding
    check('OFF session', r == 0x600d and b.word(block + 0x38) == 0)
    b.imp.clear()
    got_off = b.imp_config(P_STD, processors=(0,))
    _d = sorted(set(stock_imp) | set(got_off))
    _diff = [(hex(a), stock_imp.get(a), got_off.get(a)) for a in _d if stock_imp.get(a) != got_off.get(a)][:6]
    print('R6 OFF: n_stock', len(stock_imp), 'n_got', len(got_off), 'diffs', _diff)
    check('FROM ZERO OFF: every MMIO write equals the stock run byte in byte (the whole imp_config with a MONO-like P on input)',
          got_off == stock_imp)

    # ---- the NKC2 files of agent B5 (round 2): nkc_load must accept them, the matrix goes to the registers
    sync(at2)
    r = b.session(go2(idx2['B5HASSEY.NKC']) + ['OK'] + go2(idx2['B5ARCTIC.NKC']) + ['OK'] +
                  go2(idx2['B5TEALOR.NKC']) + ['OK', 'MENU'])
    teal = (B5 / 'TEAL_ORANGE.NKC').read_bytes()
    m9_teal = list(struct.unpack('<9h', teal[1252:1270]))
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    print('R6 B5: setH', 'SET B5HASSEY.NKC' in log, 'setA', 'SET B5ARCTIC.NKC' in log,
          'bothTeal', both(reference['B5TEALOR']), 'mx', b.matrix(0) == mixed(colour_yc(m9_teal)),
          'mx0', b.matrix(0))
    check('B5 NKC2 files (1272 bytes, curves + matrix) accepted by nkc_load: HASSEY and ARCTIC loaded '
          '(SET lines in the log), TEAL_ORANGE applied with its own matrix',
          r == 0x600d and 'SET B5HASSEY.NKC' in log and 'SET B5ARCTIC.NKC' in log
          and both(reference['B5TEALOR']) and b.matrix(0) == mixed(colour_yc(m9_teal)))

    sync(at2)
    r = b.session(go2(basea) + ['OK', 'MENU'])                            # SET BASE A: waits for a job
    check('SET BASE A waits for the next job', r == 0x600d and b.word(block + 0x3f10) == 0 and b.word(block + 0x3f14) == 0)
    b.imp.clear()
    b.imp_config(P_FLAT)                                                 # the job of the FLAT PC: the capture
    print('R6 BASEA: have', b.word(block + 0x3f14), 'done', b.word(block + 0x3f18),
          'ap', b.read(block + 0x4cc4 + 0xb0, 6).hex(),
          'g_eq', b.read(block + 0x4cc4, 0xb0) == b.read(P_G, 0xb0),
          'job_ap', b.applier_regs(b.imp), 'mono', b.imp.get(MONO_REG), 'capok', b.word(block + 0x3f38))
    check('SET BASE A: the fields of the Picture Control are captured, the capture job itself stays stock',
          b.word(block + 0x3f14) & 1 and b.word(block + 0x3f18) == 1
          and b.read(block + 0x4cc4 + 0xb0, 6) == bytes([0x20, 0x21, 0x22, 0x23, 0x24, 0x25])
          and b.read(block + 0x4cc4, 0xb0) == b.read(struct.unpack_from('<I', P_FLAT, 0x15 * 4)[0], 0xb0)
          and b.applier_regs(b.imp) == [0x20, 0x21, 0x22, 0x23, 0x24, 0x25] and b.imp.get(MONO_REG) is None)
    sync(at2)
    r = b.session(go2(baseb) + ['OK', 'MENU'])
    b.imp.clear()
    b.imp_config(P_BASEB)
    print('R6 BASEB: have', b.word(block + 0x3f14), 'done', b.word(block + 0x3f18),
          'ap', b.read(block + 0x4cc4 + 0x19a8 + 0xb0, 6).hex())
    check('SET BASE B: captured', b.word(block + 0x3f14) & 2 and b.word(block + 0x3f18) == 2
          and b.read(block + 0x4cc4 + 0x19a8 + 0xb0, 6) == bytes([0x30, 0x31, 0x32, 0x33, 0x34, 0x35]))

    sync(at)
    r = b.session(go(index['HASSEY']) + ['OK'] + go(zero) + ['OK'] + ['MENU'])   # HASSEY armed, FROM ZERO ON
    # g_zero is the BASE G with the first matrix replaced by C x BASE (the documented layout of
    # g_zero, lutlab2_v28.c: "the G of the active LUT: BASE with the matrix C x BASE"); HASSEY
    # carries a colour matrix and COLOR FROM LUT is ON here, so the identity comparison of the
    # round 5 bench was wrong (round 8). The rest of g_zero (bytes 20..0xb0) must equal BASE A.
    _gz = bytearray(b.read(block + 0x4cc4, 0xb0))
    for _i, _v in enumerate(mixed_over(colour_yc([926, 116, -18, 31, 943, 50, 44, 3, 977]),
                                       [201, 309, -7, -21, -580, 590, 520, -530, 10])):
        struct.pack_into('<H', _gz, _i * 2, _v & 0xfff)
    check('HASSEY + FROM ZERO ON: armed, zero on, our G built over BASE A', r == 0x600d
          and b.word(block + 0x38) == 1 and b.word(block + 0x3f04) == 1 and b.word(block + 0x3f24) == 1
          and b.read(block + 0x4700, 0xb0) == bytes(_gz))
    b.imp.clear()
    imp_mono = b.imp_config(P_MONO, processors=(0,))
    hassey3 = [HASSEY_TABLE] * 3
    c_hassey = colour_yc([926, 116, -18, 31, 943, 50, 44, 3, 977])
    base_a_matrix = [201, 309, -7, -21, -580, 590, 520, -530, 10]
    print('R6 MONO: ap', b.applier_regs(imp_mono), 'mono_reg', imp_mono.get(MONO_REG),
          'mono_cnt', b.word(block + 0x3f1c), 'mx', b.matrix(0) == mixed_over(c_hassey, base_a_matrix),
          't1', b.imp_table(0, 1)[:205] == HASSEY_TABLE, 't2', b.imp_table(0, 2)[:205] == HASSEY_TABLE,
          'jobs', b.word(block + 0x3f20))
    check('FROM ZERO ON with the MONOCHROME PC on input: the chosen PC does not reach the registers',
          b.applier_regs(imp_mono) == [0x20, 0x21, 0x22, 0x23, 0x24, 0x25]                 # the BASE A bytes
          and imp_mono.get(MONO_REG) == 0 and b.word(block + 0x3f1c) > 0                   # the mono status is zeroed
          and b.matrix(0) == mixed_over(c_hassey, base_a_matrix)            # C x the BASE A matrix
          and b.imp_table(0, 1)[:205] == HASSEY_TABLE and b.imp_table(0, 2)[:205] == HASSEY_TABLE      # the slot-0 curve (k=0..3; the firmware's own t257 load overlaps k=4/5)
          and b.word(block + 0x3f20) > 0)
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('the log tells the BASE classes (the mono status register as the class hint); '
          'the app logs them at the menu start after the captures',
          'BASE A CAPTURED' in log and 'BASE B CAPTURED' in log and 'CLASS LIKELY' in log)
    b.imp.clear()
    b.imp_config(P_MONO)
    t65_writes = [a for a in b.imp if 0x203849f0 <= a <= 0x20384c8c]
    print('R6 TABLES: c0', b.imp.get(0x203842c0), 't65n', len([a for a in b.imp if 0x203849f0 <= a <= 0x20384c8c]))
    check('the BASE tables in the slots: t257 of BASE A, the 65-point tables are loaded (from our cells)',
          b.imp.get(0x203842c0) == (0x4000 | (0x4020 << 16)) and len(t65_writes) > 0)
    sync(at2)
    r = b.session(go2(flat) + ['OK', 'MENU'])                              # FLAT TABLES: IDENTITY
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('FLAT TABLES: IDENTITY - the warn about 257/65/162/130 is in the log', r == 0x600d and 'IDENTITY' in log
          and b.word(block + 0x3f08) == 1)
    b.imp.clear()
    b.imp_config(P_MONO)
    print('R6 IDENT: c1', b.imp.get(0x203844c8), 'c2', b.imp.get(0x203844d0), 'c0', b.imp.get(0x203842c0),
          'flat', b.word(block + 0x3f08))
    # the raw memory of the window holds 0, 8, 16, 24, ... exactly as the app's ident129
    # The five 129-point windows sit at 0x203844c8 + 0x108 * k (the firmware's literal pool at
    # 0x10112c68..0xc64 holds all five bases), so 0x203844d0 is still table 0, u16 4..5 - the round
    # 5 expectation read the middle of table 0 as the head of table 1 (round 8). The raw memory of
    # the raw memory of the window holds 0, 8, 16, 24, ... exactly as the app's ident129.
    check('IDENTITY only for the five 129-point gain tables: i * 1024 / 128; t257 and the 65-point stay BASE',
          b.imp.get(0x203844c8) == (0 | (8 << 16)) and b.imp.get(0x203844cc) == (16 | (24 << 16))
          and b.imp.get(0x203844d0) == (32 | (40 << 16)) and b.imp.get(0x203844d4) == (48 | (56 << 16))
          and b.read(0x203844c8, 16) == struct.pack('<8H', 0, 8, 16, 24, 32, 40, 48, 56)
          and b.imp.get(0x203842c0) == (0x4000 | (0x4020 << 16)))

    sync(at2)
    r = b.session(go2(baseuse) + ['OK', 'MENU'])                           # BASE USE: B
    b.imp.clear()
    imp_b = b.imp_config(P_MONO)
    base_b_matrix = FW_MATRIX
    print('R6 USEB: use', b.word(block + 0x3f0c), 'ap', b.applier_regs(imp_b),
          'mx', b.matrix(0) == mixed_over(c_hassey, base_b_matrix), 't', b.imp_table(0, 2)[:205] == HASSEY_TABLE)
    check('BASE USE: B - the applier bytes and the matrix of BASE B now',
          b.word(block + 0x3f0c) == 1 and b.applier_regs(imp_b) == [0x30, 0x31, 0x32, 0x33, 0x34, 0x35]
          and b.matrix(0) == mixed_over(c_hassey, base_b_matrix) and b.imp_table(0, 2)[:205] == HASSEY_TABLE)

    # ---- the files beyond the old limit of 96, PC BIND (a stub), VIEW FILE, DISP LUT TEST
    sync(at2)
    r = b.session(go2(idx2['GEN005.NKC']) + ['OK', 'MENU'])
    gam22t = look('GAMMA22')
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    m = re.search(r'CARD FILES (\d+)', log)
    check('the file list digests the card (FILES_MAX 512, the menu header shows the count): the scan saw the card, GEN005.NKC = GAMMA22',
          r == 0x600d and both([gam22t[1]] * 3) and m and int(m.group(1)) >= 33)
    sync(at2)
    # ---- the coordinator's check: an entry with the index 260..299 is read and applied exactly
    sync(at2)
    r = b.session(go2(idx2['GEN270.NKC']) + ['OK', 'MENU'])               # the entry 299 of the menu
    gen270 = [(v * 271) // 301 for v in gam22t[1]]
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    print('R6 GEN270: r', hex(r) if isinstance(r, int) else r, 'set', 'SET GEN270.NKC' in log,
          'exact', both([gen270] * 3), 'noteq', b.imp_table(0, 0)[:205] != gam22t[1],
          't0first', b.imp_table(0, 0)[:6])
    check('the file beyond 256: GEN270.NKC (the menu entry %d) is read and applied exactly (its curve GAMMA22*271/301)' % idx2['GEN270.NKC'],
          r == 0x600d and 'SET GEN270.NKC' in log and both([gen270] * 3) and b.imp_table(0, 0)[:205] != gam22t[1])

    sync(at2)
    r = b.session(go2(pcbind) + ['OK', 'MENU'])
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('PC BIND: SLOTS is an honest stub with TODO', r == 0x600d and 'PC BIND SLOTS: TODO' in log
          and 'NO DIRECT CALLERS' in log)
    sync(at2)
    r = b.session(go2(view) + ['OK', 'MENU'])
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('VIEW: FILE says honestly that it needs the LCD LUT', r == 0x600d and 'VIEW FILE: NEEDS LCD LUT' in log)
    b.lcd_writes = []
    sync(at2)
    # the same pad as below: ramp_test spends 12 tk_dly_tsk(500) calls inside the OK processing,
    # a plain 'MENU' after 'OK' is pressed and released while the app is inside ramp_test and is
    # never seen (round 8: the session spun to the dly limit, result None)
    r = b.session(go2(ramp) + ['OK', ('LEFT', 40), 'MENU'])                # DISP LUT TEST: RAMP
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    baseline = b.files.get('A:\\LUTLAB_LCD.BIN', b'')
    ok_ramp = r == 0x600d and len(baseline) == 0x400 and 'NOT VERIFIED ON THE CAMERA' in log
    for ch in (0, 1, 2):
        for i in range(0, 32, 5):
            if not any(a == LTBL_BASE + 0x40 * ch + i * 2 and v == i * 2114 for a, v in b.lcd_writes):
                ok_ramp = False
    check('DISP LUT TEST: RAMP - the baseline is saved, the ramp is in the three channels (one every 0x40 bytes)',
          ok_ramp)
    for cand in LTBLASET:
        check('LTBLASET %#x: written GMEN|GMTSL (0x600) and restored' % cand,
              any(a == cand and v == 0x600 for a, v in b.lcd_writes) and b.word(cand) == 0)
    check('the LUT memory of the LCD is the baseline again', not any(b.read(LTBL_BASE, 0x400)))
    b.lcd_writes = []
    sync(at2)
    # ('LEFT', 13) pads the script: ramp_test spends 12 tk_dly_tsk(500) calls on the three
    # LTBLASET candidates and the script engine consumes one key per call, so a plain 'MENU'
    # after 'OK' is eaten while the app is inside ramp_test and the session never returns
    # (r was None, round 8). LEFT is not handled by the menu, so the padding is a no-op.
    r = b.session(go2(ramp) + ['OK', ('LEFT', 40), 'MENU'])                # DISP LUT TEST: RAMP
    check('DISP LUT TEST: LOG10 - the screen tables of B5 are written (value << 6)',
          any(v == (28 << 6) for _, v in b.lcd_writes) and 'DISP LUT TEST: LOG10' in
          b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace'))

    # ---- the warn about the dead BY PICTURE CONTROL mode. The warn means "the signature of the
    # loaded table never changed" (doc 14 s1.4) - a property of a fresh resident block; the runs
    # above have switched Picture Controls many times (CHANGES 7), so the precondition is built
    # honestly here (round 8): power off and on, the hook returns from LUTLAB.CFG, one firmware
    # load with the SAME tables (calls 12, sig_changes 1) - and only then MODE BY PICTURE CONTROL.
    b.power_cycle()
    r = b.session(['MENU'])                                                # the hook is restored from LUTLAB.CFG
    for _ in range(6):                                                     # calls 12 > 10 (the warn needs a
        b.firmware_load()                                                  # settled stub); the tables are the
    sync(at2)                                                              # same every time: sig_changes stays 1
    r = b.session(go2(0) + ['OK', 'MENU'])                                 # MODE BY PICTURE CONTROL
    log = b.files.get('A:\\LUTLAB.TXT', b'').decode('ascii', 'replace')
    check('BY PIC.CTRL NOT WORKING (SIG CONSTANT) is shown and logged', r == 0x600d and 'SIG CONSTANT' in log)

    print(log)
    for p in b.problems:
        print('PROBLEM', p)
    print('%d of %d checks passed' % (sum(checks), len(checks)))
    return 0 if all(checks) and not b.problems else 1


if __name__ == '__main__':
    sys.exit(main())
