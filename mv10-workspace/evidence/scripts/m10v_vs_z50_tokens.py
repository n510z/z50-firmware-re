import re,sys,os,collections
root,binp=sys.argv[1],sys.argv[2]
data=open(binp,'rb').read()
zs=set(m.group().decode() for m in re.finditer(rb'[A-Za-z_][A-Za-z0-9_]{5,}',data))
print('z50 tokens',len(zs))
ids=collections.defaultdict(set)
for dp,dn,fn in os.walk(root):
    for f in fn:
        if not f.lower().endswith(('.c','.h','.s','.inc','.cpp','.opt','.ini','.lnk','.mk')): continue
        p=os.path.join(dp,f)
        try: t=open(p,'rb').read().decode('latin-1')
        except Exception: continue
        for m in re.finditer(r'[A-Za-z_][A-Za-z0-9_]{5,}',t):
            ids[m.group()].add(os.path.relpath(p,root))
print('sdk tokens',len(ids))
common=[k for k in ids if k in zs]
print('common',len(common))
# filter generic: must contain underscore or mixed case and len>=8
dist=[k for k in common if len(k)>=8 and ('_' in k or (re.search('[a-z]',k) and re.search('[A-Z]',k)))]
print('distinct-ish',len(dist))
bypre=collections.Counter(k.split('_')[0] for k in dist)
print(bypre.most_common(60))
open(sys.argv[3],'w').write('\n'.join(f"{k}\t{len(ids[k])}\t{sorted(ids[k])[0]}" for k in sorted(dist)))
