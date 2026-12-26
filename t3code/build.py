import json,collections,subprocess,sys,io,contextlib
with contextlib.redirect_stdout(io.StringIO()):
    from people import *
import snap;from snap import kind
OUT=sys.argv[1]
rel=json.load(open('rel.json'));daily=json.load(open('daily.json'));EM=json.load(open('em.json'))
byh={c['h']:c for c in C};seen=set();prev=None;dup={};dn={}
for l in open('dup.jsonl'):
    d=json.loads(l);dup[d['v']]=round(d['pct'],3)
for l in open('dup_nn.jsonl'):
    d=json.loads(l);dn[d['v']]=round(d['pct'],3)
SF={'server':'server','web':'web','packages':'shared','mobile':'mobile','mobile-nitro':'mobile','desktop':'desktop','desktop-native':'desktop'}
rs=[];last=None
for r in rel:
    o=dict(v=r['v'],d=r['npm'],gap=round((P(r['npm'].replace('Z','+00:00'))-last)/86400,2) if last else None);last=P(r['npm'].replace('Z','+00:00'))
    if 'sha' in r:
        L=subprocess.run(['git','-C',snap.R,'rev-list','--no-merges',(prev+'..' if prev else '')+r['sha']],capture_output=True,text=True).stdout.split();prev=r['sha']
        cs=[byh[h] for h in L if h in byh];ps={person(c['an'],c['ae']) for c in cs if group(person(c['an'],c['ae']))!='bot'}
        s=collections.Counter()
        for k,v in r['surf'].items():s[SF.get(k,'rest')]+=v.get('prod',0)
        o.update(n=len(cs),g=dict(collections.Counter(group(person(c['an'],c['ae'])) for c in cs)),ppl=len(ps),new=len(ps-seen),prod=r['q']['prod']['code'],test=r['q']['test']['code'],tst=r['q']['test']['tst'],s=dict(s),lang=r['lang'],dup=dup.get(r['v']),dupn=dn.get(r['v'],dup.get(r['v'])),docs=r['docs'][1],nitro=r['surf'].get('mobile-nitro',{}).get('prod',0),big=r['q']['prod']['big1000']);seen|=ps
    rs.append(o)
dd=[]
for x in daily:
    p,t=x['prod'],x['test'];k=p.get('js',1)/1000
    dd.append([x['d'],p['code'],t.get('code',0),t.get('tst',0),round(100*p['jscm']/(p['js']+p['jscm']),2),round(p.get('memo',0)/k,3),round(p.get('eff',0)/k,3),EM.get(x['d'],0),round(p.get('any',0)/k,3),round(100*p.get('bigcode',0)/p['code'],1),round(p.get('f100',0)/k,3),round(p.get('cx30',0)/k,3),round(p.get('nn',0)/k,3),round(t.get('mock',0)/max(1,t.get('js',1))*1000,2)])
own=None
try:
    B=[json.loads(l) for l in open('blame.jsonl')];own=dict(prod=collections.Counter(),test=collections.Counter());age=collections.Counter()
    allc=byh
    for b in B:
        k=kind(b['p'])
        for h,n in b['c'].items():
            c=allc.get(h)
            if not c:own[k]['unk']+=n;continue
            own[k][group(person(c['an'],c['ae']))]+=n
            if k=='prod':age[c['ci'][:7]]+=n
    own=dict(prod=dict(own['prod']),test=dict(own['test']),files=len(B),age=dict(sorted(age.items())))
except FileNotFoundError:pass
hours=collections.defaultdict(list)
f=sorted(C,key=lambda c:P(c['ci']));f100=collections.Counter(name[person(c['an'],c['ae'])] for c in f[:100])
people=[r for r in cnt if group(r)!='bot']
tot=dict(commits=len(C),prs=sum(1 for x in R),merged=sum(1 for x in R if x['m']),people=len(people),once=sum(cnt[r]==1 for r in people),issues=len(non),first100=dict(f100),groups=dict(collections.Counter(group(person(c['an'],c['ae'])) for c in C)),gp=dict(collections.Counter(group(r) for r in people)))
top=[t[:4] for t in rel[-1]['topfn']]
json.dump(dict(end='2026-12-26T01:34Z',tot=tot,rel=rs,cols='d prod test tst cm memo eff em any big f100 cx30 nn mock'.split(),daily=dd,weeks=weeks,people=ppl,own=own,top=top),open(OUT,'w'),separators=(',',':'))
print(tot,own,rs[-1],top,sep='\n')
