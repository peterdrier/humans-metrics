import json,subprocess,collections,sys
from snap import *
import datetime as D
L=g('log','--first-parent','HEAD','--format=%H %ct').split('\n');day={}
for l in L:
    if l:
        h,t=l.split();d=D.datetime.fromtimestamp(int(t),D.timezone.utc).strftime('%Y-%m-%d');day.setdefault(d,h)
def files(h):
    for l in g('-c','core.quotepath=off','ls-tree','-r',h).splitlines():
        m,p=l.split('\t',1);mo,ty,sha=m.split()
        if ty!='blob' or mo=='120000' or skip(p):continue
        e=p.rsplit('.',1)[-1].lower() if '.' in p.rsplit('/',1)[-1] else ''
        if e in CODE:yield sha,p,e
if sys.argv[1]=='blobs':
    b={}
    for d,h in day.items():
        for s,p,e in files(h):b[s]=e
    json.dump(b,open('blobs.json','w'));print(len(day),len(b))
else:
    A={}
    for l in open('an.jsonl'):
        o=json.loads(l);A[o['h']]=o
    KEYS='sup any dbl nn memo eff tst mock em fn f100 f200 cx30'.split();out=[]
    for d in sorted(day):
        q={'prod':collections.Counter(),'test':collections.Counter()}
        for s,p,e in files(day[d]):
            k=kind(p)
            if k not in q:continue
            o=A[s];x=q[k];c=o['nb']-o['cm'];x['code']+=c;x['files']+=1
            if o['nb']>1000:x['big']+=1;x['bigcode']+=c
            if 'fn' in o:
                x['js']+=c;x['jscm']+=o['cm']
                for y in KEYS:x[y]+=o[y]
        out.append(dict(d=d,h=day[d][:10],**{k:dict(v) for k,v in q.items()}))
    json.dump(out,open('daily.json','w'));print(len(out))
