"""How T3 Code is divided, and how firm the walls are, for every full release.

A module is a workspace package (packages/x, infra/x, scripts) or, inside an app,
the first folder under src (one level deeper for components/ and features/).
Writes work/modules.json: per release, files per module and the imports between them.
"""
import json,os,re,subprocess,collections,posixpath
from snap import skip,kind
H=os.environ['T3_HOME'];R=H+'/t3code'
JS=re.compile(r'\.(ts|tsx|mts|cts|js|jsx|mjs|cjs)$')
SPEC=re.compile(r'''(?:^|[\s;}])(?:import|export)\b[^'"`;]*?\bfrom\s*["']([^"']+)["']|(?:^|[\s;}])import\s*["']([^"']+)["']|\bimport\(\s*["']([^"']+)["']''')
def module(p):
    q=p.split('/')
    if q[0]=='apps' and len(q)>2:
        a=q[1]
        if len(q)>3 and q[2]=='src':
            if len(q)==4: return f'{a}/(top level)'
            if q[3] in('components','features'): return f'{a}/{q[3]}/{q[4]}' if len(q)>5 else f'{a}/{q[3]}/(loose)'
            return f'{a}/{q[3]}'
        if len(q)>4 and q[2]=='Modules': return f'{a}/Modules'
        return f'{a}/(outside src)'
    if q[0] in('packages','infra') and len(q)>2: return q[0]+'/'+q[1]
    return q[0] if len(q)>1 else '(root)'
def typeonly(t):
    t=t.strip(' \n\r\t;}')
    if re.match(r'(import|export)\s+type\b(?!\s+from\b)',t): return True
    b=re.match(r'(?:import|export)\s*\{([^}]*)\}\s*from',t)
    return bool(b) and all(q.strip().startswith('type ') for q in b[1].split(',') if q.strip()) and bool(b[1].strip())
def scc(nodes,edges):
    import sys;sys.setrecursionlimit(10000)
    idx={};low={};st=[];on=set();out=[]
    def go(v):
        idx[v]=low[v]=len(idx);st.append(v);on.add(v)
        for w in edges.get(v,()):
            if w not in idx: go(w);low[v]=min(low[v],low[w])
            elif w in on: low[v]=min(low[v],idx[w])
        if low[v]==idx[v]:
            c=[]
            while True:
                w=st.pop();on.discard(w);c.append(w)
                if w==v: break
            out.append(c)
    for v in nodes:
        if v not in idx: go(v)
    return out
if __name__=='__main__':
    snaps=[r for r in json.load(open(H+"/work/snaps.json")) if "files" in r]
    need={s for r in snaps for s,p in r['files'] if JS.search(p) and not skip(p) and kind(p)=='prod'}
    cache=H+'/work/imports.json';C=json.load(open(cache)) if os.path.exists(cache) else {}
    todo=sorted(need-C.keys())
    if todo:
        pr=subprocess.Popen(['git','-C',R,'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        import threading
        threading.Thread(target=lambda:(pr.stdin.write(('\n'.join(todo)+'\n').encode()),pr.stdin.close()),daemon=True).start()
        for s in todo:
            n=int(pr.stdout.readline().split()[2]);t=pr.stdout.read(n+1)[:n].decode('utf8','replace')
            d={}
            for m in SPEC.finditer(t):
                x=m[1] or m[2] or m[3];d[x]=d.get(x,True) and typeonly(m[0]) # type-only imports vanish when compiled
            C[s]=[[x,int(v)] for x,v in sorted(d.items())]
        json.dump(C,open(cache,'w'))
    out=[]
    for r in snaps:
        fs={p:s for s,p in r['files'] if not skip(p)}
        js={p:s for p,s in fs.items() if JS.search(p) and kind(p)=='prod'}
        stem={re.sub(r'(/index)?\.[a-z]+$','',p):p for p in js}
        def hit(b):
            b=posixpath.normpath(b)
            return b if b in js else stem.get(b) or stem.get(JS.sub('',b))
        E=collections.Counter();T=collections.Counter()
        for p,s in js.items():
            m=module(p);app='/'.join(p.split('/')[:2])
            for x,ty in C[s]:
                if x.startswith('.'): t=hit(posixpath.join(posixpath.dirname(p),x))
                elif x.startswith('~/'): t=hit(f'{app}/src/{x[2:]}')
                elif x.startswith('@t3tools/'): t='packages/'+x.split('/')[1]+'/x'
                else: continue
                if t and module(t)!=m: E[m,module(t)]+=1;T[m,module(t)]+=ty
        n=collections.Counter(module(p) for p in js)
        out.append(dict(v=r['v'],files=n,edges=[[a,b,c,T[a,b]] for (a,b),c in E.items()]))
    def look(r,pre,loose=True):
        N={m for m in r['files'] if m.startswith(pre) and (loose or '(' not in m)};e=collections.defaultdict(set)
        for a,b,c,t in r['edges']:
            if a in N and b in N and c>t: e[a].add(b)   # at least one import that exists at run time
        return [len(N),sum(map(len,e.values())),max(map(len,scc(sorted(N),e)),default=0)]
    for r in out: r['look']={a:look(r,a+'/') for a in('packages','server','web','mobile')};r['strict']={a:look(r,a+'/',False) for a in('server','web','mobile')}
    json.dump(out,open(H+'/work/modules.json','w'))
    for r in out[::8]+[out[-1]]: print(r['v'],r['look'],r['strict'])
