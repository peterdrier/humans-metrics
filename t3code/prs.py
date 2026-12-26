import json,collections,re,bisect,datetime as D
from ident import *
P=lambda s:D.datetime.fromisoformat(s).timestamp()
BOT=re.compile(r'\[bot\]|cursor ?agent|dependabot|^claude$|^codex$|copilot',re.I)
def person(n,e):
    e=e.lower();r=find('e:'+e)
    return r
canon=collections.defaultdict(collections.Counter);cnt=collections.Counter()
for c in C:
    r=person(c['an'],c['ae']);canon[r][c['an']]+=1;cnt[r]+=1
name={r:v.most_common(1)[0][0] for r,v in canon.items()}
TEAMN={'Theo Browne':'theo','Julius Marminge':'team','maria':'team','shivam':'team','Yash Singh':'team','Ben Davis':'team','Mark Florkowski':'team','Mark R. Florkowski':'team'}
def group(r,n=None):
    n=name.get(r,n or '')
    if BOT.search(n) : return 'bot'
    if r in T: return T[r]
    return 'regular' if cnt[r]>=100 else 'other'
T={}
for r,n in name.items():
    if n in TEAMN: T[r]=TEAMN[n]
if __name__=='__main__':
    print({n:(cnt[r],T[r]) for r,n in name.items() if r in T});print([ (n,cnt[r]) for r,n in name.items() if 'davis' in n.lower() or 'flork' in n.lower()])
    print('regulars',sorted([(cnt[r],name[r]) for r in cnt if group(r)=='regular'],reverse=True))
    print('bots',[(name[r],cnt[r]) for r in cnt if group(r)=='bot'])
    print('people',sum(group(r)!='bot' for r in cnt), 'once',sum(cnt[r]==1 and group(r)!='bot' for r in cnt))
    M=collections.defaultdict(collections.Counter)
    for c in C: M[c['ci'][:7]][group(person(c['an'],c['ae']))]+=1
    for m in sorted(M):print(m,dict(M[m]))
    f=sorted(C,key=lambda c:P(c['ci']));print(collections.Counter(c['an'] for c in f[:100]),collections.Counter(c['an'] for c in f[:543]))
    print('no PR number by group',collections.Counter(group(person(c['an'],c['ae'])) for c in C if not c['pr'] and c['ci']>'2026-09'), collections.Counter(c['an'] for c in C if not c['pr'] and c['ci']>'2026-06').most_common(12))
