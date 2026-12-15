"""Find literal-pool references to debug strings inside the Z50 ARM926 blob.
The blob lives at image 0x119ec030..0x11c32ef0 and is copied to 0xC1000000.
Usage: python -I arm926_string_xrefs.py <z50-eg-stock.bin> <out.txt>
"""
import struct, sys
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
S, E, R = 0x119ec030, 0x11c32ef0, 0xC1000000
blob = d[S - B:E - B]
keys = [b'PSM Registered %04x.', b'L2Cap_FreeChannel(', b'AllocChannel() localCid', b'SDP_Query() returned',
        b'CAM_Inquiry(%d, %d) return', b'Pairing OK', b'Invalid SSP Event', b'SPP_Open', b'CAM_GATTC_NOTIFY_UPDATE',
        b'CAM_LE_SCAN_REPORT', b'Indicating event to SMP pairing handler', b'BTE_TYPE_BASE_HCITRANSPORT',
        b'BCM4345C0_003.001.025.0187.0364', b'A926_COM_RX', b'A926_COM_TX']
out = open(sys.argv[2], 'w', encoding='utf-8')
out.write('# ARM926 blob string xrefs (runtime addresses, blob base 0xC1000000)\n')
for k in keys:
    i = blob.find(k)
    if i < 0:
        j = d.find(k); out.write(f'{k.decode():45s} not in blob (image 0x{j+B:08x})\n' if j >= 0 else f'{k.decode():45s} not found\n'); continue
    ra = R + i; p = struct.pack('<I', ra)
    refs = [R + j for j in range(0, len(blob) - 3, 4) if blob[j:j+4] == p]
    out.write(f'{k.decode():45s} str 0x{ra:08x}  literal@ {", ".join(hex(x) for x in refs[:6]) or "-"}\n')
out.close()
