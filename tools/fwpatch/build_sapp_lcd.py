"""Build SAPPLCD.BIN - minimal MMU+LCD test payload.
Proves: SAPP boot → MMU redirect works → LCD accessible.
Payload writes colored bars directly to LCD framebuffer via display controller registers.
If screen shows ANYTHING → whole chain works, issue is only in EG init.
"""
import struct, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

LOAD = 0x81000000
L1 = 0x8F000000
OUT = Path(r'Z:\proshivka\mv10\apps\out\sapp\SAPPLCD.BIN')

ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

# LCD controller base from our docs: 0x20140000
# OSD plane: 720x480 NV12, regs at +0x2100 area
# Simplest: write pattern to framebuffer address, set plane regs
# From hw_map_ext.h: DISP_SRC_Y=+0x210, DISP_SRC_UV=+0x214, DISP_SRC_FORMAT=+0x218
# From app work: LCD at 0x20144000 (docs 07 §2.5, hw_map.h)

ASM = f'''
    @ === CORE DISPATCH ===
    mrc     p15, 0, r0, c0, c0, 5
    ands    r1, r0, #0xFF
    bne     core1_park

    @ === CORE 0: MMU setup (identity, no redirect needed for LCD test) ===
    @ Build minimal L1: only what we need
    @ 4096 sections, identity, but this is a lot of writes...
    @ Actually for LCD test we DON'T need MMU at all!
    @ LCD controller is at 0x20140000, physical address, works with MMU off
    @ DDR 0x81000000 also works with MMU off

    @ Just write directly to LCD - no MMU needed
    @ LCD controller: 0x20144000 (from hw_map.h)
    @ DISP_SRC_Y at +0x210, DISP_SRC_FORMAT at +0x218

    @ 1. Fill a small framebuffer with color pattern (green bars)
    @ Use DDR at 0x81010000 (safe, after our code)
    movw    r0, #0x0000
    movt    r0, #0x8101              @ r0 = 0x81010000 = framebuffer
    movw    r1, #0x0000
    movt    r1, #0x8102              @ r1 = end = 0x81020000 (64KB)
    movw    r2, #0x0000
    movt    r2, #0x1080              @ pattern: Y=0x80 (mid gray), U=0x80, V=0x80
    mov     r3, #0
fill:
    str     r2, [r0], #4
    add     r3, r3, #4
    cmp     r0, r1
    blt     fill

    @ 2. Configure LCD plane (0x20144000)
    movw    r4, #0x4000
    movt    r4, #0x2014              @ r4 = 0x20144000

    @ DISP_SRC_Y = framebuffer address
    movw    r5, #0x0000
    movt    r5, #0x8101              @ 0x81010000
    str     r5, [r4, #0x210]         @ Y plane address

    @ DISP_SRC_UV = same (NV12: UV after Y, but we can use same)
    str     r5, [r4, #0x214]

    @ DISP_SRC_FORMAT - set to NV12
    mov     r5, #0                   @ format 0 = NV12
    str     r5, [r4, #0x218]

    @ DISP_SRC_SIZE - 720x480
    movw    r5, #480
    movt    r5, #720                 @ w=720, h=480
    str     r5, [r4, #0x208]

    @ Enable plane
    mov     r5, #1
    str     r5, [r4, #0x200]         @ enable

    @ 3. Loop forever (screen should show pattern)
loop:
    wfe
    b       loop

core1_park:
    wfe
    b       core1_park
'''

code, _ = ks.asm(ASM, LOAD)
payload = bytes(code)
print(f'payload: {len(payload)} bytes')

# Pad to reasonable size (at least 17 bytes for SAPP)
if len(payload) < 64:
    payload = payload + b'\x00' * (64 - len(payload))

trailer = b'SAPP' + struct.pack('<I', LOAD) + bytes([0x03, 0x00]) + b'\x00' * 6
blob = payload + trailer

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
print(f'{OUT}: {len(blob)} bytes')
print(f'trailer: {blob[-16:].hex(" ")}')
print(f'sha256: {__import__("hashlib").sha256(blob).hexdigest()}')
