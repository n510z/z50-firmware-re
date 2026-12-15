"""SAPP RAM recovery candidate; restores all WN hooks. Never writes NOR.

Separate from historical builders: Thumb-2 keeps the complete patch set below
one SD sector. Hardware clock/DDR state is intentionally left as the loader left
it. Successful CPU emulation is not a claim of hardware recovery.
"""
import hashlib
import json
import struct
from pathlib import Path
import keystone
import build_sapp as b

LOAD = 0x7F100000
OUT = b.OUT_DIR / 'recovery-r1'


def patches(wm, wn):
    # Reuse verified expected bytes, but use our own SRAM identity mapping.
    p = b.patch_list(wm, wn)
    p[-1] = (b.STATIC_PT_OFF + (LOAD >> 20) * 4,
             struct.pack('<I', LOAD | (struct.unpack_from('<I', wn, b.STATIC_PT_OFF + 0x400)[0] & 0xFFFFF)))
    return p


def assembly(table):
    return f'''
        mrc p15, 0, r0, c0, c0, 5
        ands r0, r0, #15
        bne secondary
        ldr r0, ={b.CODE_COPY:#x}
        ldr r1, ={b.NOR_BASE:#x}
        mov.w r2, #{b.CODE_SIZE:#x}
    copy:
        ldm r1!, {{r3-r6}}
        stm r0!, {{r3-r6}}
        subs r2, #16
        bne copy
        adr.w r4, table
        ldr r5, ={b.CODE_COPY + b.FW_OFF:#x}
        movs r6, #25
    patch:
        ldr r0, [r4], #4
        uxtb r1, r0
        add.w r0, r5, r0, lsr #8
    bytes:
        ldrb r2, [r4], #1
        strb r2, [r0], #1
        subs r1, #1
        bne bytes
        subs r6, #1
        bne patch
        dmb sy
        adr.w r0, ready
        movs r1, #1
        str r1, [r0]
        b mmu
    secondary:
        adr.w r0, ready
    wait:
        ldr r1, [r0]
        cmp r1, #1
        bne wait
        dmb sy
    mmu:
        movs r0, #0
        mcr p15, 0, r0, c8, c7, 0
        mcr p15, 0, r0, c2, c0, 2
        mvn r0, #0
        mcr p15, 0, r0, c3, c0, 0
        ldr r0, ={b.PT_RAM:#x}
        mcr p15, 0, r0, c2, c0, 0
        dsb sy
        isb sy
        mrc p15, 0, r0, c1, c0, 0
        orr r0, r0, #1
        mcr p15, 0, r0, c1, c0, 0
        isb sy
        ldr r0, ={b.FW_ENTRY:#x}
        bx r0
        .align 2
    ready:
        .word 0
        .ltorg
    table:
    '''


def build():
    wm, wn = b.WM_PATH.read_bytes(), b.WN_PATH.read_bytes()
    if b.sha256(wm) != b.WM_SHA or b.sha256(wn) != b.WN_SHA:
        raise ValueError('Requires exact WM and WN images')
    p = patches(wm, wn)
    assert len(p) == 25
    # Unpadded records; SCTLR.A must be clear (set explicitly at entry).
    blob = b''.join(struct.pack('<I', off << 8 | len(data)) + data for off, data in p)
    arm = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM)
    entry = bytes(arm.asm('mrc p15,0,r0,c1,c0,0; bic r0,r0,#2; mcr p15,0,r0,c1,c0,0; isb; add r0,pc,#1; bx r0', LOAD)[0])
    thumb = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB)
    code = bytes(thumb.asm(assembly(None), LOAD + len(entry))[0])
    payload = entry + code + blob
    if len(payload) + 16 >= 512:
        raise ValueError(f'file must be <512, got {len(payload)+16} (code={len(entry)+len(code)}, table={len(blob)})')
    sapp = payload + b'SAPP' + struct.pack('<I', LOAD) + bytes([3, 0]) + bytes(6)
    return sapp, dict(version='recovery-r1', size=len(sapp), code_bytes=len(entry)+len(code),
                     patch_count=len(p), hooks_restored=18, sha256=b.sha256(sapp),
                     load=hex(LOAD), nor_write=False, hardware_verified=False,
                     source_wn_sha256=b.WN_SHA, source_wm_sha256=b.WM_SHA,
                     limitation='Retains loader clocks/DDR; hardware DMA/boot unverified'), p


def main():
    data, report, p = build()
    OUT.mkdir(exist_ok=True)
    (OUT / 'SAPP.BIN').write_bytes(data)
    (OUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
