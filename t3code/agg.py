import json,collections
from snap import surface,kind,DOC
A={}
for l in open('an.jsonl'):
    o=json.loads(l);A[o['h']]=o
S=json.load(open('snaps.json'));out=[]
LANG={'ts':'TypeScript','mts':'TypeScript','cts':'TypeScript','tsx':'TSX (React)','js':'JavaScript','jsx':'JavaScript','mjs':'JavaScript','cjs':'JavaScript','kt':'Kotlin','kts':'Kotlin','swift':'Swift','c':'C / C++ / Obj-C','h':'C / C++ / Obj-C','cc':'C / C++ / Obj-C','cpp':'C / C++ / Obj-C','hpp':'C / C++ / Obj-C','mm':'C / C++ / Obj-C','m':'C / C++ / Obj-C','css':'CSS','astro':'Astro / HTML','html':'Astro / HTML','rs':'Rust'}
KEYS='sup todo any dbl loose nn memo eff st tst mock em fn f60 f100 f200 cx15 cx30 cxs catch0'.split()
for s in S:
    r=dict(v=s['v'],npm=s['npm'])
    if 'sha' in s:
        r.update(sha=s['sha'],ci=s['ci'],vend=s['vend'])
        surf=collections.defaultdict(lambda:collections.Counter());lang=collections.Counter();q=collections.defaultdict(collections.Counter);docs=[0,0];top=[];ff=collections.Counter()
        for h,p in s['files']:
            o=A[h];e=o['e']
            if e in DOC: docs[0]+=1;docs[1]+=o['nb'];continue
            sf,k=surface(p),kind(p);code=o['nb']-o['cm']
            surf[sf][k]+=code
            if k in('prod','test'):lang[LANG.get(e,'Other')]+=code
            x=q[k];x['files']+=1;x['code']+=code;x['cm']+=o['cm']
            if 'fn' in o:
                x['jscode']+=code;x['jscm']+=o['cm'];x['jsfiles']+=1
                for y in KEYS:x[y]+=o[y]
            if o['nb']>500:x['big500']+=1
            if o['nb']>1000:x['big1000']+=1;x['big1000code']+=code
            if k=='prod':top.append((o['nb'],p,o.get('maxf',0),o.get('maxcx',0)))
        top.sort(reverse=True)
        r.update(surf={a:dict(b) for a,b in surf.items()},lang=dict(lang),q={a:dict(b) for a,b in q.items()},docs=docs,top=top[:10],topfn=sorted(top,key=lambda t:-t[2])[:5],topcx=sorted(top,key=lambda t:-t[3])[:5])
    out.append(r)
json.dump(out,open('rel.json','w'))
for r in out:
    if 'sha' not in r:print(r['v'],'no tag');continue
    p,t=r['q']['prod'],r['q'].get('test',{});k=p['jscode']/1000
    print(r['v'],r['ci'][:10],'prod',p['code'],'test',t['code'],'cm%%=%.1f'%(100*p['jscm']/(p['jscm']+p['jscode'])),'big1k',p['big1000'],'%.0f%%'%(100*p['big1000code']/p['code']),'|/k: any %.2f dbl %.2f nn %.2f memo %.2f eff %.2f sup %.2f em %.2f f100 %.2f cx30 %.2f'%tuple(p[x]/k for x in('any','dbl','nn','memo','eff','sup','em','f100','cx30')),'tests',t['tst'],'mock',t['mock'],'todo',p['todo'])
