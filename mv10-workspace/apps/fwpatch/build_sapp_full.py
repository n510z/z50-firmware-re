"""Build SAPPFULL.BIN — EG + SC_Top pre-init + GIC heartbeat.
Pre-initializes SC_Top (0x04264000) and GIC before EG starts,
plus core1 sends heartbeat to GIC to keep EX MCU watchdog happy.
"""
import hashlib, json, struct, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

LOAD = 0x81000000
EG_OFF = 0x20000
L1 = 0x8F000000
EG_PATH = Path(r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN')
OUT = Path(r'Z:\proshivka\mv10\apps\out\sapp\SAPPFULL.BIN')

ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

# === ENTRY: dispatch by core, core1 does heartbeat ===
ASM_ENTRY = '''
    mrc     p15, 0, r0, c0, c0, 5
    ands    r1, r0, #0xFF
    bne     core1_entry

    @ core 0: jump to main launcher at +0x100
    b       0x81000100

core1_entry:
    @ core1: heartbeat loop - periodically write to GIC to create activity
    @ GIC distributor: 0x04301000, write to GICD_ISPENDR to pend an SGI
    movw    r2, #0x1000
    movt    r2, #0x0430            @ r2 = 0x04301000 (GICD)
    movw    r3, #0x0F00            @ 500ms worth of loop iterations (approx)
    movt    r3, #0x0000

hb_loop:
    @ pend SGI 0 (software generated interrupt) via GICD_SGIR
    mov     r4, #1
    str     r4, [r2, #0xF00]       @ GICD_SGIR = target core0, SGI 0

    @ delay loop (approx 1 second at 400MHz)
    movw    r5, #0x0000
    movt    r5, #0x0180            @ ~25M iterations = 1 sec at 400MHz / 16 cycles per iter
    sub     r5, r5, #1
    cmp     r5, #0
    bne     0x81000048            @ loop back to sub (approx)

    @ write to SC Top as secondary heartbeat
    movw    r6, #0x4000
    movt    r6, #0x0426            @ r6 = 0x04264000
    ldr     r7, [r6, #0x58]        @ read SC Top status (non-destructive)

    b       hb_loop
'''

entry_code, _ = ks.asm(ASM_ENTRY, LOAD)
entry = bytes(entry_code)
print(f'entry+heartbeat: {len(entry)} bytes')

# === CORE0: pre-init + MMU + jump to EG ===
CORE0_BASE = LOAD + 0x100
ASM_C0 = '''
    @ === PRE-INIT SC_Top (what EG writes at 0x1002BD9C) ===
    movw    r0, #0x4000
    movt    r0, #0x0426            @ r0 = 0x04264000 SC_Top
    mov     r1, #0x21
    str     r1, [r0]               @ SC_Top ctrl = 0x21
    movw    r1, #0x0803
    movt    r1, #0x153B            @ r1 = 0x153B0803
    str     r1, [r0, #0x20]        @ SC_Top+0x20 = clock config

    @ === PRE-INIT GIC: enable distributor ===
    movw    r0, #0x1000
    movt    r0, #0x0430            @ r0 = 0x04301000 GICD
    mov     r1, #1
    str     r1, [r0]               @ GICD_CTLR = 1 (enable)

    @ === BUILD MMU TABLE ===
    @ identity for all 4096 sections
    movw    r3, #0x0000
    movt    r3, #0x8F00            @ r3 = L1 table base
    mov     r4, #0
    mov     r5, #4096
fill_id:
    orr     r7, r4, r4, lsl #20
    orr     r7, r7, #0xC00
    orr     r7, r7, #2
    str     r7, [r3], #4
    add     r4, r4, #1
    cmp     r4, r5
    blt     fill_id

    @ remap: VA 0x100+i MB -> PA 0x810+i MB (32 sections)
    movw    r3, #0x0000
    movt    r3, #0x8F00
    add     r3, r3, #0x400         @ section index 0x100
    mov     r4, #0
    movw    r7, #0x0000
    movt    r7, #0x8100
fill_map:
    orr     r0, r7, #0xC00
    orr     r0, r0, #2
    str     r0, [r3], #4
    add     r7, r7, #0x100000
    add     r4, r4, #1
    cmp     r4, #32
    blt     fill_map

    @ === ENABLE MMU ===
    mov     r0, #0
    mcr     p15, 0, r0, c7, c10, 4  @ DSB
    mcr     p15, 0, r0, c8, c7, 0   @ TLBIALL
    mcr     p15, 0, r0, c7, c5, 0   @ ICIALLU

    movw    r0, #0x0000
    movt    r0, #0x8F00
    mcr     p15, 0, r0, c2, c0, 0   @ TTBR0
    mov     r0, #0
    mcr     p15, 0, r0, c2, c0, 2   @ TTBCR=0
    movw    r0, #0x5555
    movt    r0, #0x5555
    mcr     p15, 0, r0, c3, c0, 0   @ DACR
    mrc     p15, 0, r0, c1, c0, 0
    orr     r0, r0, #1              @ MMU on
    mcr     p15, 0, r0, c1, c0, 0
    isb

    @ === JUMP TO EG ===
    movw    r0, #0x0000
    movt    r0, #0x1002            @ VA 0x10020000
    bx      r0
'''

c0_code, _ = ks.asm(ASM_C0, CORE0_BASE)
c0 = bytes(c0_code)
print(f'core0 launcher: {len(c0)} bytes')

# Layout
blob_launcher = bytearray(EG_OFF)
assert len(entry) <= 0x100, f'entry too big: {len(entry)}'
blob_launcher[0:len(entry)] = entry
blob_launcher[0x100:0x100+len(c0)] = c0
launcher = bytes(blob_launcher)

# EG with patches
eg = bytearray(EG_PATH.read_bytes())
# PATCH 1: NOP the MCR that disables MMU
MCR_OFF = 0xBCD4
assert struct.unpack_from('<I', eg, MCR_OFF)[0] == 0xEE010F10
struct.pack_into('<I', eg, MCR_OFF, 0xE1A00000)
print(f'PATCH 1: NOP MCR at 0x{MCR_OFF:X}')
# PATCH 2: TTBR0 literal -> our table
TTBR_OFF = 0xBFC0
assert struct.unpack_from('<I', eg, TTBR_OFF)[0] == 0x10030000
struct.pack_into('<I', eg, TTBR_OFF, L1)
print(f'PATCH 2: TTBR0 -> 0x{L1:08X}')

eg = bytes(eg)
trailer = b'SAPP' + struct.pack('<I', LOAD) + bytes([0x03, 0x00]) + b'\x00' * 6
blob = launcher + eg + trailer

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
info = dict(
    file=str(OUT), size=len(blob), sha256=hashlib.sha256(blob).hexdigest(),
    entry_hb=len(entry), core0=len(c0), eg=len(eg),
    load=hex(LOAD), l1=hex(L1), entry_va='0x10020000',
    features='SC_Top pre-init + GIC enable + MMU redirect + core1 heartbeat',
    trailer=blob[-16:].hex(' '))
Path(str(OUT).replace('.BIN', '.json')).write_text(json.dumps(info, indent=2))
print(json.dumps(info, indent=2))
