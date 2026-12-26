# duplicated lines in production TS/TSX at a release, via jscpd
import json,subprocess,os,shutil,sys
from concurrent.futures import ThreadPoolExecutor
from snap import kind,R
S=[s for s in json.load(open('snaps.json')) if 'sha' in s];J='node_modules/.bin/jscpd'
NN='--without-nitro' in sys.argv;want=[a for a in sys.argv[1:] if a[0]!='-']
def run(s):
    d=os.path.abspath(f'dup/{s["v"]}');shutil.rmtree(d,ignore_errors=True);os.makedirs(d+'/src')
    fs=[(h,p) for h,p in s['files'] if kind(p)=='prod' and not(NN and p.startswith('apps/mobile-nitro/')) and p.endswith(('.ts','.tsx'))]
    c=subprocess.Popen(['git','-C',R,'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    for h,p in fs:
        c.stdin.write((h+'\n').encode());c.stdin.flush();z=int(c.stdout.readline().split()[2]);b=c.stdout.read(z);c.stdout.read(1)
        f=d+'/src/'+p;os.makedirs(os.path.dirname(f),exist_ok=True);open(f,'wb').write(b)
    c.stdin.close()
    q=subprocess.run([J,d+'/src','--min-tokens','70','--min-lines','8','--max-size','5mb','--max-lines','100000','--reporters','json','--output',d,'--silent'],capture_output=True,text=True)
    try:j=json.load(open(d+'/jscpd-report.json'));t=j['statistics']['total'];r=dict(v=s['v'],lines=t['lines'],dup=t['duplicatedLines'],clones=t['clones'],pct=t['percentage'],n=len(fs),src=t['sources'])
    except Exception as e:r=dict(v=s['v'],err=str(e),o=(q.stdout+q.stderr)[-300:])
    shutil.rmtree(d+'/src');return r
with ThreadPoolExecutor(3) as ex:
    for r in ex.map(run,[s for s in S if not want or s['v'] in want]):print(json.dumps(r),flush=True)
