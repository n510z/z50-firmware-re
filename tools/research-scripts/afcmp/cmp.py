import hashlib, math, re, sys

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for ch in iter(lambda:f.read(1<<20),b''): h.update(ch)
    return h.hexdigest()

def find_str(p, needle):
    data=open(p,'rb').read()
    out=[]
    start=0
    while True:
        i=data.find(needle,start)
        if i<0: break
        out.append(i); start=i+1
        if len(out)>12: break
    return out

def entropy(data):
    if not data: return 0
    freq=[0]*256
    for b in data: freq[b]+=1
    n=len(data); e=0.0
    for c in freq:
        if c: p=c/n; e-=p*math.log2(p)
    return e

z30='/z/proshivka/emulator/firmware/extracted/z30-eg-stock.bin'
z50='/z/proshivka/emulator/firmware/extracted/z50-eg-stock.bin'
print('Z30 eg-stock:', sha(z30))
print('Z50 eg-stock:', sha(z50))

needles=[b'Ver.3.02', b'EYE', b'Pet Ver', b'NikonMotionDetector', b'A:\PdAf', b'A:\Af', b'AFPX', b'AFHI', b'FaceDetectServic', b'AfService', b'0x0425', b'CvAlgorithm', b'CDNN', b'Cdnn']
for nd in needles:
    print(nd, 'Z30@', [hex(x) for x in find_str(z30,nd)], 'Z50@', [hex(x) for x in find_str(z50,nd)])
