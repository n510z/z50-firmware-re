from pathlib import Path
import struct, hashlib, sys
sys.path.insert(0, "Z:/proshivka/emulator/tools")
from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM

ROOT = Path(__file__).resolve().parent.parent
HWBOOT = (ROOT / "evidence/camera/HWBOOT-4-2026-11-14.BIN").read_bytes()
EG_ORIG = Path(r"Z:/proshivka/emulator/output/open-gate-s144/EG1630WE.BIN").read_bytes()
OUT = ROOT / "apps/out/sapp/SAPPFIX3.BIN"
LOAD = 0x81000000
EG_OFF = 0x20000
L1 = 0x8F000000
ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)

ASM_C0 = (
    # PLL init 0x04281000
    "movw r3,#0x1000;movt r3,#0x0428;"
    "ldr r1,[r3,#0x2c];movw r2,#0x163;bfi r1,r2,#0x10,#9;str r1,[r3,#0x2c];"
    "ldr r1,[r3,#0x2c];bic r1,r1,#1;str r1,[r3,#0x2c];"
    "ldr r1,[r3,#0x28];bic r1,r1,#0x400;str r1,[r3,#0x28];"
    "movw r0,#0x9C40;d1:subs r0,r0,#1;bhs d1;"
    "ldr r1,[r3,#0x2c];bic r1,r1,#2;str r1,[r3,#0x2c];"
    "ldr r1,[r3,#0x28];bic r1,r1,#0x800;str r1,[r3,#0x28];"
    "ldr r1,[r3,#0x2c];bic r1,r1,#0x70;str r1,[r3,#0x2c];"
    "movw r0,#0x1F40;d2:subs r0,r0,#1;bhs d2;"
    # SC_Top 0x04264000
    "movw r0,#0x4000;movt r0,#0x0426;"
    "mov r1,#0x21;str r1,[r0];"
    "movw r1,#0x0803;movt r1,#0x153B;str r1,[r0,#0x20];"
    # GIC
    "movw r0,#0x1000;movt r0,#0x0430;mov r1,#1;str r1,[r0];"
    # MMU identity
    "movw r3,#0x0000;movt r3,#0x8F00;mov r4,#0;mov r5,#4096;"
    "fi:orr r7,r4,r4,lsl #20;orr r7,r7,#0xC00;orr r7,r7,#2;str r7,[r3],#4;"
    "add r4,r4,#1;cmp r4,r5;blt fi;"
    "movw r3,#0x0000;movt r3,#0x8F00;add r3,r3,#0x400;"
    "mov r4,#0;movw r7,#0x0000;movt r7,#0x8100;"
    "fm:orr r0,r7,#0xC00;orr r0,r0,#2;str r0,[r3],#4;"
    "add r7,r7,#0x100000;add r4,r4,#1;cmp r4,#32;blt fm;"
    "mov r0,#0;"
    "mcr p15,0,r0,c7,c10,4;mcr p15,0,r0,c8,c7,0;mcr p15,0,r0,c7,c5,0;"
    "movw r0,#0x0000;movt r0,#0x8F00;mcr p15,0,r0,c2,c0,0;"
    "mov r0,#0;mcr p15,0,r0,c2,c0,2;"
    "movw r0,#0x5555;movt r0,#0x5555;mcr p15,0,r0,c3,c0,0;"
    "mrc p15,0,r0,c1,c0,0;orr r0,r0,#1;mcr p15,0,r0,c1,c0,0;isb;"
    "movw r0,#0x0000;movt r0,#0x1002;bx r0;"
)
ASM_ENTRY = "mrc p15,0,r0,c0,c0,5;ands r1,r0,#0xFF;bne 0x81000060;b 0x81000080;"
ASM_C1 = "wfe;b 0x81000060;"

entry_c, _ = ks.asm(ASM_ENTRY, LOAD)
c1_c, _ = ks.asm(ASM_C1, LOAD + 0x60)
c0_c, _ = ks.asm(ASM_C0, LOAD + 0x80)
print(f"entry={len(entry_c)} c1={len(c1_c)} c0={len(c0_c)}")

block0 = bytearray(0x100)
block0[0:len(entry_c)] = entry_c
block0[0x60:0x60+len(c1_c)] = c1_c
block0[0x80:0x80+len(c0_c)] = c0_c

la = bytearray(EG_OFF)
la[0:0x100] = block0
la[0x100:EG_OFF] = HWBOOT[0x100:EG_OFF]

eg = bytearray(EG_ORIG)
struct.pack_into("<I", eg, 0xBCD4, 0xE1A00000)
struct.pack_into("<I", eg, 0xBFC0, L1)

trailer = b"SAPP" + struct.pack("<I", LOAD) + bytes([3, 0]) + b"\x00" * 6
blob = bytes(la) + bytes(eg) + trailer

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
OUT.write_bytes(blob)
print(f"{OUT}: {len(blob)} bytes")
print(f"sha256: {hashlib.sha256(blob).hexdigest()}")
print("Features: PLL(0x04281000) + SC_Top(0x04264000) + GIC + MMU + boot_area + EG(S144)")
