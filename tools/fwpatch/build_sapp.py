"""build_sapp.py  -  SAPP recovery for a Z50 bricked by EG1630WN (S155-LOG ldrex hooks)

The NOR flash holds WN, whose 18 hooks hang the real camera at every power-on.
"DSC BootLoader 0.02" loads A:\\SAPP*.BIN from the card before the main firmware and
jumps to it (ARM, MMU off, caches off and cleaned, both cores enter the same address).

Recovery mechanism (v7)
-----------------------
v7: the loader reads whole sectors of the file by SD DMA straight into the load address; on the
camera that DMA only works into its own buffer area 0x7F8xxxxx (SAPPBLNK, 104 bytes, ran from
0x7F100000 only because a short file is copied by the CPU). Load right after the loader's data.
v6: the payload lives in on-chip memory 0x7F100000 (the loader hangs reading a file into DDR on the
camera: its own DDR set-up is incomplete) and first runs the firmware's own clock/DDR set-up from
NOR (0x10020394, stack 0x04008F00, exactly as at a normal power-on). v5 kept: the firmware does not
repeat that set-up from its DDR copy.

Stock firmware itself copies its first 7 MB of code to RAM at 0xCC400000 after start and
remaps VA 0x10000000-0x106FFFFF there (seen on the real camera: CODE_COPY_PA=CC400000).
The stub does that same thing *before* the firmware starts, with the hooks removed:

1. core 0 copies NOR 0x10000000..0x106FFFFF to RAM 0xCC400000 (the firmware's own code-copy area),
2. patches the RAM copy: WM bytes at the 18 hook sites, NOP for the MMU-off write at entry,
   TTBR0 literal -> the page table inside the RAM copy, sections 0x100-0x106 -> 0xCC4-0xCCA,
3. both cores switch the MMU on with that table and jump to 0x10020000.
The firmware later copies this table to its runtime table (the redirect survives), copies
"VA 0x10000000" onto 0xCC400000 (the same memory, a no-op) and remaps to it (already so).

The firmware's own re-read of that code from NOR is switched off (CODE_EDITS), otherwise it
would overwrite the repaired copy with the hooked code.

All 18 hook sites are below 7 MB; everything above stays on NOR, which equals WM there.
After the camera starts, flash EG1630WM.BIN / stock C2.60 from the menu to repair NOR.

--emulator: skip the boot-loader region 0x10000000-0x1001FFFF, which the QEMU lab does not
model; every other byte of the stub is the same.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

import keystone

HERE = Path(__file__).resolve().parent
WM_PATH = HERE.parent / 'out' / 'usbw' / 'EG1630WM.BIN'
WM_SHA = '7cd4c0e892df71b8aa92ffc0a260b670ca6fb3bf9021f8b7cbe8e434512e2395'
WN_PATH = HERE.parent / 'out' / 'usbw' / 'EG1630WN.BIN'
WN_SHA = '364fb4fdfe63d29380268d47045bdbb8a5d59e7865f6dd075dc2c982d7295df0'
OUT_DIR = HERE.parent / 'out' / 'sapp'

FW_ENTRY = 0x10020000          # firmware file is mapped here in NOR
FW_OFF = 0x20000               # firmware offset inside the NOR/code-copy region
LOAD_ADDR = 0x7F84C000         # v7: next to the loader's own DMA buffers (0x7F800000-0x7F84B260); the
                               # SD DMA hangs on the camera for 0x7F100000 and for DDR 0x80100000
DDR_INIT = 0x10020394          # firmware's own clock/DDR set-up, run from NOR as at a normal power-on
DDR_INIT_SP = 0x04008F00       # on-chip stack the firmware itself uses for that call (0x1002bdb4)
NOR_BASE = 0x10000000
CODE_COPY = 0xCC400000         # firmware's own RAM area for its first 7 MB of code
CODE_SIZE = 0x00700000
STATIC_PT_OFF = 0x10000        # static page table: file offset (VA 0x10030000)
PT_RAM = CODE_COPY + FW_OFF + STATIC_PT_OFF      # 0xCC430000
STUB_PAD = 0x200
FLAG_ADDR = LOAD_ADDR + STUB_PAD - 4             # last padding word of the stub
FLAG_MAGIC = 0x5A50AA55
MCR_OFF = 0xBCD4               # MCR p15,0,r0,c1,c0,0 that switches the MMU off at entry
TTBR_OFF = 0xBFC0              # literal loaded into TTBR0 at entry
ARM_NOP = 0xE1A00000
SECTIONS = CODE_SIZE >> 20     # 7

# The firmware re-reads its first 7 MB from NOR with a flash-read helper and so would bring
# the hooks back; keep the RAM copy instead.  (file offset, expected bytes, replacement)
CODE_EDITS = [
    (0x101aaaa4 - FW_ENTRY, bytes.fromhex('70b5'), bytes.fromhex('7047')),   # code re-read helper: bx lr
    (0x101aaac6 - FW_ENTRY, bytes.fromhex('0146'), bytes.fromhex('0949')),   # "map back to NOR": target = RAM copy
    # v5: the reset path's clock/DDR set-up (bl 0x10020394: PLLs, clock gates, both DDR controllers)
    # reprograms DDR while this code now runs FROM DDR - the real camera hangs there (QEMU does not
    # model it). The boot loader has already run the same sequence on the service path, so skip it.
    (0x1002bdc0 - FW_ENTRY, bytes.fromhex('73d1ffeb'), bytes.fromhex('0000a0e1')),
]

HOOK_SITES = [  # (file offset, size)
    (249648, 8), (251104, 8), (499400, 8), (247976, 8), (250166, 10), (235534, 10),
    (306004, 8), (309838, 10), (309700, 8), (2268330, 10), (2281056, 8), (2002178, 10),
    (3601212, 8), (3432236, 8), (3223232, 8), (3222448, 8), (232456, 8), (3457098, 10),
]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def patch_list(wm, wn):
    limit = CODE_SIZE - FW_OFF
    patches = []
    covered = set()
    for off, size in HOOK_SITES:
        assert off + size <= limit, 'hook above the RAM code copy'
        patches.append((off, wm[off:off + size]))
        covered.update(range(off, off + size))
    stray = [i for i in range(limit) if wm[i] != wn[i] and i not in covered]
    if stray:
        raise ValueError(f'WN differs from WM outside the hook sites below 7 MB: {hex(stray[0])}')
    if struct.unpack_from('<I', wn, MCR_OFF)[0] != 0xEE010F10:
        raise ValueError('MMU-off MCR not found')
    patches.append((MCR_OFF, struct.pack('<I', ARM_NOP)))
    if struct.unpack_from('<I', wn, TTBR_OFF)[0] != FW_ENTRY + STATIC_PT_OFF:
        raise ValueError('TTBR0 literal not found')
    patches.append((TTBR_OFF, struct.pack('<I', PT_RAM)))
    for off, was, new in CODE_EDITS:
        if wn[off:off + len(was)] != was:
            raise ValueError(f'unexpected code at {off:#x}')
        patches.append((off, new))
    entries = b''
    for i in range(SECTIONS):
        old = struct.unpack_from('<I', wn, STATIC_PT_OFF + (0x100 + i) * 4)[0]
        if old >> 20 != 0x100 + i or old & 3 != 2:
            raise ValueError('unexpected static page-table entry')
        entries += struct.pack('<I', (old & 0xFFFFF) | ((CODE_COPY >> 20) + i) << 20)
    patches.append((STATIC_PT_OFF + 0x100 * 4, entries))
    # the stub keeps running at LOAD_ADDR right after the MMU goes on: map that section onto itself
    # with the attributes the firmware uses for its own code sections
    code_attr = struct.unpack_from('<I', wn, STATIC_PT_OFF + 0x100 * 4)[0] & 0xFFFFF
    patches.append((STATIC_PT_OFF + (LOAD_ADDR >> 20) * 4, struct.pack('<I', (LOAD_ADDR & 0xFFF00000) | code_attr)))
    # the table must map the code copy onto itself
    for va in (CODE_COPY, CODE_COPY + CODE_SIZE - 1):
        e = struct.unpack_from('<I', wn, STATIC_PT_OFF + (va >> 20) * 4)[0]
        if e >> 20 != va >> 20 or e & 3 != 2:
            raise ValueError(f'{va:#x} is not identity-mapped by the firmware table')
    return patches


def encode(patches):
    buf = struct.pack('<I', len(patches))
    for off, data in patches:
        buf += struct.pack('<II', off, len(data)) + data + b'\0' * (-len(data) % 4)
    return buf


# Diagnostic blink codes (SAPPDIAG): core 0 shows N LED-off pulses at each stub stage.
# LED = boot-loader GPIO 0x89: register 0x04282020, bit 9, write mask in bit 25. Delays are count
# loops: the loader's deinit stops the system counter (CNTPCT frozen); the camera did ~4M turns/s
# (SAPPBLNK). Leaf routine: r0-r2, r12 only, no stack.
DIAG_BLINK = """
    blink:
        mov r12, lr
    blink_loop:
        movw r1, #0x0000
        movt r1, #0x0200
        movw r2, #0x2020
        movt r2, #0x0428
        str r1, [r2]
        movw r1, #0x8480
        movt r1, #0x001E
        b delay_then_on
    blink_on:
        movw r1, #0x0200
        movt r1, #0x0200
        movw r2, #0x2020
        movt r2, #0x0428
        str r1, [r2]
        movw r1, #0x8480
        movt r1, #0x001E
        bl delay
        subs r0, r0, #1
        bne blink_loop
        movw r1, #0x1B00
        movt r1, #0x00B7
        bl delay
        mov lr, r12
        bx lr
    delay_then_on:
        bl delay
        b blink_on
    delay:
        subs r1, r1, #1
        bne delay
        bx lr
"""

def build_stub(emulator, diag=False):
    skip = FW_OFF if emulator else 0
    def blink(n):
        return (f'mov r0, #{n}' + chr(10) + '        bl blink') if diag else ''
    tail_blink = chr(10).join(['mrc p15, 0, r0, c0, c0, 5', '        ands r0, r0, #0xf', '        bne go_fw',
                                blink(5), '    go_fw:']) if diag else ''
    def li(reg, value):
        return f'movw {reg}, #{value & 0xFFFF}\n        movt {reg}, #{value >> 16}'
    asm = f"""
        mrc p15, 0, r0, c0, c0, 5
        ands r0, r0, #0xf
        bne wait_core0
        {blink(1)}

        {li('sp', DDR_INIT_SP)}
        {li('r12', DDR_INIT)}
        blx r12
        {blink(2)}

        {li('r0', CODE_COPY + skip)}
        {li('r1', NOR_BASE + skip)}
        {li('r2', CODE_SIZE - skip)}
    copy_nor:
        ldmia r1!, {{r3, r4, r5, r6, r7, r8, r9, r10}}
        stmia r0!, {{r3, r4, r5, r6, r7, r8, r9, r10}}
        subs r2, r2, #32
        bne copy_nor
        {blink(3)}

        {li('r11', LOAD_ADDR + STUB_PAD)}
        ldr r6, [r11], #4
        {li('r7', CODE_COPY + FW_OFF)}
    patch_loop:
        ldr r0, [r11], #4
        ldr r1, [r11], #4
        add r0, r7, r0
    byte_copy:
        ldrb r2, [r11], #1
        strb r2, [r0], #1
        subs r1, r1, #1
        bne byte_copy
        add r11, r11, #3
        bic r11, r11, #3
        subs r6, r6, #1
        bne patch_loop
        {blink(4)}

        {li('r0', FLAG_ADDR)}
        {li('r1', FLAG_MAGIC)}
        str r1, [r0]
        dsb #0xf
        b mmu_on

    wait_core0:
        {li('r0', FLAG_ADDR)}
        {li('r1', FLAG_MAGIC)}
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
        {li('r0', PT_RAM)}
        mcr p15, 0, r0, c2, c0, 0
        dsb #0xf
        isb #0xf
        mrc p15, 0, r0, c1, c0, 0
        orr r0, r0, #1
        bic r0, r0, #4
        bic r0, r0, #0x1000
        mcr p15, 0, r0, c1, c0, 0
        isb #0xf
        {tail_blink}
        {li('r0', FW_ENTRY)}
        bx r0
    """ + (DIAG_BLINK if diag else '')
    code = bytes(keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM).asm(asm, LOAD_ADDR)[0])
    if len(code) > STUB_PAD - 4:
        raise ValueError(f'stub too large: {len(code)}')
    code += struct.pack('<I', ARM_NOP) * ((STUB_PAD - len(code)) // 4)
    assert len(code) == STUB_PAD
    return code


def verify(wm, wn, blob):
    """Apply the encoded table to WN's first 7 MB and compare with WM."""
    limit = CODE_SIZE - FW_OFF
    ram = bytearray(wn[:limit])
    pos = 4
    for _ in range(struct.unpack_from('<I', blob, 0)[0]):
        off, size = struct.unpack_from('<II', blob, pos)
        pos += 8
        assert off + size <= limit
        ram[off:off + size] = blob[pos:pos + size]
        pos += size + (-size % 4)
    assert pos == len(blob)
    expect = bytearray(wm[:limit])
    expect[MCR_OFF:MCR_OFF + 4] = struct.pack('<I', ARM_NOP)
    expect[TTBR_OFF:TTBR_OFF + 4] = struct.pack('<I', PT_RAM)
    for off, was, new in CODE_EDITS:
        assert expect[off:off + len(was)] == was
        expect[off:off + len(new)] = new
    for i in range(SECTIONS):
        o = STATIC_PT_OFF + (0x100 + i) * 4
        e = struct.unpack_from('<I', ram, o)[0]
        assert e >> 20 == (CODE_COPY >> 20) + i
        expect[o:o + 4] = ram[o:o + 4]
    o = STATIC_PT_OFF + (LOAD_ADDR >> 20) * 4
    expect[o:o + 4] = ram[o:o + 4]
    assert ram == expect, 'patched RAM copy is not WM'
    assert wm[limit:len(wm) - 2] == wn[limit:len(wm) - 2], 'WN differs from WM above 7 MB'


def build(emulator=False, diag=False):
    wm, wn = WM_PATH.read_bytes(), WN_PATH.read_bytes()
    if sha256(wm) != WM_SHA or sha256(wn) != WN_SHA:
        raise ValueError('firmware SHA-256 mismatch')
    blob = encode(patch_list(wm, wn))
    verify(wm, wn, blob)
    sapp = build_stub(emulator, diag) + blob + b'SAPP' + struct.pack('<I', LOAD_ADDR) + bytes([3, 0, 0, 0, 0, 0, 0, 0])
    report = dict(file='SAPPDIAG.BIN' if diag else 'SAPPFIX.BIN', variant='emulator' if emulator else 'camera',
                  diag_blinks='core0: 1 entry, 2 DDR set up, 3 NOR copied, 4 patched, 5 MMU on -> firmware' if diag else None, size=len(sapp),
                  num_patches=struct.unpack_from('<I', blob, 0)[0], load_addr=hex(LOAD_ADDR),
                  code_copy=hex(CODE_COPY), page_table=hex(PT_RAM), sha256=sha256(sapp),
                  after_recovery='Flash EG1630WM.BIN or stock C2.60 from the camera update menu')
    return sapp, report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--emulator', action='store_true')
    p.add_argument('--diag', action='store_true', help='LED blink codes at each stub stage (SAPPDIAG.BIN)')
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    sapp, report = build(a.emulator, a.diag)
    name = 'SAPPDIAG' if a.diag else 'SAPPFIX'
    out = a.output or OUT_DIR / (name + ('-EMU.BIN' if a.emulator else '.BIN'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(sapp)
    out.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
