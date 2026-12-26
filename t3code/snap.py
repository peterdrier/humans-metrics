import os
import subprocess,json,re,collections
R=os.environ['T3_HOME']+'/t3code'
def g(*a): return subprocess.run(['git','-C',R,*a],capture_output=True,text=True,check=True).stdout
npm=json.load(open(os.environ['T3_HOME']+'/npm-t3.json'))
vers=[v for v in npm['time'] if re.fullmatch(r'\d+\.\d+\.\d+',v) and v!='0.0.1']
vers.sort(key=lambda v:tuple(map(int,v.split('.'))))
tags=set(g('tag').split())
CODE={'ts','tsx','mts','cts','js','jsx','mjs','cjs','swift','kt','kts','java','m','mm','c','h','cc','cpp','hpp','rs','zig','css','html','astro','vue','svelte','sh','ps1','py','sql','qml','rb','gradle','cmd','nsh'}
DOC={'md','mdx'}
def skip(p):
    return p.startswith('docs/') or p.startswith('.docs/') or p.startswith('.plans/') or p.startswith('.repos/') or p.startswith('patches/') or p.startswith('assets/')
GEN=re.compile(r'(\.generated\.|/_?generated/|\.gen\.ts|\.graphql\.ts$|/schema/|/[Vv]endor/|generated-uniwind|third-party|ghostty-vt/(include|vendor)|\.min\.)')
TR=re.compile(r'/i18n/')
TEST=re.compile(r'(\.(test|spec|story|browser|integration|e2e|test-d)\.|/__tests__/|/tests?/|^apps/server/(benchmarks|replays|stories|testkit|integration|test)/|/testing/|/fixtures?/|/__fixtures__/|^packages/[a-z-]*testing/|^scripts/scenarios/|\.testkit\.|testUtils|test-utils|/__mocks__/)')
def surface(p):
    q=p.split('/')
    if q[0]=='apps' and len(q)>2:
        return {'web':'web','desktop':'desktop','mobile':'mobile','mobile-nitro':'mobile-nitro','server':'server','marketing':'site','docs':'site'}.get(q[1],'other')
    if q[0]=='packages': return 'packages'
    if q[0]=='infra': return 'cloud'
    if q[0]=='native': return 'desktop-native'
    return 'tooling'
def kind(p):
    if GEN.search(p): return 'generated'
    if TEST.search(p): return 'test'
    if TR.search(p): return 'i18n'
    return 'prod'
if __name__=='__main__' and os.sys.argv[1:]==['own']:   # production JavaScript and TypeScript in any release, for own.js
    o={s:p.rsplit('.',1)[-1].lower() for r in json.load(open('snaps.json')) for s,p in r.get('files',[]) if not skip(p) and kind(p)=='prod' and p.endswith(('.ts','.tsx','.mts','.cts','.js','.jsx','.mjs','.cjs'))}
    json.dump(list(o.items()),open('own.todo.json','w'))
elif __name__=='__main__':
    snaps=[];blobs={}
    for v in vers:
        t='v'+v
        r={'v':v,'npm':npm['time'][v]}
        if t in tags:
            r['sha'],r['ci']=g('log','-1','--format=%H %cI',t).split()
            fs=[];vend=0
            for l in g('-c','core.quotepath=off','ls-tree','-r','-l',t).splitlines():
                m,p=l.split('\t',1);_,ty,sha,sz=m.split()
                if ty!='blob':continue
                if p.startswith('.repos/'): vend+=1
                if skip(p) or m.startswith('120000'):continue
                e=p.rsplit('.',1)[-1].lower() if '.' in p.rsplit('/',1)[-1] else ''
                if e in CODE or e in DOC:
                    fs.append((sha,p));blobs.setdefault(sha,e)
            r['files']=fs;r['vend']=vend
        snaps.append(r)
    json.dump(snaps,open('snaps.json','w'));json.dump(blobs,open('blobs.json','w'))
    print(len(vers),sum('sha' in s for s in snaps),len(blobs),collections.Counter(blobs.values()).most_common(40))
    last=snaps[-1]['files'];print(len(last),collections.Counter((surface(p),kind(p)) for s,p in last))
