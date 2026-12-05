"""Churn producer: <out>/churn/<date>.json, the work between the previous snapshot and this one.

Record: {date, commit, prev, days, commits, merges, authors, added, deleted, files, net_added, net_deleted,
  generated_added, generated_deleted, sections: {section: {added, deleted, commits}}}
added/deleted sum every non-merge commit reachable from this snapshot and not from the previous one (work done);
net_added/net_deleted are the plain diff between the two snapshots (what changed). Lines in generated or excluded
paths are kept apart (a regenerated migration or lockfile is not work). Authors are counted by e-mail, never named.
"""
import collections, datetime as dt
from . import gitx, VERSION
from .classify import Classifier

def collect(repo, date, commit, prev_date, prev_commit, cfg):
    rng = f'{prev_commit}..{commit}' if prev_commit else commit
    out = gitx.git(repo, 'log', rng, '--no-merges', '--numstat', '--format=%x1e%H%x1f%ae')
    merges = int(gitx.git(repo, 'rev-list', '--count', '--merges', rng).strip() or 0)
    cl = Classifier(cfg, [p for p, _, _ in gitx.tree(repo, commit)])
    sec = collections.defaultdict(collections.Counter)
    tot = collections.Counter(); authors = set(); commits = 0
    for chunk in out.split('\x1e')[1:]:
        head, _, stat = chunk.partition('\n')
        _, email = head.split('\x1f'); authors.add(email.strip().lower()); commits += 1
        touched = set()
        for line in stat.splitlines():
            p = line.split('\t')
            if len(p) != 3: continue
            path = p[2]
            if ' => ' in path:   # rename: a/{b => c}/d or b => c
                if '{' in path: pre, rest = path.split('{', 1); mid, post = rest.split('}', 1); path = pre + mid.split(' => ')[1] + post
                else: path = path.split(' => ')[1]
                path = path.replace('//', '/')
            a, d = (0, 0) if p[0] == '-' else (int(p[0]), int(p[1]))
            s, k = cl.classify(path)
            if k in ('generated', 'excluded'):
                tot['generated_added'] += a; tot['generated_deleted'] += d; continue
            tot['added'] += a; tot['deleted'] += d; tot['files'] += 1
            sec[s]['added'] += a; sec[s]['deleted'] += d; touched.add(s)
        for s in touched: sec[s]['commits'] += 1
    net = collections.Counter()   # the diff between the two snapshots: what stayed changed, rewrites inside the period cancel
    if prev_commit:
        for line in gitx.git(repo, 'diff', '--numstat', '--no-renames', prev_commit, commit).splitlines():
            p = line.split('\t')
            if len(p) != 3 or p[0] == '-' or cl.classify(p[2])[1] in ('generated', 'excluded'): continue
            net['net_added'] += int(p[0]); net['net_deleted'] += int(p[1])
    days = (dt.date.fromisoformat(date) - dt.date.fromisoformat(prev_date)).days if prev_date else None
    return {'date': date, 'commit': commit[:12], 'prev': prev_commit[:12] if prev_commit else None, 'prev_date': prev_date,
            'days': days, 'version': VERSION, 'commits': commits, 'merges': merges, 'authors': len(authors), **dict(tot), **dict(net),
            'sections': {k: dict(v) for k, v in sorted(sec.items())}}
