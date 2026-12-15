"""Build SAPPSTP6.BIN - the COMPLETE recovery SAPP.

Fixes vs SAPPSTP4 (which died at MMU-enable):
1. PT[0x7F1] (stub SRAM) was a FAULT descriptor -> prefetch abort the
   instruction after MMU-on. Now mapped identity 0x7F10C426.
2. EG's own `bl 0x10020394` (DDR/clock re-init) at 0x1002BDC0 reprograms
   DDR while running FROM the DDR copy -> hang. NOPed (v5 lesson).
3. Code re-read helper (0x101AAAA4 bx lr + 0x101AAAC6 dst=0xCC400000)
   so EG does not overwrite the patched copy with hooked NOR bytes.
4. Core 1 released via FLAG (0x7F1007F0 = 0x5A50AA55) -> shared MMU_ON ->
   both cores jump to 0x10020000 (EG entry is core-aware: core1 -> 0x1002BF90).

Layout (payload must stay < 495 bytes; file < 511):
  0x000-0x037  proven SAPPSTEP prefix (core0: blinks, DDR init from NOR)
  0x038-0x05B  PART A: 7MB NOR -> 0xCC400000 copy, branch to PART B
  0x05C-0x09B  PATCH POOL (8 x {addr, value})
  0x0B0-0x0D7  blink fn (SAPPSTEP bytes)
  0x0D8-0x11B  led fn  (SAPPSTEP bytes)
  0x11C-0x13B  core1 flag-wait -> MMU_ON
  0x13C-....   PART B: patch loop, sections loop, MMU on, jump
"""
import hashlib, struct, sys
from pathlib import Path
sys.path.insert(0, "Z:/proshivka/emulator/tools")
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

ROOT = Path(__file__).resolve().parent.parent
step = (ROOT / "apps/out/sapp/SAPPSTEP.BIN").read_bytes()
OUT = ROOT / "apps/out/sapp/SAPPSTP6.BIN"
LOAD = 0x7F100000
ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

prefix = step[0:0x38]        # proven: core dispatch, blinks, DDR init (0x10020394)
blink_fn = step[0xB0:0xD8]   # proven blink(n)
led_fn = step[0xD8:0x11C]    # proven led toggle

# ---- patch pool: {addr_in_RAM_copy, value} ----
POOL = [
    (0xCC42BCD4, 0xE1A00000),  # NOP MMU-off MCR at EG entry
    (0xCC42BDC0, 0xE1A00000),  # NOP bl 0x10020394 (DDR re-init hang)
    (0xCC42BFC0, 0xCC430000),  # TTBR0 literal -> table in RAM copy
    (0xCC5AAAA4, 0x46144770),  # re-read helper: push.. -> bx lr (0x4770|0x4614<<16)
    (0xCC5AAAAC, 0xB5104909),  # map-back: mov r1,r0 -> ldr r1,=0xCC400000
    (0xCC43340C, 0xD0314426),  # PT[0xD03] |= B (S155 LDREX/STREX works)
    (0xCC431FC4, 0x7F10C426),  # PT[0x7F1] identity SRAM (was FAULT!)
]
POOL_ADDR = LOAD + 0x68

PART_A = f'''
    movw r0, #0x0000
    movt r0, #0xCC40
    movw r1, #0x0000
    movt r1, #0x1000
    movw r2, #0x0000
    movt r2, #0x0070
cploop:
    ldmia r1!, {{r3, r4, r5, r6, r7, r8, r9, r10}}
    stmia r0!, {{r3, r4, r5, r6, r7, r8, r9, r10}}
    subs r2, r2, #32
    bne cploop
    nop                       @ placeholder: branch to PART_B fixed below
'''

def arm_b(at, target):
    """Manually encode ARM B (keystone mangles some absolute targets)."""
    return struct.pack("<I", 0xEA000000 | (((target - (at + 8)) >> 2) & 0xFFFFFF))

CORE1 = f'''
    movw r0, #0x07F0
    movt r0, #0x7F10
    movw r1, #0xAA55
    movt r1, #0x5A50
wait1:
    ldr r2, [r0]
    cmp r2, r1
    bne wait1
    nop                       @ placeholder: branch to mmu_on fixed below
'''

PART_B = f'''
    movw r5, #0x{POOL_ADDR & 0xFFFF:04X}
    movt r5, #0x{POOL_ADDR >> 16:04X}
    mov r6, #7
ploop:
    ldmia r5!, {{r0, r1}}
    str r1, [r0]
    subs r6, r6, #1
    bne ploop
    movw r7, #0x0000
    movt r7, #0xCC43           @ r7 = 0xCC430000 (TTBR0 value)
    movw r0, #0x0400
    movt r0, #0xCC43
    movw r4, #0xC426
    movt r4, #0xCC40           @ r4 = 0xCC40C426 (keep firmware WB attrs)
    mov r2, #7
secloop:
    str r4, [r0], #4
    add r4, r4, #0x100000
    subs r2, r2, #1
    bne secloop
    movw r0, #0x07F0
    movt r0, #0x7F10
    movw r1, #0xAA55
    movt r1, #0x5A50
    str r1, [r0]               @ FLAG: release core 1 (code stable from here)
    dsb #0xf
mmu_on:
    mov r0, #0
    mcr p15, 0, r0, c8, c7, 0
    mcr p15, 0, r0, c2, c0, 2
    movw r0, #0x5555
    movt r0, #0x5555
    mcr p15, 0, r0, c3, c0, 0
    mcr p15, 0, r7, c2, c0, 0
    dsb #0xf
    isb #0xf
    mrc p15, 0, r0, c1, c0, 0
    orr r0, r0, #1
    mcr p15, 0, r0, c1, c0, 0
    isb #0xf
    movw r0, #0x0000
    movt r0, #0x1002
    bx r0
'''

def asm(text, addr):
    code, _ = ks.asm(text, addr)
    return bytes(code)

a = asm(PART_A, LOAD + 0x38)
assert 0x38 + len(a) <= 0x68, f"PART A too big: {len(a)} (must fit before pool at 0x68)"
# fix PART A's trailing branch: NOP -> B PART_B(0x7F1013C)
assert a[-4:] == bytes.fromhex("00f020e3"), a[-4:].hex()
a = a[:-4] + arm_b(LOAD + 0x38 + len(a) - 4, LOAD + 0x13C)
PART_B_BASE = LOAD + 0x13C
part_b1 = PART_B.split('mmu_on:')[0]
b1 = asm(part_b1, PART_B_BASE)
mmu_addr = PART_B_BASE + len(b1)
c1 = asm(CORE1, LOAD + 0x11C)
assert len(c1) <= 0x20, f"CORE1 too big: {len(c1)}"
assert c1[-4:] == bytes.fromhex("00f020e3"), c1[-4:].hex()
c1 = c1[:-4] + arm_b(LOAD + 0x11C + len(c1) - 4, mmu_addr)
b = asm(PART_B, PART_B_BASE)

payload = bytearray(0x200)
payload[0x00:0x38] = prefix
payload[0x38:0x38 + len(a)] = a
pool_bytes = b"".join(struct.pack("<II", addr, val) for addr, val in POOL)
payload[0x68:0x68 + len(pool_bytes)] = pool_bytes
payload[0xB0:0xB0 + len(blink_fn)] = blink_fn
payload[0xD8:0xD8 + len(led_fn)] = led_fn
payload[0x11C:0x11C + len(c1)] = c1
payload[0x13C:0x13C + len(b)] = b

end = 0x13C + len(b)
payload = payload[:end]
assert len(payload) <= 495, f"payload {len(payload)} > 495!"
trailer = b"SAPP" + struct.pack("<I", LOAD) + bytes([3, 0]) + b"\x00" * 6
blob = bytes(payload) + trailer
assert len(blob) <= 511, f"file {len(blob)} > 511!"

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
print(f"{OUT}: {len(blob)} bytes  payload={len(payload)}")
print(f"sha256: {hashlib.sha256(blob).hexdigest()}")
print(f"mmu_on at {hex(mmu_addr)}, PART_B {len(b)}B, PART_A {len(a)}B, CORE1 {len(c1)}B")
print("""
Boot path: prefix (DDR init from NOR - proven) -> copy 7MB -> 8 pool patches ->
sections 0x100-0x106 -> MMU on (TTBR0=0xCC430000) -> jump 0x10020000.
Expected on camera: 4 short blinks (prefix), then EG boots: LCD/USB should live.
""")
