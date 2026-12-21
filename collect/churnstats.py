#!/usr/bin/env python3
"""Churn producer: one data/churn/<date>.json per day with commits on origin/main. Git only.

The page's "times written" is cumulative added / lines now (= 1 + deleted / lines now) per kind, summed over
these files. A day's added/deleted cover every non-merge commit reachable from that day's snapshot (the day's
last commit, as collect.py picks it) and from no earlier day's snapshot: every squash-merged PR and every
branch commit counts once, on the day it reached main. Rewrites inside a PR before its squash are not seen.
Renames are detected (-M), so a moved file counts only its edits. Lines are raw file lines; numerator and
denominator use the same files. Kinds come from the target's `churn` block: first matching rule wins.

Record: {date, commit, collector_version, commits, kinds: {kind: {added, deleted, lines}}}
"""
import argparse, collections, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target as tgt
from collect import day_commits, git

VERSION = 1
DEFAULT = {   # first match wins; a path matching no rule is not counted
    'exclude': [r'(^|/)(bin|obj|node_modules|wwwroot/lib)/', r'\.min\.(js|css)$', r'\.map$', r'(^|/)Migrations/', r'\.Designer\.cs$', r'\.g\.(i\.)?cs$', r'(^|/)Generated/'],
    'kinds': {'test': r'^tests/.*\.(cs|cshtml|razor|js|mjs|ts|css|scss)$', 'prod': r'^src/.*\.(cs|cshtml|razor|js|mjs|ts|css|scss)$'},
}

class Kinds:
    def __init__(self, cfg):
        self.excl = [re.compile(p) for p in cfg['exclude']]
        self.kinds = [(k, re.compile(p)) for k, p in cfg['kinds'].items()]
        self.names = [k for k, _ in self.kinds]
    def __call__(self, path):
        if any(r.search(path) for r in self.excl): return None
        return next((k for k, r in self.kinds if r.search(path)), None)

def renamed(path):   # numstat with -M: 'a/{b => c}/d' or 'b => c'; the new path decides the kind
    if ' => ' not in path: return path
    if '{' in path:
        pre, rest = path.split('{', 1); mid, post = rest.split('}', 1)
        return (pre + mid.split(' => ')[1] + post).replace('//', '/')
    return path.split(' => ')[1]

def churn(repo, commit, before, kind):
    out = git(repo, 'log', '--no-merges', '-M', '--numstat', '--format=%x1e', commit, '--not', *before)
    c = collections.Counter(); n = 0
    for chunk in out.split('\x1e')[1:]:
        n += 1
        for line in chunk.splitlines():
            p = line.split('\t')
            if len(p) != 3 or p[0] == '-': continue
            k = kind(renamed(p[2]))
            if k: c[k + '.added'] += int(p[0]); c[k + '.deleted'] += int(p[1])
    return n, c

BLOB = {}
def lines(repo, commit, kind):
    ents = [(e.split('\t', 1)[1], e.split()[2]) for e in git(repo, 'ls-tree', '-r', '-z', commit).split('\0') if e and e.split()[1] == 'blob']
    ents = [(kind(p), o) for p, o in ents]; ents = [(k, o) for k, o in ents if k]
    need = sorted({o for _, o in ents if o not in BLOB})
    if need:
        raw = subprocess.run(['git', '-C', repo, 'cat-file', '--batch'], input=('\n'.join(need) + '\n').encode(), capture_output=True, check=True).stdout
        i = 0
        while i < len(raw):
            nl = raw.index(b'\n', i); oid, _, size = raw[i:nl].split(); size = int(size); body = raw[nl + 1:nl + 1 + size]
            BLOB[oid.decode()] = body.count(b'\n') + (1 if body and not body.endswith(b'\n') else 0)   # git's own line count
            i = nl + 2 + size
    c = collections.Counter()
    for k, o in ents: c[k] += BLOB[o]
    return c

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--ref', default='origin/main'); ap.add_argument('--redo', action='store_true', help='recompute every day from the start')
    tgt.add_arg(ap)
    a = ap.parse_args(); t = tgt.load(a.target)
    kind = Kinds({**DEFAULT, **(t.get('churn') or {})})
    outdir = os.path.join(a.out, 'churn'); os.makedirs(outdir, exist_ok=True)
    have = {} if a.redo else {f[:-5]: json.load(open(os.path.join(outdir, f)))['commit'] for f in sorted(os.listdir(outdir)) if f.endswith('.json')}
    d_to = min(git(a.repo, 'log', '-1', '--format=%cd', '--date=format-local:%Y-%m-%d', a.ref).strip(), tgt.last_full_day())
    days = day_commits(a.repo, a.ref, t['start'], d_to)
    before = [have[d] for d in sorted(have)]   # every earlier snapshot: their history is already counted
    for d, sha in days.items():
        if d in have: continue
        n, c = churn(a.repo, sha, before, kind); loc = lines(a.repo, sha, kind)
        rec = {'date': d, 'commit': sha, 'collector_version': VERSION, 'commits': n,
               'kinds': {k: {'added': c[k + '.added'], 'deleted': c[k + '.deleted'], 'lines': loc[k]} for k in kind.names}}
        json.dump(rec, open(os.path.join(outdir, f'{d}.json'), 'w'), indent=1); before.append(sha)
        p = rec['kinds'].get('prod', {}); print(f"{d} {sha[:9]} {n:4d} commits  prod +{p.get('added')} -{p.get('deleted')} lines {p.get('lines')}")

if __name__ == '__main__':
    main()
