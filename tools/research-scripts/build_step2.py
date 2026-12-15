"""Build SAPPSTP2.BIN — incremental diagnostic: DDR init + copy test + MMU test.
Each step blinks N times so we know exactly where it hangs.
Steps: 1=DDR ok, 2=copy 4KB ok, 3=copy 1MB ok, 4=copy 7MB ok, 5=MMU ok, then EG.
Must stay under 480 bytes (CPU-copy limit).
"""
import hashlib, struct, sys
from pathlib import Path

sys.path.insert(0, "Z:/proshivka/emulator/tools")
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "apps/out/sapp/SAPPSTP2.BIN"
LOAD = 0x7F100000
DDR_INIT = 0x10020394
DDR_INIT_SP = 0x04008F00
NOR_BASE = 0x10000000
CODE_COPY = 0xCC400000
PT_RAM = 0xCC430000
LED_REG = 0x04282020

ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

ASM = f"""
    mrc p15, 0, r0, c0, c0, 5
    ands r0, r0, #0xf
    bne core1

    @ === BLINK 0: prove code runs ===
    mov r0, #1
    bl blink

    @ === DDR TOUCH (like SAPPSTEP - write/read test BEFORE init) ===
    movw r4, #0x0000
    movt r4, #0xCC40              @ r4 = 0xCC400000
    movw r5, #0x0000
    movt r5, #0xC29E              @ r5 = 0xC29E0000
    movw r6, #0x5AA5
    movt r6, #0xC33C              @ pattern = 0xC33C5AA5
    mvn r7, r6                     @ ~pattern
    str r6, [r4]                   @ write DDR
    str r7, [r4, #4]
    str r7, [r5]
    str r6, [r5, #4]
    dsb #0xf

    @ === STEP 1: DDR init ===
    movw r3, #0x8F00
    movt r3, #0x0400
    mov sp, r3
    movw r12, #0x0394
    movt r12, #0x1002             @ r12 = 0x10020394 DDR_INIT
    blx r12                        @ NO push/pop (SAPPSTEP doesn't use them!)
    @ blink 2
    mov r0, #2
    bl blink

    @ === STEP 2: copy 4KB ===
    movw r0, #0x0000
    movt r0, #0xCC40
    movw r1, #0x0000
    movt r1, #0x1000
    mov r2, #0x1000
    bl copy_words
    mov r0, #3
    bl blink

    @ === STEP 3: copy 1MB ===
    movw r0, #0x0000
    movt r0, #0xCC40
    movw r1, #0x0000
    movt r1, #0x1000
    movw r2, #0x0000
    movt r2, #0x0010
    bl copy_words
    mov r0, #4
    bl blink

    @ === STEP 4: copy 7MB ===
    movw r0, #0x0000
    movt r0, #0xCC40
    movw r1, #0x0000
    movt r1, #0x1000
    movw r2, #0x0000
    movt r2, #0x0070
    bl copy_words
    mov r0, #5
    bl blink

    @ === STEP 5: MMU on with static table from copy ===
    mov r0, #0
    mcr p15, 0, r0, c8, c7, 0     @ TLBIALL
    mcr p15, 0, r0, c7, c5, 0     @ ICIALLU
    mcr p15, 0, r0, c7, c5, 6     @ BPIALL
    mcr p15, 0, r0, c2, c0, 2     @ TTBCR=0
    movw r0, #0x5555
    movt r0, #0x5555
    mcr p15, 0, r0, c3, c0, 0     @ DACR
    movw r0, #0x0000
    movt r0, #0xCC43              @ TTBR0 = 0xCC430000
    mcr p15, 0, r0, c2, c0, 0
    dsb #0xf
    isb #0xf
    mrc p15, 0, r0, c1, c0, 0
    orr r0, r0, #1                 @ MMU on
    bic r0, r0, #4                 @ no D-cache
    bic r0, r0, #0x1000            @ no I-cache
    mcr p15, 0, r0, c1, c0, 0
    isb #0xf
    mov r0, #5
    bl blink

    @ === STEP 6: jump to firmware ===
    movw r0, #0x0000
    movt r0, #0x1002               @ VA 0x10020000
    bx r0

core1:
    wfe
    b core1

@ === helper: copy r2 bytes from r1 to r0 ===
copy_words:
    mov r3, r2
    lsr r3, #5
cp_loop:
    ldmia r1!, {{r4, r5}}
    stmia r0!, {{r4, r5}}
    subs r3, #1
    bne cp_loop
    bx lr

@ === helper: blink r0 times (NO push/pop - uses fp like SAPPSTEP) ===
blink:
    mov fp, lr                     @ save LR in fp (r11), NOT on stack!
    movw r2, #0x2020
    movt r2, #0x0428
blink_loop:
    mov r1, #0x2000000
    str r1, [r2]                   @ LED off
    movw r3, #0x8480
    movt r3, #0x001E               @ ~0.5 sec
blink_off:
    subs r3, #1
    bne blink_off
    add r1, #0x200
    str r1, [r2]                   @ LED on
    movw r3, #0x8480
    movt r3, #0x001E
blink_on:
    subs r3, #1
    bne blink_on
    subs r0, #1
    bne blink_loop
    mov lr, fp                     @ restore LR from fp
    bx lr
"""

code, _ = ks.asm(ASM, LOAD)
payload = bytes(code)
print(f"payload: {len(payload)} bytes")

trailer = b"SAPP" + struct.pack("<I", LOAD) + bytes([3, 0]) + b"\x00" * 6
blob = payload + trailer
print(f"total: {len(blob)} bytes")
assert len(blob) <= 511, f"TOO BIG: {len(blob)} > 511! DMA will hang!"

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
print(f"{OUT}")
print(f"sha256: {hashlib.sha256(blob).hexdigest()}")
print(f"steps: 1=DDR, 2=copy4K, 3=copy1M, 4=copy7M, 5=MMU, 6=EG")
