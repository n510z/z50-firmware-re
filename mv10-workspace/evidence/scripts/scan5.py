import sys,collections,numpy as np
names={(0,0,0,0):'MIDR',(0,0,0,5):'MPIDR',(4,15,0,0):'CBAR',(0,14,0,0):'CNTFRQ',(0,1,0,1):'ACTLR',(0,1,0,0):'SCTLR',(0,14,2,1):'CNTP_CTL',(0,14,3,1):'CNTV_CTL',(0,0,1,0):'ID_PFR0',(0,0,0,1):'CTR',(1,0,0,1):'CLIDR',(1,0,0,0):'CCSIDR',(0,15,0,0):'c15 impl',(0,12,0,0):'VBAR',(0,1,0,2):'CPACR',(0,2,0,0):'TTBR0',(0,9,12,0):'PMCR',(0,13,0,3):'TPIDRURO',(0,13,0,4):'TPIDRPRW',(1,9,0,2):'L2CTLR',(1,15,0,0):'L2ACTLR/..'}
for p in sys.argv[1:]:
    d=open(p,'rb').read(); print('==',p.split('/')[-1])
    w=np.frombuffer(d[:len(d)//4*4],dtype='<u4')
    idx=np.where((w&0xFF100F10)==0xEE100F10)[0]   # ARM mode MRC p15, cond AL
    c=collections.Counter()
    for i in idx:
        x=int(w[i]); c[((x>>21)&7,(x>>16)&15,x&15,(x>>5)&7)]+=1
    print(' ARM-mode MRC p15:',', '.join('%s%s:%d'%(names.get(k,''),k,v) for k,v in sorted(c.items()) if k in names))
    h=np.frombuffer(d[:len(d)//2*2],dtype='<u2')
    idx=np.where(((h[:-1]&0xff10)==0xee10)&((h[1:]&0x0f10)==0x0f10))[0]
    c=collections.Counter()
    for i in idx:
        a=int(h[i]);b=int(h[i+1]); c[((a>>5)&7,a&15,b&15,(b>>5)&7)]+=1
    print(' Thumb MRC p15:',', '.join('%s%s:%d'%(names.get(k,''),k,v) for k,v in sorted(c.items()) if k in names))
    # show where MIDR is read in ARM mode with following 6 words
    idx=np.where(w==0xEE100F10)[0]
    for r in range(16):
        for i in np.where(w==(0xEE100F10|(r<<12)))[0][:3]:
            print('  MIDR read r%d @file 0x%x: '%(r,i*4)+' '.join('%08x'%int(x) for x in w[i:i+8]))
