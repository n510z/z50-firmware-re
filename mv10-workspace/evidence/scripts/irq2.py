import sys,re
for p in sys.argv[1:]:
    d=open(p,'rb').read()
    m=re.search(rb'C[AR]\d+_CPU0_COM_?RX|CPU0_COMRX|_COM_RX',d)
    print('==',p.split('/')[-1], hex(m.start()) if m else None)
    if not m: continue
    a=m.start()-64
    # stride 0x20 records
    a=d.rfind(b'\0',0,m.start())+1
    names=[];i=0;empty=0
    while empty<12 and i<400:
        r=d[a+i*0x20:a+i*0x20+0x20].split(b'\0')[0]
        if re.fullmatch(rb'[A-Za-z0-9_]{2,31}',r): names.append('%d:%s'%(i,r.decode())); empty=0
        else: empty+=1
        i+=1
    print(' '.join(names))
