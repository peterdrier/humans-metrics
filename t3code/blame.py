import json,subprocess,sys,collections,time
from concurrent.futures import ThreadPoolExecutor
from snap import kind,surface,R,CODE
s=[x for x in json.load(open('snaps.json')) if 'sha' in x][-1]
fs=[p for h,p in s['files'] if kind(p) in('prod','test') and p.rsplit('.',1)[-1] in CODE]
try: done={json.loads(l)['p'] for l in open('blame.jsonl')}
except FileNotFoundError: done=set()
out=open('blame.jsonl','a')
def b(p):
    if p in done:return
    r=subprocess.run(['git','-C',R,'blame','-w','--line-porcelain',s['sha'],'--',p],capture_output=True).stdout.decode('utf8','replace')
    c=collections.Counter();h=None
    for l in r.split('\n'):
        if l.startswith('\t'):
            if l.strip():c[h]+=1
        elif len(l)>41 and l[40]==' ' and l[:40].isalnum():h=l[:40]
    out.write(json.dumps(dict(p=p,c=c))+'\n');out.flush()
with ThreadPoolExecutor(3) as ex:list(ex.map(b,fs))
print('done',len(fs))
