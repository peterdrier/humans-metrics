"""What the commit messages on pull request branches say: which AI models are credited, and whether a team
member committed on an outsider's branch. -> prmsg.json"""
import os,subprocess
from look import *
H=os.environ['T3_HOME']
def sh(*a,**k):return subprocess.run(a,capture_output=True,check=True,**k).stdout
main=set(sh('git','-C',H+'/t3code','rev-list','HEAD').decode().split())
heads={int(a):b for a,b in(l.split() for l in open(H+'/prheads.txt')) if a.isdigit()}
ids=[l.split('|',1)[0] for l in open(H+'/allcommits.txt',errors='replace')];ids=[h for h in ids if h not in main]
raw=sh('git','-C',H+'/prs','cat-file','--batch',input='\n'.join(ids).encode());G={};i=0
gc={};
def grp(n,e):
    if(n,e) not in gc:gc[n,e]=group(person(n,e))
    return gc[n,e]
def fam(x):
    x=x.lower()
    if 'anthropic' in x or re.search(r'\bclaude\b',x):return 'claude'
    if 'openai' in x or 'codex' in x or re.search(r'\bgpt',x):return 'openai'
    if re.search(r'google|gemini|x\.ai|grok|cursor|copilot|devin|factory|commandcode|opencode|ampcode|kiro|jules|aider|windsurf|amazon q',x):return 'otherai'
CO=re.compile(r'^co-authored-by:\s*(.+)$',re.M|re.I)
while i<len(raw):
    e=raw.index(b'\n',i);p=raw[i:e].split();i=e+1
    if p[1]==b'missing':continue
    n=int(p[2]);b=raw[i:i+n].decode('utf8','replace');i+=n+1
    head,_,msg=b.partition('\n\n');a=re.search(r'^author (.*) <(.*)> \d+ ',head,re.M)
    G[p[0].decode()]=(re.findall(r'^parent (\w+)',head,re.M),a[1],a[2],{fam(x) for x in CO.findall(msg)}|({fam(a[1]+' <'+a[2]+'>')} if a[2].lower().endswith(('anthropic.com','openai.com','cursor.com')) else set()))
del raw
S={}
for c in C:
    if c['pr']:S.setdefault(c['pr'],c)
out={}
PR={x['n']:x for x in json.load(open('prs.json'))}
for n,r in PR.items():
    if n not in heads:continue
    u=[];st=[heads[n]];seen=set()
    while st and len(u)<400:
        x=st.pop()
        if x in seen or x not in G:continue
        seen.add(x);u.append(G[x]);st+=G[x][0]
    if len(u)>=400:continue
    cs=[c for c in u if len(c[0])<2]
    if not cs:continue
    out[n]=dict(n=n,g=r['g'],o=r.get('open'),m=r.get('m'),b=sorted(set().union(*(c[3] for c in cs))-{None}),t=any(grp(c[1],c[2]) in('theo','team') for c in cs))
    if r.get('m') and n in S:out[n]['s']=sorted({fam(x) for x in S[n]['co']}-{None})
json.dump(list(out.values()),open('prmsg.json','w'))
t=[x for x in out.values() if x['g']!='bot'];print(len(t),'pull requests',sum(bool(x['b']) for x in t),'credit a model')
