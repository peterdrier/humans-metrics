import json,collections,re,datetime as D
from prs import *
wk=lambda iso:(lambda d:(d-D.timedelta(days=d.weekday())).isoformat())(D.datetime.fromtimestamp(P(iso),D.timezone.utc).date())
def ty(s):
    m=re.match(r'(?:\[[^\]]*\]\s*)?(\w+)(\([^)]*\))?!?:',s);t=m[1].lower() if m else ''
    if s.lower().startswith('revert') or t=='revert':return 'revert'
    return t if t in('feat','fix','perf','refactor','test','docs','chore','ci','build','style') else 'untyped'
