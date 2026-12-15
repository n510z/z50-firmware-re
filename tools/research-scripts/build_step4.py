"""Build SAPPSTP4.BIN — SAPPSTEP prefix + copy + PATCH + MMU + jump.
Takes the PROVEN SAPPSTEP binary prefix (through DDR init),
adds 7MB NOR copy, then patches the copy (NOP MCR, fix TTBR0, fix page table),
then MMU on with patched table, then jumps to firmware.
"""
import hashlib, struct, sys
from pathlib import Path

sys.path.insert(0, "Z:/proshivka/emulator/tools")
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

ROOT = Path(__file__).resolve().parent.parent
step = (ROOT / "apps/out/sapp/SAPPSTEP.BIN").read_bytes()
OUT = ROOT / "apps/out/sapp/SAPPSTP4.BIN"
LOAD = 0x7F100000
ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

# Binary prefix from SAPPSTEP: core dispatch + DDR test + DDR init + blink
# offset 0x00 to 0x38 (56 bytes) = everything through 'bl blink' after DDR init
prefix = step[0:0x38]
print(f"prefix: {len(prefix)} bytes (SAPPSTEP proven code)")

# Blink fn from SAPPSTEP at 0xB0
blink_fn = step[0xB0:0xB0+0x28]
# LED toggle fn from SAPPSTEP at 0xD8
led_fn = step[0xD8:0xD8+0x44]

# Our continuation at 0x7F100038
# After DDR init, copy NOR 7MB to 0xCC400000
# Then patch the copy (NOP MCR + fix TTBR0 + fix page table sections)
# Then MMU on + jump
CONT = '''
    @ === COPY 7MB from NOR to 0xCC400000 ===
    movw r0, #0x0000
    movt r0, #0xCC40              @ dst
    movw r1, #0x0000
    movt r1, #0x1000              @ src = NOR base
    movw r2, #0x0000
    movt r2, #0x0070              @ 7MB
cploop:
    ldmia r1!, {r3, r4}
    stmia r0!, {r3, r4}
    ldmia r1!, {r3, r4}
    stmia r0!, {r3, r4}
    subs r2, r2, #32
    bne cploop

    @ blink(4) - copy done
    mov r0, #4
    bl 0x7F1000B0

    @ === PATCH THE COPY at 0xCC420000+ ===
    @ EG starts at 0xCC420000 (NOR 0x10020000 = copy + 0x20000)

    @ PATCH 1: NOP the MCR that disables MMU (file offset 0xBCD4 in EG)
    @ Address in copy: 0xCC420000 + 0xBCD4 = 0xCC42BCD4
    movw r0, #0xBCD4
    movt r0, #0xCC42
    movw r1, #0x0000
    movt r1, #0xE1A0              @ NOP = 0xE1A00000
    str r1, [r0]

    @ PATCH 2: Fix TTBR0 literal (file offset 0xBFC0 in EG)
    @ Address: 0xCC420000 + 0xBFC0 = 0xCC42BFC0
    @ Value: 0xCC430000 (page table in copy at +0x30000)
    movw r0, #0xBFC0
    movt r0, #0xCC42
    movw r1, #0x0000
    movt r1, #0xCC43              @ PT_RAM = 0xCC430000
    str r1, [r0]

    @ PATCH 3: Fix page table sections 0x100-0x106 to point to 0xCC4-0xCCA
    @ Page table in copy at: 0xCC400000 + 0x20000 + 0x10000 = 0xCC430000
    @ Section 0x100 entry at: 0xCC430000 + 0x100*4 = 0xCC430400
    @ Original: VA 0x100 -> PA 0x100 (identity to NOR)
    @ New: VA 0x100 -> PA 0xCC4 (our copy)
    movw r0, #0x0400
    movt r0, #0xCC43              @ r0 = 0xCC430400 (section 0x100 entry)
    movw r1, #0x0000
    movt r1, #0xCC4C              @ entry value: PA=0xCC4, AP=full, section
    @ Actually build the descriptor: bits[31:20]=0xCC4, bits[11:10]=AP=11, bits[1:0]=10
    @ 0xCC4 << 20 | 0xC00 | 2 = 0xCC400C02
    movw r1, #0x0C02
    movt r1, #0xCC40              @ r1 = 0xCC400C02
    mov r2, #7                     @ 7 sections (0x100-0x106)
    mov r3, #0xCC4                 @ PA base for section i
ptloop:
    @ build descriptor: (r3 << 20) | 0xC02
    mov r4, r3, lsl #20
    orr r4, r4, #0xC00
    orr r4, r4, #2
    str r4, [r0], #4
    add r3, r3, #1                 @ next PA section
    subs r2, r2, #1
    bne ptloop

    @ PATCH 4: Make section 0xD03 cacheable (for S155 LDREX/STREX)
    @ Section 0xD03 entry at: 0xCC430000 + 0xD03*4 = 0xCC43340C
    movw r0, #0x340C
    movt r0, #0xCC43
    ldr r1, [r0]                   @ read current value
    orr r1, r1, #4                 @ set B bit (write-back cacheable)
    str r1, [r0]

    @ blink(5) - patched
    mov r0, #5
    bl 0x7F1000B0

    @ === MMU ON with patched table ===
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
    mcr p15, 0, r0, c1, c0, 0
    isb #0xf

    @ === JUMP TO FIRMWARE ===
    movw r0, #0x0000
    movt r0, #0x1002              @ VA 0x10020000
    bx r0
'''

cont_code, _ = ks.asm(CONT, 0x7F100038)
cont = bytes(cont_code)
print(f"continuation: {len(cont)} bytes")

# Build full payload
full = bytearray(0x130)  # enough space
full[0:0x38] = prefix       # SAPPSTEP proven prefix
full[0x38:0x38+len(cont)] = cont  # our code
full[0xB0:0xB0+len(blink_fn)] = blink_fn  # blink fn (exact copy)
full[0xD8:0xD8+len(led_fn)] = led_fn  # LED fn (exact copy)

payload = bytes(full)
print(f"total payload: {len(payload)} bytes")
assert len(payload) <= 495, f"TOO BIG: {len(payload)}! Must be < 495 for CPU copy!"

trailer = b"SAPP" + struct.pack("<I", LOAD) + bytes([3, 0]) + b"\x00" * 6
blob = payload + trailer

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
print(f"\n{OUT}: {len(blob)} bytes")
print(f"sha256: {hashlib.sha256(blob).hexdigest()}")
print("Steps: 1-3=SAPPSTEP prefix, 4=copy+patches, 5=MMU, then EG (patched WN)")
