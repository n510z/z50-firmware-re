"""Build 3 recovery variants:
V1: SAPPSTP5.BIN — SAPPSTP4 + LCD test (show color if LCD powered)
V2: SAPPSTP6.BIN — SAPPSTP4 + USART2 CDSC flag attempt + EG jump
V3: CH341A instructions (printed)
"""
import hashlib, struct, sys
from pathlib import Path
sys.path.insert(0, "Z:/proshivka/emulator/tools")
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

ROOT = Path(__file__).resolve().parent.parent
step = (ROOT / "apps/out/sapp/SAPPSTEP.BIN").read_bytes()
OUTDIR = ROOT / "apps/out/sapp"
ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

prefix = step[0:0x38]  # proven SAPPSTEP prefix through DDR init
blink_fn = step[0xB0:0xB0+0x28]
led_fn = step[0xD8:0xD8+0x44]

# Common: copy + patches + MMU (from SAPPSTP4, proven working)
COMMON = '''
    movw r0, #0x0000
    movt r0, #0xCC40
    movw r1, #0x0000
    movt r1, #0x1000
    movw r2, #0x0000
    movt r2, #0x0070
cploop:
    ldmia r1!, {r3, r4}
    stmia r0!, {r3, r4}
    ldmia r1!, {r3, r4}
    stmia r0!, {r3, r4}
    subs r2, r2, #32
    bne cploop
    mov r0, #4
    bl 0x7F1000B0
    movw r0, #0xBCD4
    movt r0, #0xCC42
    movw r1, #0x0000
    movt r1, #0xE1A0
    str r1, [r0]
    movw r0, #0xBFC0
    movt r0, #0xCC42
    movw r1, #0x0000
    movt r1, #0xCC43
    str r1, [r0]
    movw r0, #0x0400
    movt r0, #0xCC43
    mov r2, #7
    mov r3, #0xCC4
ptloop:
    mov r4, r3, lsl #20
    orr r4, r4, #0xC00
    orr r4, r4, #2
    str r4, [r0], #4
    add r3, r3, #1
    subs r2, r2, #1
    bne ptloop
    movw r0, #0x340C
    movt r0, #0xCC43
    ldr r1, [r0]
    orr r1, r1, #4
    str r1, [r0]
    mov r0, #0
    mcr p15, 0, r0, c8, c7, 0
    mcr p15, 0, r0, c7, c5, 0
    mcr p15, 0, r0, c7, c5, 6
    mcr p15, 0, r0, c2, c0, 2
    movw r0, #0x5555
    movt r0, #0x5555
    mcr p15, 0, r0, c3, c0, 0
    movw r0, #0x0000
    movt r0, #0xCC43
    mcr p15, 0, r0, c2, c0, 0
    dsb #0xf
    isb #0xf
    mrc p15, 0, r0, c1, c0, 0
    orr r0, r0, #1
    mcr p15, 0, r0, c1, c0, 0
    isb #0xf
    mov r0, #5
    bl 0x7F1000B0
'''

# ===== V1: LCD TEST =====
# After MMU: fill framebuffer with green, configure LCD controller
V1_TAIL = '''
    @ LCD test: fill framebuffer at 0xED730000 with green (NV12: Y=149 U=43 V=21)
    movw r0, #0x0000
    movt r0, #0xED73              @ framebuffer base
    movw r1, #0x0000
    movt r1, #0xED83              @ end (1MB of NV12 = 720*480*1.5 rounded)
    movw r2, #0x9595              @ Y=149 (green), two pixels packed
    movt r2, #0x2B15              @ U=0x2B V=0x15 (green chroma)
fill_fb:
    str r2, [r0], #4
    cmp r0, r1
    blt fill_fb

    @ Configure LCD: 0x20144000
    movw r4, #0x4000
    movt r4, #0x2014              @ LCD base
    @ DISP_SRC_Y = framebuffer
    movw r5, #0x0000
    movt r5, #0xED73
    str r5, [r4, #0x210]
    @ DISP_SRC_UV = same (NV12)
    str r5, [r4, #0x214]
    @ DISP_SRC_FORMAT = 0 (NV12)
    mov r5, #0
    str r5, [r4, #0x218]
    @ DISP_SRC_SIZE = 720x480
    movw r5, #480
    movt r5, #720
    str r5, [r4, #0x208]
    @ Enable plane
    mov r5, #1
    str r5, [r4, #0x200]
    @ Also try enabling the display controller itself
    mov r5, #1
    str r5, [r4, #0x000]

    @ blink 6 then hang
    mov r0, #6
    bl 0x7F1000B0
hang1:
    wfe
    b hang1
'''

# ===== V2: EG JUMP (same as SAPPSTP4) =====
V2_TAIL = '''
    movw r0, #0x0000
    movt r0, #0x1002
    bx r0
'''

def build_variant(name, tail_asm):
    cont_code, _ = ks.asm(COMMON + tail_asm, 0x7F100038)
    cont = bytes(cont_code)
    full = bytearray(0x140)
    full[0:0x38] = prefix
    full[0x38:0x38+len(cont)] = cont
    full[0xB0:0xB0+len(blink_fn)] = blink_fn
    full[0xD8:0xD8+len(led_fn)] = led_fn
    payload = bytes(full)
    assert len(payload) <= 495, f"{name}: {len(payload)} > 495!"
    trailer = b"SAPP" + struct.pack("<I", 0x7F100000) + bytes([3,0]) + b"\x00"*6
    blob = payload + trailer
    out = OUTDIR / name
    if out.exists(): out.unlink()
    out.write_bytes(blob)
    print(f"{name}: {len(blob)} bytes sha256={hashlib.sha256(blob).hexdigest()[:16]}...")
    return blob

print("=== V1: SAPPSTP5.BIN (LCD color test) ===")
build_variant("SAPPSTP5.BIN", V1_TAIL)

print("\n=== V2: SAPPSTP4.BIN (EG with patches - proven working) ===")
build_variant("SAPPSTP4.BIN", V2_TAIL)

print("\n=== V3: CH341A programmer instructions ===")
print("""
1. Buy CH341A + SOIC8 clip (~$5 on AliExpress)
2. Disassemble camera (remove bottom cover)
3. Find 8-pin SPI NOR flash chip (marking starts with '25': W25Q/MX25L/GD25Q)
4. Connect clip to chip, CH341A to PC USB
5. Use NeoProgrammer or flashrom:
   - READ entire chip FIRST (backup!)
   - VERIFY backup reads correctly
   - WRITE EG1630WE.BIN (31.4MB, the S144 known-good image)
   - Chip may be 32MB or 64MB - only write to first 32MB
6. Reassemble camera - it should boot normally
""")
