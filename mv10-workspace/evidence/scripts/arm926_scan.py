import struct, sys, bisect
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
S, E, R = 0x119ec030, 0x11c32ef0, 0xC1000000
blob = d[S - B:E - B]; N = len(blob)
lits = {}
for j in range(0, N - 3, 4):
    v = struct.unpack_from('<I', blob, j)[0]
    if R <= v < R + N: lits.setdefault(v, []).append(R + j)
keys = sorted(lits)
print('literals into blob:', sum(len(v) for v in lits.values()), 'distinct', len(keys))
for name in [b'PSM Registered %04x.', b'SDP_Query() returned', b'CAM_Inquiry(%d, %d) return', b'L2Cap_FreeChannel(', b'Invalid SSP Event', b'CAM_GATTC_NOTIFY_UPDATE']:
    a = R + blob.find(name)
    i = bisect.bisect_left(keys, a - 0x400)
    near = [(hex(k), k - a) for k in keys[i:i+40] if abs(k - a) <= 0x400]
    print(name.decode(), hex(a), near[:8])
