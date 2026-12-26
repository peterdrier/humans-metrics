# em dashes in text strings of production code per day, without scripts and tooling
import datetime as D,json
from snap import *
A={}
for l in open('an.jsonl'):
    o=json.loads(l)
    if o.get('em'):A[o['h']]=o['em']
day={};E={}
for l in g('log','--first-parent','HEAD','--format=%H %ct').splitlines():
    h,t=l.split();day.setdefault(D.datetime.fromtimestamp(int(t),D.timezone.utc).strftime('%Y-%m-%d'),h)
for d in sorted(day):
    c=0
    for l in g('ls-tree','-r',day[d]).splitlines():
        m,p=l.split('\t',1);n=A.get(m.split()[2])
        if n and not skip(p) and kind(p)=='prod' and surface(p)!='tooling':c+=n
    E[d]=c
json.dump(E,open('em.json','w'))
