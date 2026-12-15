"""build_sapp8.py - SAPPFIX v13: one-sector SAPP for the bricked Z50 (EG1630WN in NOR).

v13 (SAPPPLL2: 1,4,4,4,4 - the PLL lock flag [0x20024300] is clear after the loader and never sets
again, with the loader's or the firmware's values; but the loader itself hangs forever (0x12a80) if
its own lock poll fails, so the PLLs did lock in the loader and keep running - the flag is a one-shot
event the loader already cleared). Every one of the firmware's clock polls then burns a full
40M-turn timeout (~10 s each, dozens of them), which looked like a hang in v11/v12. v13 copies and
patches first, makes the poll helper 0x100208D4 return "ready" (it is only called from the early
clock/DDR set-up 0x10020658..0x1002BC14), and runs 0x10023CC4(1), (2) from the RAM copy, MMU off.
Patch headers are one word (offset << 8 | length) to keep the payload under 512 bytes.

v12 (SAPPNOR: NOR reads right; SAPPPLL: both PLLs 0x20024000/0x20044000 never lock when the firmware's
values are written on top of the loader's): at a normal power-on the loader jumps to the firmware
before its clock init 0xa8c8; only the card path runs it, and it leaves the PLL enable bits
[0x20024100]/[0x20044100] at 1. The firmware's 0x10023CC4 expects them at 0 (reset state) and only
writes 1. v12 clears both enable bits first. 0x10023CC4 keeps r12 (it pushes ip), so the second call
reuses it.

v11 (v10 on the camera: core 1 arrives, the firmware still stops before its LED-off; it waits
for the memory-fill engine 0x20070000, a DMA master, which - like the SD DMA - never finishes while
the loader's PLL 0x20024000/0x20044000 and dividers 0x2002x040/0x2004x040 stay at 0): v11 runs only
the firmware's PLL + divider part 0x10023CC4(1), (2) from NOR, not the CPU-clock part that hung.

v9 (SAPPSTEP on the camera): the CPU reads/writes DDR fine right after the loader, but the firmware's
clock/DDR set-up 0x10020394 hangs when run on top of the loader's settings. v9 does not call it
(the firmware's own call stays NOPed, as since v5): DDR and clocks stay as the loader set them.

Facts from the camera (2026-11-17):
- Playback + Menu + OK while inserting the battery runs the DSC BootLoader card path.
- The loader DMAs whole sectors of the file straight into the load address, and on the camera that
  DMA never completes (0x80100000 in DDR, 0x7F100000, 0x7F84C000 all left the LED steady). A file
  shorter than one sector is copied by the CPU from the loader's own buffer: SAPPBLNK (104 bytes at
  0x7F100000) ran. So the payload must stay below 512 bytes.
- The loader leaves DDR half set up; the firmware's own clock/DDR set-up (0x10020394) must run from
  NOR with the on-chip stack 0x04008F00, as at a normal power-on, before DDR is touched.

v8 does not restore the 18 S155 hooks (no room). It removes the reason they hang: the S155 ring
0xD0388000 is in section 0xD03, mapped Normal non-cacheable shareable (0x14422), where LDREX/STREX
never succeed on this SoC (no external exclusive monitor). The firmware's own atomics live in
inner-write-back shareable sections (0x14426, e.g. 0xCC4, 0xC29); v8 maps 0xD03 that way, so the
S155 journal works as it was designed. The firmware copies the static table to its runtime table.

Stub (core 0): DDR set-up from NOR, copy NOR 0x10000000.. (7 MB) to 0xCC400000, apply the patch list,
release core 1, MMU on with the patched table inside the copy, jump to 0x10020000.
Patches in the copy: MMU-off MCR -> NOP, TTBR0 literal -> table in the copy, the code re-read helper
and its "map back to NOR" (kept from v4), the firmware's own clock/DDR set-up call -> NOP (v5),
sections 0x100-0x106 -> 0xCC4-0xCCA, identity section for the stub, section 0xD03 -> 0x14426.
"""
import argparse, hashlib, json, struct
from pathlib import Path
import keystone
import build_sapp as b

LOAD_ADDR = 0x7F100000          # SAPPBLNK ran here on the camera
FLAG_ADDR = LOAD_ADDR + 0x7F0   # outside the file; core 1 waits for it
CLK_INIT = 0x10023CC4           # v11: firmware's PLL + divider set-up for one channel (arg 1 or 2)
POLL_HELPER = 0x100208D4        # v13: register poll with a 40M-turn count timeout
PLL_EN = 0x20024100             # v12: enable bit of PLL 0x20024000 (0x20044100 for channel 2)
POOL_SECTION = 0xD03            # S155 ring 0xD0388000
MAX_PAYLOAD = 511


CHECKPOINT_ASM = """
    movw r0, #0x2020
    movt r0, #0x0428
    mov r1, #0x2000000
    str r1, [r0]
    b .
"""


def patch_list(wn, checkpoint=None):
    p = []
    if checkpoint:   # ARM code at a firmware address: switch the card LED off and stop there
        code = bytes(keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM).asm(CHECKPOINT_ASM, checkpoint)[0])
        p.append((checkpoint - b.FW_ENTRY, code))
    assert struct.unpack_from('<I', wn, b.MCR_OFF)[0] == 0xEE010F10
    p.append((b.MCR_OFF, struct.pack('<I', b.ARM_NOP)))
    assert struct.unpack_from('<I', wn, b.TTBR_OFF)[0] == b.FW_ENTRY + b.STATIC_PT_OFF
    p.append((b.TTBR_OFF, struct.pack('<I', b.PT_RAM)))
    for off, was, new in b.CODE_EDITS:
        assert wn[off:off + len(was)] == was, hex(off)
        p.append((off, new))
    off = POLL_HELPER - b.FW_ENTRY
    assert wn[off:off + 8] == bytes.fromhex('000052e30030a0e3'), wn[off:off + 8].hex()
    p.append((off, bytes.fromhex('0000a0e31eff2fe1')))      # mov r0, #0 ; bx lr  (always "ready")
    entries = b''
    for i in range(b.SECTIONS):
        old = struct.unpack_from('<I', wn, b.STATIC_PT_OFF + (0x100 + i) * 4)[0]
        assert old >> 20 == 0x100 + i and old & 3 == 2
        entries += struct.pack('<I', (old & 0xFFFFF) | ((b.CODE_COPY >> 20) + i) << 20)
    p.append((b.STATIC_PT_OFF + 0x100 * 4, entries))
    code_attr = struct.unpack_from('<I', wn, b.STATIC_PT_OFF + 0x100 * 4)[0] & 0xFFFFF
    p.append((b.STATIC_PT_OFF + (LOAD_ADDR >> 20) * 4, struct.pack('<I', (LOAD_ADDR & 0xFFF00000) | code_attr)))
    pool = struct.unpack_from('<I', wn, b.STATIC_PT_OFF + POOL_SECTION * 4)[0]
    assert pool == 0xD0314422, hex(pool)
    p.append((b.STATIC_PT_OFF + POOL_SECTION * 4, struct.pack('<I', pool | 4)))   # B=1: inner write-back
    for va in (b.CODE_COPY, b.CODE_COPY + b.CODE_SIZE - 1):
        e = struct.unpack_from('<I', wn, b.STATIC_PT_OFF + (va >> 20) * 4)[0]
        assert e >> 20 == va >> 20 and e & 3 == 2
    return p


def encode(patches):
    out = struct.pack('<I', len(patches))
    for off, data in patches:
        assert off < 1 << 24 and 0 < len(data) < 256
        out += struct.pack('<I', off << 8 | len(data)) + data + b'\0' * (-len(data) % 4)
    return out


# Compact diag (must fit the one-sector limit): N LED-off pulses of ~0.5 s, count loops (the
# loader stops the system counter). Pulses add up: 1 = DDR set up, 3 = NOR copied, 6 = patched,
# then the jump to the firmware (which switches the LED off itself once it is running).
DIAG_BLINK = """
    blink:
        movw r2, #0x2020
        movt r2, #0x0428
    pulse:
        mov r1, #0x2000000
        str r1, [r2]
        mov r3, #0x1E0000
    d_off:
        subs r3, r3, #1
        bne d_off
        add r1, r1, #0x200
        str r1, [r2]
        mov r3, #0x1E0000
    d_on:
        subs r3, r3, #1
        bne d_on
        subs r0, r0, #1
        bne pulse
        bx lr
"""


def stub_asm(emulator, diag, blob_addr):
    skip = b.FW_OFF if emulator else 0
    def li(reg, v):
        if any((((v << r) | (v >> (32 - r))) & 0xFFFFFFFF) < 256 for r in range(0, 32, 2)):
            return f'mov {reg}, #{v:#x}'     # one instruction when it is an ARM immediate (saves room)
        return f'movw {reg}, #{v & 0xFFFF}\n        movt {reg}, #{v >> 16}'
    def blink(n):
        return f'mov r0, #{n}\n        bl blink' if diag else ''
    tail = ''
    led_off = chr(10).join(['movw r2, #0x2020', '        movt r2, #0x0428', '        mov r1, #0x2000000',
                            '        str r1, [r2]']) if diag else ''
    return f"""
        mrc p15, 0, r0, c0, c0, 5
        ands r0, r0, #0xf
        bne wait_core0
        {li('sp', b.DDR_INIT_SP)}
        {li('r1', PLL_EN)}
        mov r0, #0
        str r0, [r1]
        add r1, r1, #0x20000
        str r0, [r1]
        {li('r0', b.CODE_COPY + skip)}
        {li('r1', b.NOR_BASE + skip)}
        {li('r2', b.CODE_SIZE - skip)}
    copy_nor:
        ldmia r1!, {{r3, r4, r5, r6, r7, r8, r9, r10}}
        stmia r0!, {{r3, r4, r5, r6, r7, r8, r9, r10}}
        subs r2, r2, #32
        bne copy_nor
        {li('r11', blob_addr)}
        ldr r6, [r11], #4
        {li('r7', b.CODE_COPY + b.FW_OFF)}
    patch_loop:
        ldr r0, [r11], #4
        and r1, r0, #0xff
        add r0, r7, r0, lsr #8
    byte_copy:
        ldrb r2, [r11], #1
        strb r2, [r0], #1
        subs r1, r1, #1
        bne byte_copy
        add r11, r11, #3
        bic r11, r11, #3
        subs r6, r6, #1
        bne patch_loop
        mov r0, #1
        {li('r12', b.CODE_COPY + CLK_INIT - b.NOR_BASE)}
        blx r12
        {blink(1)}
        mov r0, #2
        blx r12
        {blink(2)}
        {li('r0', FLAG_ADDR)}
        {li('r1', b.FLAG_MAGIC)}
        str r1, [r0]
        dsb #0xf
        b mmu_on
    wait_core0:
        {li('r0', FLAG_ADDR)}
        {li('r1', b.FLAG_MAGIC)}
    wait_loop:
        ldr r2, [r0]
        cmp r2, r1
        bne wait_loop
    mmu_on:
        mov r0, #0
        mcr p15, 0, r0, c8, c7, 0
        mcr p15, 0, r0, c7, c5, 0
        mcr p15, 0, r0, c7, c5, 6
        mcr p15, 0, r0, c2, c0, 2
        {li('r0', 0x55555555)}
        mcr p15, 0, r0, c3, c0, 0
        {li('r0', b.PT_RAM)}
        mcr p15, 0, r0, c2, c0, 0
        dsb #0xf
        isb #0xf
        mrc p15, 0, r0, c1, c0, 0
        orr r0, r0, #1
        bic r0, r0, #4
        bic r0, r0, #0x1000
        mcr p15, 0, r0, c1, c0, 0
        isb #0xf
        {tail}
        {li('r0', b.FW_ENTRY)}
        bx r0
    """ + (DIAG_BLINK if diag else '')


def build(emulator=False, diag=False, checkpoint=None):
    wn = b.WN_PATH.read_bytes()
    assert b.sha256(wn) == b.WN_SHA
    blob = encode(patch_list(wn, checkpoint))
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM)
    code = bytes(ks.asm(stub_asm(emulator, diag, LOAD_ADDR), LOAD_ADDR)[0])
    code = bytes(ks.asm(stub_asm(emulator, diag, LOAD_ADDR + len(code)), LOAD_ADDR)[0])
    payload = code + blob
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f'payload {len(payload)} bytes: the loader would DMA a whole sector')
    sapp = payload + b'SAPP' + struct.pack('<I', LOAD_ADDR) + bytes([3, 0, 0, 0, 0, 0, 0, 0])
    name = 'SAPPCHK.BIN' if checkpoint else 'SAPPDIAG.BIN' if diag else 'SAPPFIX.BIN'
    rep = dict(file=name, version='v13', variant='emulator' if emulator else 'camera', size=len(sapp),
               payload=len(payload), code=len(code), patches=struct.unpack_from('<I', blob)[0],
               load_addr=hex(LOAD_ADDR), sha256=b.sha256(sapp), checkpoint=hex(checkpoint) if checkpoint else None,
               diag_blinks='1 pulse = channel-1 PLL/dividers set; 2 more pulses = channel-2 set; then copy, jump; firmware switches the LED off when it runs' if diag else None)
    return sapp, rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--emulator', action='store_true')
    ap.add_argument('--diag', action='store_true')
    ap.add_argument('--checkpoint', type=lambda x: int(x, 0), help='ARM firmware address: LED off and stop there')
    a = ap.parse_args()
    sapp, rep = build(a.emulator, a.diag, a.checkpoint)
    out = b.OUT_DIR / (('SAPPCHK' if a.checkpoint else 'SAPPDIAG' if a.diag else 'SAPPFIX') + ('-EMU' if a.emulator else '') + '.BIN')
    out.write_bytes(sapp)
    out.with_suffix('.json').write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
