"""Exact Claude token counts for every T3 Code file version that shipped in a full release. Nothing is estimated.

Runs in Actions (.github/workflows/t3code-tokens.yml), where the counting key works. Counts go to tokens.txt,
one "<count> <first 16 of the git blob id>" per line, so a file version is only ever counted once.
Every version of AGENTS.md and CLAUDE.md, and the internal docs of each release, are counted too.
"""
import concurrent.futures as cf,json,os,subprocess,sys,time,urllib.error,urllib.request
from snap import CODE,R,g,kind,skip,tags,vers
MODEL='claude-opus-5-5'   # the model Humans is counted with, so the two compare
OUT=os.path.join(os.path.dirname(os.path.abspath(__file__)),'tokens.txt');KEY=os.environ.get('ANTHROPIC_API_KEY')
def wanted():
    w={}
    for v in vers:
        if 'v'+v not in tags:continue
        for l in g('-c','core.quotepath=off','ls-tree','-r','v'+v).splitlines():
            m,p=l.split('\t',1);mode,ty,h=m.split()
            if ty!='blob' or mode=='120000':continue
            if p.startswith('docs/internals/') and p.endswith('.md') or not skip(p) and p.rsplit('.',1)[-1].lower() in CODE and kind(p) in('prod','test'):w[h]=1
    for f in('AGENTS.md','CLAUDE.md'):
        for l in g('log','--first-parent','--format=','--raw','--no-abbrev','HEAD','--',f).splitlines():
            q=l.split()
            if len(q)>4 and q[1]=='100644':w[q[3]]=1
    return list(w)
def api(text):
    body=json.dumps({'model':MODEL,'messages':[{'role':'user','content':text}]}).encode()
    for a in range(10):
        try:
            q=urllib.request.Request('https://api.anthropic.com/v1/messages/count_tokens',data=body,headers={'x-api-key':KEY,'anthropic-version':'2023-06-01','content-type':'application/json'})
            with urllib.request.urlopen(q,timeout=120) as r:return json.load(r)['input_tokens']
        except urllib.error.HTTPError as e:
            if e.code not in(429,500,502,503,529):raise RuntimeError(f'HTTP {e.code} {e.read()[:200]!r}')
            time.sleep(float(e.headers.get('retry-after') or min(60,2**a)))
        except (urllib.error.URLError,TimeoutError,ConnectionError):time.sleep(min(60,2**a))
    raise RuntimeError('gave up')
def main():
    have=set()
    if os.path.exists(OUT):have={l.split()[1] for l in open(OUT)}
    todo=[h for h in wanted() if h[:16] not in have];print(len(have),'counted,',len(todo),'to do',flush=True)
    if '--list' in sys.argv or not todo:return
    if not KEY:sys.exit('no key: not counting, and not guessing')
    frame=api('x')-1;t0=time.time();bad=0   # the request's own framing, taken off every count
    p=subprocess.Popen(['git','-C',R,'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def read(h):
        p.stdin.write((h+'\n').encode());p.stdin.flush();n=int(p.stdout.readline().split()[2]);b=p.stdout.read(n);p.stdout.read(1);return b.decode('utf-8','replace')
    def one(h,t):return h,0 if not t.strip() else sum(api(t[i:i+600000])-frame for i in range(0,len(t),600000))
    with open(OUT,'a') as o,cf.ThreadPoolExecutor(40) as ex:
        for i in range(0,len(todo),2000):
            for f in cf.as_completed([ex.submit(one,h,read(h)) for h in todo[i:i+2000]]):
                try:h,n=f.result();o.write(f'{n} {h[:16]}\n')
                except Exception as e:
                    bad+=1
                    if bad<4:print('failed',e,flush=True)
                    if bad>200:sys.exit('too many failures')
            o.flush();print(min(i+2000,len(todo)),f'{time.time()-t0:.0f}s',flush=True)
    if bad:sys.exit(f'{bad} files not counted; run again')
if __name__=='__main__':main()
