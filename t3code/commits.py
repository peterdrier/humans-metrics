import os
# every commit on main: sha, dates, author, subject + numstat by surface/kind (merges skipped)
import subprocess,json,re,sys
sys.path.insert(0,'.')
from snap import surface,kind,skip,CODE,DOC
R=os.environ['T3_HOME']+'/t3code'
p=subprocess.Popen(['git','-C',R,'-c','core.quotepath=off','-c','diff.renameLimit=20000','log','HEAD','--no-merges','-M','--numstat','--format=\x01%H\x02%cI\x02%aI\x02%an\x02%ae\x02%cn\x02%s\x02%(trailers:key=Co-authored-by,valueonly,separator=%x03)','--','.',':!.repos',':!patches',':!assets',':!pnpm-lock.yaml'],stdout=subprocess.PIPE,text=True,errors='replace')
out=open('commits.jsonl','w');cur=None;n=0
def flush():
    global n
    if cur: out.write(json.dumps(cur)+'\n');n+=1
for l in p.stdout:
    l=l.rstrip('\n')
    if l.startswith('\x01'):
        flush();h,ci,ai,an,ae,cn,s,co=l[1:].split('\x02');m=re.search(r'\(#(\d+)\)\s*$',s)
        cur=dict(h=h,ci=ci,ai=ai,an=an,ae=ae,cn=cn,s=s,co=co.split('\x03') if co else [],pr=int(m[1]) if m else None,d={})
    elif l:
        a,d,f=l.split('\t',2)
        if a=='-':continue
        f=re.sub(r'\{[^{}]* => ([^{}]*)\}',r'\1',f).replace('//','/');f=f.split(' => ')[-1]
        e=f.rsplit('.',1)[-1].lower() if '.' in f.rsplit('/',1)[-1] else ''
        k='docs' if e in DOC else (surface(f)+'|'+kind(f) if e in CODE else 'other')
        x=cur['d'].setdefault(k,[0,0]);x[0]+=int(a);x[1]+=int(d)
flush();print(n)
