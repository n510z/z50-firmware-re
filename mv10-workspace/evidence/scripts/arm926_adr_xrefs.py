"""Find PC-relative (ADR / ADD rX,PC,#imm / LDR rX,[PC,#imm]) references to strings in the Z50 ARM926 blob.
Usage: python -I arm926_adr_xrefs.py <z50-eg-stock.bin> <out.txt> [string ...]
"""
import struct, sys, capstone
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
S, E, R = 0x119ec030, 0x11c32ef0, 0xC1000000
blob = d[S - B:E - B]; N = len(blob)
names = [s.encode() for s in sys.argv[3:]] or [
 b'PSM Registered %04x.', b'AllocChannel() localCid', b'L2Cap_FreeChannel(', b'SDP_Query() returned',
 b'CAM_Inquiry(%d, %d) return', b'Invalid SSP Event', b'SPP_Open', b'service available on RFCOMM channel',
 b'CAM_GATTC_NOTIFY_UPDATE', b'CAM_LE_SCAN_REPORT', b'Pairing OK', b'SPP_CONNECT rcvd.', b'CAM_SPPREAD_ACCEPT',
 b'BTE_TYPE_BASE_L2CAP', b'ODR_CONN_PSM_UNSUPP', b'Pairing Request status']
targets = {}
for n in names:
    o = blob.find(n)
    while o >= 0:
        targets[R + o] = n.decode(); o = blob.find(n, o + 1)
arm = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
thb = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
hits = []
win = 0x1000
for t, n in targets.items():
    lo = max(0, t - R - win)
    # ARM: add rd, pc, #imm  /  sub rd, pc, #imm
    for o in range(lo & ~3, min(N, t - R + win), 4):
        w = struct.unpack_from('<I', blob, o)[0]
        if (w & 0x0FFF0000) in (0x028F0000, 0x024F0000):
            rot = (w >> 8) & 0xF; imm = w & 0xFF; imm = ((imm >> (2*rot)) | (imm << (32 - 2*rot))) & 0xFFFFFFFF
            pc = R + o + 8
            tgt = pc + imm if (w & 0x0FFF0000) == 0x028F0000 else pc - imm
            if tgt == t: hits.append((t, n, R + o, 'ARM add/sub pc'))
    # Thumb: ADR rd,label (10100 rd imm8): target = Align(pc+4,4)+imm8*4
    for o in range(lo & ~1, min(N, t - R + 1), 2):
        h = struct.unpack_from('<H', blob, o)[0]
        if (h & 0xF800) == 0xA000:
            tgt = ((R + o + 4) & ~3) + (h & 0xFF) * 4
            if tgt == t: hits.append((t, n, R + o, 'Thumb ADR'))
with open(sys.argv[2], 'w', encoding='utf-8') as f:
    f.write('# PC-relative string refs in ARM926 blob (runtime base 0xC1000000)\n')
    for t, n, at, kind in sorted(hits, key=lambda x: x[1]):
        f.write(f'{n:40s} str 0x{t:08x}  ref 0x{at:08x}  {kind}\n')
print(len(targets), 'strings,', len(hits), 'refs')
