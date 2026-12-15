import struct
data = open(r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN','rb').read()
targets = {0xa484:'SAPP',0xa6e4:'ProgLoad',0xa3fc:'hexdigits',0xa732:'banner',
           0x9e50:'A-colon-bslash',0xa424:'FWnotexist',0xa470:'CardNotExist',
           0xa4d4:' bytes.',0xa6f8:'-failed',0xa708:'-done',0xa714:'FileInfoInvalid',
           0xa4b8:'FileSizeInvalid',0xa4e0:'FileOpenFail',0xa48c:'FileSearchFail',
           0xa4a4:'FileNotExist',0xa4f4:'FileInfoReadFail'}
for t,name in sorted(targets.items()):
    pat = struct.pack('<I', t)
    idx=0; hits=[]
    while True:
        i = data.find(pat, idx)
        if i<0: break
        hits.append(hex(i)); idx=i+1
    print('%-16s %#07x -> %s' % (name, t, hits[:16]))
