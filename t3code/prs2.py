import os
import sys
from prs import *
main=set();G={}
for l in open(os.environ['T3_HOME']+'/allcommits.txt',errors='replace'):
    h,p,ci,ai,e,n=l.rstrip('\n').split('|',5);G[h]=(p.split(),ci,ai,e,n)
import subprocess
main=set(subprocess.run(['git','-C',os.environ['T3_HOME']+'/t3code','rev-list','HEAD'],capture_output=True,text=True).stdout.split())
heads={}
for l in open(os.environ['T3_HOME']+'/prheads.txt'):
    r,h=l.split();k=r.split('/')[-1]
    if k.isdigit(): heads[int(k)]=h
merged={}
for c in C:
    if c['pr']: merged.setdefault(c['pr'],c)
print('heads',len(heads),'merged by number',len(merged),'merged w/o ref',len([m for m in merged if m not in heads]))
# opening time upper bound: min merge time over numbers >= n
mx=max(heads);ub=[None]*(mx+2);cur=float('inf')
for n in range(mx,0,-1):
    if n in merged: cur=min(cur,P(merged[n]['ci']))
    ub[n]=cur
def uniq(h,lim=400):
    out=[];st=[h];seen=set()
    while st and len(out)<lim:
        x=st.pop()
        if x in seen or x in main or x not in G:continue
        seen.add(x);out.append(x);st+=G[x][0]
    return out
first={}
for n,h in heads.items():
    u=[x for x in uniq(h) if len(G[x][0])<2]
    if u: first[n]=(G[u[-1]][3].lower(),G[u[-1]][4])
def learn(ns):
    V=collections.defaultdict(collections.Counter)
    for n in ns:
        if n in merged and n in first: V[first[n][0]][person(merged[n]['an'],merged[n]['ae'])]+=1
    return {e:v.most_common(1)[0][0] for e,v in V.items()}
def who(n,al):
    if n not in first:return None
    e,nm=first[n];return al.get(e) or person(nm,e)
al=learn([n for n in heads if n%2]);t=[n for n in first if n in merged and n%2==0]
ok=sum(group(who(n,al))==group(person(merged[n]['an'],merged[n]['ae'])) for n in t);print('held-out group accuracy',ok,len(t),round(ok/len(t),4))
al=learn(heads)
rows=[]
for n in sorted(heads):
    m=merged.get(n);w=person(m['an'],m['ae']) if m else who(n,al)
    rows.append(dict(n=n,open=ub[n] if ub[n]<9e18 else None,m=P(m['ci']) if m else None,g=group(w,first[n][1] if n in first else '') if w else 'unknown',w=w,s=m['s'] if m else None))
W=collections.defaultdict(collections.Counter);O=collections.defaultdict(lambda:collections.defaultdict(set))
for r in rows:
    if not r['open']:continue
    k=D.datetime.fromtimestamp(r['open'],D.timezone.utc).strftime('%Y-%m');W[k]['open_'+r['g']]+=1;O[k][r['g']].add(r['w'])
    if r['m']:W[k]['merged_'+r['g']]+=1
for k in sorted(W):
    w=W[k];print(k,{g:(w['open_'+g],round(100*w['merged_'+g]/max(1,w['open_'+g]))) for g in('theo','team','regular','other','bot','unknown')},'other openers',len(O[k]['other']))
import statistics as st
for g in('theo','team','regular','other'):
    for k in('2026-03','2026-08','2026-10','2026-12'):
        x=[(r['m']-r['open'])/3600 for r in rows if r['m'] and r['open'] and r['g']==g and D.datetime.fromtimestamp(r['open'],D.timezone.utc).strftime('%Y-%m')==k]
        if x:print(g,k,'median h',round(st.median(x),2),'p90',round(sorted(x)[int(.9*len(x))],1),len(x))
# tightness of inferred opening time
us=sorted(set(x for x in ub[1:mx+1] if x and x<9e18));gaps=[b-a for a,b in zip(us,us[1:])];print('gap median min',st.median(gaps)/60,'p95 h',sorted(gaps)[int(.95*len(gaps))]/3600)
for k in('2026-03','2026-05','2026-08','2026-10','2026-12'):
    z=[b-a for a,b in zip(us,us[1:]) if D.datetime.fromtimestamp(a,D.timezone.utc).strftime('%Y-%m')==k];print(k,'p50 h',st.median(z)/3600,'p95',sorted(z)[int(.95*len(z))]/3600)
json.dump(rows,open('prs.json','w'));json.dump([n for n in range(1,mx+1) if n not in heads],open('nonpr.json','w'));json.dump(ub[:mx+1],open('ub.json','w'))
