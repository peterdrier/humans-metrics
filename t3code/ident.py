import os
import json,re,collections
C=[json.loads(l) for l in open('commits.jsonl')]
def norm(s): return re.sub(r'[^a-z0-9]','',s.lower())
login={}
votes=collections.defaultdict(collections.Counter)
allp=collections.Counter()
import itertools
def rows():
    for c in C: yield c['an'],c['ae']
    for l in open(os.environ['T3_HOME']+'/allcommits.txt',errors='replace'):
        p=l.rstrip('\n').split('|',5);yield p[5],p[4]
par={}
def find(x):
    while par.setdefault(x,x)!=x:x=par[x]
    return x
GENERIC={'claude','cursoragent','codex','root','user','github','test','ubuntu','dev','admin','you','yourname','unknown','me','agent','copilot','devin'}
pairs=collections.Counter(rows())
for (n,e),k in pairs.items():
    e=e.lower();m=re.match(r'(?:\d+\+)?([^@+]+)@users\.noreply\.github\.com$',e)
    if m: votes[e][m[1].lower()]+=k
    # join same name + same email; names only if two words or long, to avoid merging strangers
    par.setdefault('e:'+e,'e:'+e)
    if ' ' in n.strip() and len(n)>8 and norm(n) not in GENERIC: par[find('n:'+n.strip().lower())]=find('e:'+e)
VOUCH=[l.strip()[7:].lower() for l in open(os.environ['T3_HOME']+'/t3code/.github/VOUCHED.td') if l.startswith('github:')]
TEAM=[l.strip()[7:].lower() for l in open(os.environ['T3_HOME']+'/t3code/.github/TRIAGE_EXEMPTIONS.td') if l.startswith('github:')]
