"""Loads a target file (targets/humans.yml by default); see that file for the keys."""
import datetime as dt, os, yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, 'targets', 'humans.yml')

def load(path=None):
    path = os.path.abspath(path or DEFAULT)
    with open(path, encoding='utf-8') as stream:
        t = yaml.safe_load(stream)
    t['lanes'] = os.path.join(os.path.dirname(path), t['lanes'])
    t['start'] = str(t['start'])
    return t

def repos(t):
    """(owner/repo, first day, last day) for each GitHub repo that served the target;
    None is open-ended. A move day belongs to both repos."""
    moved = t.get('moved')
    if not moved:
        return [(t['gh'], None, None)]
    on = str(moved['date'])
    return [(moved['from'], None, on), (t['gh'], on, None)]

def repos_on(t, day):
    return [r for r, first, last in repos(t) if (first is None or day >= first) and (last is None or day <= last)]

def last_full_day():
    """Yesterday in UTC. Records are never recollected, so a day still in progress must wait."""
    return (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)).isoformat()

def add_arg(ap):
    ap.add_argument('--target', help='target file (default targets/humans.yml)')
