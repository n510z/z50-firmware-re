"""Build SAPPBOOT.BIN — full EG recovery: loads S144 firmware via MMU redirect.
Layout: [launcher ARM 0x20000 bytes padded][EG1630WE.BIN][SAPP trailer 16 bytes]
Launcher at 0x81000000, EG at 0x81200000 (= file offset 0x20000).
MMU maps VA 0x10000000-0x11FFFFFF -> PA 0x81000000-0x82FFFFFF (32 MB).
Then jumps to VA 0x10020000 (first EG word = ARM 'B 0x1002BC88', proven).
Trailer: 'SAPP' + LE32(0x81000000) + 03 00 + zeros.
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
OUT = Path(r'Z:\proshivka\mv10\apps\out\sapp\SAPPBOOT.BIN')

ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

# Assemble in chunks to handle label resolution manually
# All addresses are absolute (LOAD base)
chunks = []

# core0: build identity page table then remap EG window
ASM_CORE0 = f'''
    mrc     p15, 0, r0, c0, c0, 5
    ands    r1, r0, #0xFF
    moveq   r1, #0
    beq     0x81000100

    @ === core1: park on mailbox ===
    movw    r2, #0xFFFC
    movt    r2, #0x0400
    movw    r3, #0xFFF8
    movt    r3, #0x0400
    ldr     r4, =0x04008FF0
    movw    r5, #0xBABE
    movt    r5, #0xBABE
park_loop:
    wfe
    ldr     r6, [r2]
    cmp     r6, r5
    beq     park_go
    ldr     r6, [r3]
    cmp     r6, r5
    beq     park_go
    b       park_loop
park_go:
    ldr     r0, [r4]
    bx      r0

    .align 4
    .ltorg
'''
# This approach is getting complex with labels. Let me use numeric addresses instead.
# Much simpler: assemble two separate blobs.

# === CORE1 PARK STUB (small, at known offset) ===
ASM_C1 = '''
    movw    r2, #0xFFFC
    movt    r2, #0x0400
    movw    r3, #0xFFF8
    movt    r3, #0x0400
    movw    r4, #0xFFF0
    movt    r4, #0x0400
    movw    r5, #0xBABE
    movt    r5, #0xBABE
park:
    wfe
    ldr     r6, [r2]
    cmp     r6, r5
    beq     park_go
    ldr     r6, [r3]
    cmp     r6, r5
    beq     park_go
    b       park
park_go:
    ldr     r0, [r4]
    bx      r0
'''
c1_code, _ = ks.asm(ASM_C1, LOAD)
c1 = bytes(c1_code)
C1_ADDR = LOAD  # core1 enters at LOAD too (same entry point from bootloader)
C1_SIZE = len(c1)

# === CORE0 LAUNCHER (at offset 0x100 from LOAD to avoid core1 code) ===
CORE0_BASE = LOAD + 0x100
ASM_C0 = f'''
    @ build identity L1 at 0x8F000000, 4096 x 1MB sections, AP=full
    movw    r3, #0x0000
    movt    r3, #0x8F00
    mov     r4, #0
    mov     r5, #4096
fill_id:
    orr     r7, r4, r4, lsl #20
    orr     r7, r7, #0xC00        @ AP=11 (full access)
    orr     r7, r7, #2             @ section descriptor
    str     r7, [r3], #4
    add     r4, r4, #1
    cmp     r4, r5
    blt     fill_id

    @ remap VA 0x100+i MB -> PA 0x810+i MB (32 sections)
    movw    r3, #0x0000
    movt    r3, #0x8F00
    add     r3, r3, #0x400         @ skip to section index 0x100
    mov     r4, #0
    movw    r7, #0x0000
    movt    r7, #0x8100            @ PA base 0x81000000
fill_map:
    orr     r0, r7, #0xC00
    orr     r0, r0, #2
    str     r0, [r3], #4
    add     r7, r7, #0x100000
    add     r4, r4, #1
    cmp     r4, #32
    blt     fill_map

    @ clean+invalidate caches, drain
    mov     r0, #0
    mcr     p15, 0, r0, c7, c10, 4  @ DSB
    mcr     p15, 0, r0, c8, c7, 0   @ TLBIALL
    mcr     p15, 0, r0, c7, c5, 0   @ ICIALLU

    @ enable MMU with our table
    movw    r0, #0x0000
    movt    r0, #0x8F00
    mcr     p15, 0, r0, c2, c0, 0   @ TTBR0
    mov     r0, #0
    mcr     p15, 0, r0, c2, c0, 2   @ TTBCR=0
    movw    r0, #0x5555
    movt    r0, #0x5555
    mcr     p15, 0, r0, c3, c0, 0   @ DACR = all client
    mrc     p15, 0, r0, c1, c0, 0
    orr     r0, r0, #1              @ M=1 MMU on, no I-cache no D-cache
    mcr     p15, 0, r0, c1, c0, 0
    isb

    @ jump to EG entry at VA 0x10020000
    movw    r0, #0x0000
    movt    r0, #0x1002
    bx      r0
'''
c0_code, _ = ks.asm(ASM_C0, CORE0_BASE)
c0 = bytes(c0_code)

# === DISPATCH: entry at LOAD, branches by core ===
# Must be at LOAD (where bootloader jumps)
ASM_DISPATCH = f'''
    mrc     p15, 0, r0, c0, c0, 5
    ands    r1, r0, #0xFF
    beq     {CORE0_BASE}           @ core 0 -> launcher
    b       {LOAD}                  @ core 1 -> park (falls through to c1 code below)
'''
# Actually core1 park code is right after dispatch...
# Simpler: put c1 park code inline, then core0 jumps past it

ASM_ENTRY = f'''
    mrc     p15, 0, r0, c0, c0, 5
    ands    r1, r0, #0xFF
    bne     core1_entry

    @ core 0: jump to launcher at +0x100
    b       {CORE0_BASE}

core1_entry:
    @ inline park stub
    movw    r2, #0xFFFC
    movt    r2, #0x0400
    movw    r3, #0xFFF8
    movt    r3, #0x0400
    movw    r4, #0xFFF0
    movt    r4, #0x0400
    movw    r5, #0xBABE
    movt    r5, #0xBABE
park_l:
    wfe
    ldr     r6, [r2]
    cmp     r6, r5
    beq     park_go
    ldr     r6, [r3]
    cmp     r6, r5
    beq     park_go
    b       park_l
park_go:
    ldr     r0, [r4]
    bx      r0

    .align 4
    .ltorg
'''
entry_code, _ = ks.asm(ASM_ENTRY, LOAD)
entry = bytes(entry_code)

# Layout: [entry+park at 0][pad to 0x100][launcher at 0x100][pad to EG_OFF][EG][trailer]
launcher_blob = bytearray(EG_OFF)
entry_len = len(entry)
assert entry_len <= 0x100, f'entry+park too big: {entry_len} > 0x100'
launcher_blob[0:entry_len] = entry

c0_off = 0x100
assert c0_off + len(c0) <= EG_OFF, f'launcher total too big: {c0_off + len(c0)} > {EG_OFF}'
launcher_blob[c0_off:c0_off+len(c0)] = c0
launcher = bytes(launcher_blob)

print(f'entry+park: {entry_len} B at 0x0000')
print(f'core0 launcher: {len(c0)} B at 0x{c0_off:04X}')
print(f'total launcher: {EG_OFF} B (padded)')

eg = bytearray(EG_PATH.read_bytes())
print(f'EG: {len(eg)} bytes (before patches)')

# === PATCH 1: NOP the MCR that clears SCTLR (file offset 0xBCD4) ===
# This instruction writes SCTLR clearing cache/MMU bits — kills our redirect
import struct as _s
MCR_OFF = 0xBCD4
orig = _s.unpack_from('<I', eg, MCR_OFF)[0]
assert orig == 0xEE010F10, f'Expected MCR at 0x{MCR_OFF:X}, got 0x{orig:08X}'
_s.pack_into('<I', eg, MCR_OFF, 0xE1A00000)  # NOP (mov r0,r0)
print(f'  PATCH 1: NOP MCR disable at file 0x{MCR_OFF:X} (VA 0x{0x10020000+MCR_OFF:08X})')

# === PATCH 2: Redirect TTBR0 literal (file offset 0xBFC0) to our table ===
# Original: 0x10030000 (NOR flash) → through our MMU redirect this points to garbage
# Change to: 0x8F000000 (our page table, identity-mapped)
TTBR_OFF = 0xBFC0
orig_ttbr = _s.unpack_from('<I', eg, TTBR_OFF)[0]
assert orig_ttbr == 0x10030000, f'Expected TTBR 0x10030000 at 0x{TTBR_OFF:X}, got 0x{orig_ttbr:08X}'
_s.pack_into('<I', eg, TTBR_OFF, L1)
print(f'  PATCH 2: TTBR0 literal 0x{orig_ttbr:08X} -> 0x{L1:08X} (our page table)')

eg = bytes(eg)
print(f'EG: {len(eg)} bytes (after patches)')

payload = launcher + eg
trailer = b'SAPP' + struct.pack('<I', LOAD) + bytes([0x03, 0x00]) + b'\x00' * 6
blob = payload + trailer

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
info = dict(
    file=str(OUT), size=len(blob), sha256=hashlib.sha256(blob).hexdigest(),
    entry_park=len(entry), core0=len(c0), eg=len(eg),
    load=hex(LOAD), l1=hex(L1), eg_at=hex(LOAD + EG_OFF),
    entry_va=hex(0x10020000),
    trailer=blob[-16:].hex(' '))
Path(str(OUT).replace('.BIN', '.json')).write_text(json.dumps(info, indent=2))
print(json.dumps(info, indent=2))
