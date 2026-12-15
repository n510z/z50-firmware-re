import sys,re,struct,collections
p=sys.argv[1]
d=open(p,'rb').read()
print(p,len(d))
pats=[b'Milbeaut',b'MILBEAUT',b'M10V',b'M-10V',b'SC2000',b'MB86',b'MB91',b'Socionext',b'SOCIONEXT',b'Fujitsu',b'FUJITSU',b'M8M',b'M7M',b'M9M',b'MLB',b'T-Kernel',b'T-Monitor',b'ITRON',b'eSOL',b'PrFILE',b'Cortex',b'CORTEX',b'Linux',b'CEVA',b'FotoNation',b'WAVE5',b'wave5',b'Wave5',b'CODA',b'HEVC',b'H265',b'H.265',b'H264',b'H.264',b'AVC',b'SLVS',b'LVDS',b'MIPI',b'LPDDR',b'DDR3',b'eMMC',b'NAND',b'UHS',b'PCIe',b'xHCI',b'DWC',b'dwc3',b'Synopsys',b'ARM ',b'armv7',b'ARMv7',b'NEON',b'GIC',b'JDSP',b'Softune',b'RealView',b'ARM Compiler',b'GCC:',b'IAR',b'Copyright',b'Version',b'EXPEED',b'Karine',b'HDMI',b'gyro',b'Gyro',b'GYRO',b'IMX',b'TOSHIBA',b'Toshiba',b'MegaChips',b'Renesas',b'Panasonic',b'Ambarella',b'ASIC']
for q in pats:
    offs=[m.start() for m in re.finditer(re.escape(q),d)]
    if not offs: print('%-12s 0'%q.decode()); continue
    ex=[]
    for o in offs[:6]:
        s=o
        while s>0 and 32<=d[s-1]<127 and o-s<40: s-=1
        e=o
        while e<len(d) and 32<=d[e]<127 and e-o<70: e+=1
        ex.append('%x:%s'%(o,d[s:e].decode('latin1')))
    print('%-12s %d  %s'%(q.decode(),len(offs),' | '.join(ex)))
