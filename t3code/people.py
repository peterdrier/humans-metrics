from prs import *
import datetime as D
R=json.load(open('prs.json'));ub=json.load(open('ub.json'));non=json.load(open('nonpr.json'))
END=max(P(c['ci']) for c in C)
def wk(t):
    d=D.datetime.fromtimestamp(t,D.timezone.utc).date();return (d-D.timedelta(days=d.weekday())).isoformat()
from look import ty
Gs=['theo','team','regular','other','bot']
W=collections.defaultdict(lambda:dict(c=collections.Counter(),ty=collections.Counter(),op=collections.Counter(),mg=collections.Counter(),m48=collections.Counter(),el=collections.Counter(),iss=0,auth=set(),new=0))
seen=set();MO=collections.defaultdict(collections.Counter);per=collections.defaultdict(collections.Counter);auth=collections.defaultdict(lambda:collections.defaultdict(set))
for c in sorted(C,key=lambda c:P(c['ci'])):
    t=P(c['ci']);w=W[wk(t)];r=person(c['an'],c['ae']);g=group(r);w['c'][g]+=1;w['ty'][ty(c['s'])]+=1
    if g!='bot':
        w['auth'].add(r)
        if r not in seen:seen.add(r);w['new']+=1
    MO[c['ci'][:7]][g]+=1;per[r][wk(t)]+=1
for x in R:
    if not x['open']:continue
    w=W[wk(x['open'])];g=x['g'] if x['g'] in Gs else 'other';w['op'][g]+=1
    if x['m']:w['mg'][g]+=1
    if x['open']<END-2*86400:
        w['el'][g]+=1
        if x['m'] and x['m']-x['open']<2*86400:w['m48'][g]+=1
for n in non:
    if ub[n] and ub[n]<9e18:W[wk(ub[n])]['iss']+=1
weeks=[dict(w=k,c=dict(v['c']),ty=dict(v['ty']),op=dict(v['op']),mg=dict(v['mg']),m48=dict(v['m48']),el=dict(v['el']),iss=v['iss'],auth=len(v['auth']),new=v['new']) for k,v in sorted(W.items())]
top=[r for r in cnt if group(r) in('theo','team','regular')];top.sort(key=lambda r:({'theo':0,'team':1,'regular':2}[group(r)],-cnt[r]))
ppl=[dict(n=name[r],g=group(r),t=cnt[r],w=dict(per[r])) for r in top]
if __name__=='__main__':
    for w in weeks:
        o=w['op'].get('other',0);print(w['w'],'commits',sum(w['c'].values()),w['c'],'| opened',sum(w['op'].values()),'other',o,'mg%',round(100*w['mg'].get('other',0)/max(o,1)),'48h%',round(100*w['m48'].get('other',0)/max(1,w['el'].get('other',0))),'iss',w['iss'],'auth',w['auth'],'new',w['new'],'fix%',round(100*w['ty'].get('fix',0)/max(1,sum(w['ty'].values()))),'feat%',round(100*w['ty'].get('feat',0)/max(1,sum(w['ty'].values()))))
    json.dump(dict(weeks=weeks,people=ppl),open('people.json','w'))
