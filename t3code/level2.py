"""Second level figures for the page: lint scoreboard, module token sizes, file sizes, pull request branches. -> more.json"""
import collections,datetime as D,glob,json,math,os,sys
from snap import CODE,g,kind,skip
from modules import module
HERE=os.path.dirname(os.path.abspath(__file__));H=os.environ['T3_HOME'];OUT=sys.argv[1]
lines=lambda f:[json.loads(l) for l in open(f)]
S=[r for r in json.load(open('snaps.json')) if 'files' in r];V=[r['v'] for r in S]
A={o['h']:o for o in lines('an.jsonl')};OWN={o['h']:o for o in lines('own.jsonl')}
T={b:int(a) for a,b in(l.split() for l in open(HERE+'/tokens.txt'))}   # exact counts only; a missing one stops the run
code=lambda p:not skip(p) and p.rsplit('.',1)[-1].lower() in CODE and kind(p) in('prod','test')
def pct(v,p):i=p*(len(v)-1);a=int(i);return v[a]+(v[min(a+1,len(v)-1)]-v[a])*(i-a)
size=[];mods=[];own=[];hist={};inside=[];docs=[]
for r in S:
    f=[(s,p) for s,p in r['files'] if code(p)];prod=[(s,p) for s,p in f if kind(p)=='prod']
    v=sorted(A[s]['nb'] for s,_ in prod if A[s]['nb']);b=[0]*16
    for x in v:b[int(math.log2(x))]+=1
    size.append([round(pct(v,q)) for q in(.1,.25,.5,.75,.9,.95)]);hist[r['v']]=[round(100*x/len(v),2) for x in b]
    lg=[math.log(x) for x in v];mu=sum(lg)/len(lg);sd=math.sqrt(sum((x-mu)**2 for x in lg)/len(lg))
    inside.append([len(v),round(sum(v)/len(v)),round(math.exp(sd),2),round(100*sum(mu-sd<=x<=mu+sd for x in lg)/len(lg)),round(math.exp(mu-sd)),round(math.exp(mu+sd)),round(math.sqrt(sum((x-sum(v)/len(v))**2 for x in v)/len(v)))])
    M=collections.defaultdict(lambda:[0,0])
    for s,p in f:M[module(p)][kind(p)=='test']+=T[s[:16]]
    mods.append(M)
    js=[(OWN[s],A[s],p) for s,p in prod if s in OWN];own.append(round(1000*sum(o['n'] for o,_,_ in js)/sum(a['nb']-a['cm'] for _,a,_ in js),3))
    docs.append(sum(T[l.split()[2][:16]] for l in g('ls-tree','-r',r['sha'],'docs/internals/').splitlines() if l.endswith('.md')))
last=S[-1];lp={p:s for s,p in last['files'] if code(p) and kind(p)=='prod'}
top=[[A[s]['nb'],p,*OWN[s]['best'],T[s[:16]]] for p,s in sorted(lp.items(),key=lambda x:-A[x[1]]['nb'])[:5]]
L=mods[-1];names=sorted(L,key=lambda m:-L[m][0])
ag=[]
for l in g('log','--first-parent','--reverse','--format=@%cI','--raw','--no-abbrev','HEAD','--','AGENTS.md').splitlines():
    if l.startswith('@'):t=l[1:]
    elif l.startswith(':') and l.split()[1]=='100644' and l.split()[3][:16] in T:ag.append([t,T[l.split()[3][:16]]])
band=[[sum(m[0] for m in M.values() if lo<=m[0]<hi) for lo,hi in((0,5e4),(5e4,2e5),(2e5,1e6),(1e6,1e12))] for M in mods]
O=dict(v=V,d=[r['npm'] for r in S],size=size,hist={k:hist[k] for k in(V[0],V[-1])},spread=inside,own=own,top=top,
 tok=dict(prod=[sum(m[0] for m in M.values()) for M in mods],test=[sum(m[1] for m in M.values()) for M in mods],n=[sum(m[0]>0 for m in M.values()) for M in mods],band=band,
  under100=[round(100*sum(m[0] for m in M.values() if m[0]<1e5)/sum(m[0] for m in M.values()),1) for M in mods],n100=[sum(0<m[0]<1e5 for m in M.values()) for M in mods],
  mods=[[m,*L[m],[M[m][0] if m in M else 0 for M in mods]] for m in names[:20]],over=[sum(m[0]>2e5 for m in M.values()) for M in mods],
  files200=[[p,T[s[:16]]] for p,s in sorted(lp.items(),key=lambda x:-T[x[1][:16]]) if T[s[:16]]>1e5][:12]),agents=ag,docs=docs,
 walls=[{**r['look'],'strict':r['strict']} for r in json.load(open('modules.json'))])
# pull requests
wk=lambda t:(lambda d:(d-D.timedelta(days=d.weekday())).isoformat())(D.datetime.fromtimestamp(t,D.timezone.utc).date())
P=[p for p in json.load(open('prmsg.json')) if p['g']!='bot' and p.get('o')];W=collections.defaultdict(collections.Counter)
for p in P:
    w=W[wk(p['o'])];w['open']+=1;w['any']+=bool(p['b'])
    for f in p['b']:w[f]+=1
    if p['m']:
        w=W[wk(p['m'])];w['m']+=1;w['mb']+=bool(p['b']);w['ms']+=bool(p.get('s'));w['gone']+=bool(p['b']) and not p.get('s')
        if p['g'] in('regular','other'):w['out']+=1;w['hand']+=p['t']
O['prs']=[dict(w=k,**v) for k,v in sorted(W.items())];O['credit']=dict(prs=len(P),any=sum(bool(p['b']) for p in P))
# lint
if os.path.exists('../lint/rules.json'):
    N={}
    for f in glob.glob('../lint/out/*.json'):
        c=collections.Counter(x['code'][7:-1] for x in json.load(open(f))['diagnostics'] if x.get('code','').startswith('t3code('));N[os.path.basename(f)[:-5]]=c
    import re,subprocess
    ex=collections.Counter(re.findall(r'oxlint-disable[^\n]*?t3code/([a-z-]+)',subprocess.run(['git','-C',H+'/t3code','grep','-h','oxlint-disable',last['sha'],'--','*.ts','*.tsx',':!.repos'],capture_output=True,text=True).stdout))
    O['rules']=[dict(r=x['rule'],d=x['date'],by=x['by'],pr=int((re.search(r'\(#(\d+)\)',x['title']) or [0,0])[1]),b=N[x['before']][x['rule']],a=N[x['sha']][x['rule']],n=N[last['sha']][x['rule']],ex=ex[x['rule']],s=[N[r['sha']][x['rule']] for r in S]) for x in json.load(open('../lint/rules.json'))]
json.dump(O,open(OUT,'w'),separators=(',',':'));print(os.path.getsize(OUT))
