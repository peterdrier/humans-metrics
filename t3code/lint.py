"""Lint scoreboard: runs T3 Code's own rules, as of the latest release, over every tagged release and the commits around each rule.
-> lint/rules.json and lint/out/<commit>.json. Finished commits are skipped; delete out/ when the rules have changed."""
import json,os,subprocess,sys,tempfile
from concurrent.futures import ThreadPoolExecutor
H=os.environ['T3_HOME'];HERE=os.path.dirname(os.path.abspath(__file__));L=H+'/lint'
def g(*a):return subprocess.run(['git','-C',H+'/t3code',*a],capture_output=True,text=True,check=True).stdout.strip()
def tree(c,to,*pats):
    a=subprocess.Popen(['git','-C',H+'/t3code','archive',c],stdout=subprocess.PIPE)
    subprocess.run(['tar','x','-C',to,'--wildcards','--exclude=.repos/*',*pats],stdin=a.stdout,stderr=subprocess.DEVNULL);a.wait()
def lint(c):
    o=f'{L}/out/{c}.json'
    if os.path.exists(o):return
    with tempfile.TemporaryDirectory(dir=L) as d:
        tree(c,d,'*.ts','*.tsx','*.mts','*.cts','*.js','*.mjs','*.jsx','*.cjs')
        with open(L+'/cfg.json') as a,open(d+'/.oxlintrc.json','w') as b:b.write(a.read())
        r=subprocess.run([L+'/node_modules/.bin/oxlint','-c','.oxlintrc.json','--threads=2','-f','json','.'],cwd=d,capture_output=True,text=True).stdout
    json.loads(r)                                  # a broken run stops here instead of counting as zero
    open(o+'.tmp','w').write(r);os.rename(o+'.tmp',o)
rel=[r['sha'] for r in json.load(open(H+'/work/rel.json')) if 'sha' in r];last=rel[-1]
os.makedirs(L+'/out',exist_ok=True)
if not os.path.exists(L+'/plugin'):
    with tempfile.TemporaryDirectory(dir=L) as d:tree(last,d,'oxlint-plugin-t3code/*');os.rename(d+'/oxlint-plugin-t3code',L+'/plugin')
open(L+'/vite.config.ts','w').write(g('show',last+':vite.config.ts'))
subprocess.run(['node',HERE+'/lint.js',L+'/vite.config.ts',L+'/plugin/index.ts',L+'/cfg.json'],check=True)
now={f[:-3] for f in os.listdir(L+'/plugin/rules')};best={}
for l in g('log','--diff-filter=A','--format=@%H|%cs|%an|%s','--name-only',last,'--','oxlint-plugin-t3code/rules').split('\n'):
    if l.startswith('@'):h=l[1:].split('|',3)
    elif l.endswith('.ts') and not l.endswith('.test.ts') and l.split('/')[-1][:-3] in now:
        best[l.split('/')[-1][:-3]]=dict(rule=l.split('/')[-1][:-3],sha=h[0],date=h[1],by=h[2],title=h[3],before=g('rev-parse',h[0]+'^'))
R=sorted(best.values(),key=lambda r:r['date']);json.dump(R,open(L+'/rules.json','w'),indent=1)
todo=list(dict.fromkeys(rel+[r[k] for r in R for k in('before','sha')]))
with ThreadPoolExecutor(int(os.environ.get('N',2))) as p:list(p.map(lint,todo))
print(len(R),'rules',len(todo),'trees')
