#!/usr/bin/env python3
"""repo-history: weekly-then-monthly metric snapshots over a git repo's whole life, rendered as a static page.

  python rh.py run   --repo PATH --out DIR [--clone URL] [--config FILE] [--steps files,churn,roslyn]
  python rh.py plan  --repo PATH [--config FILE]            # list the snapshot dates and commits, measure nothing
  python rh.py site  --out DIR                              # rebuild DIR/site from DIR's records
  python rh.py batch --list repos.toml --root DIR           # run every repo in the list, then the portfolio page
  python rh.py portfolio --root DIR                         # DIR/index.html linking every repo's page

Runs are resumable: every record is one file per snapshot per producer, written atomically, and a record
whose commit still matches is never redone (unless --redo). See README.md.
"""
import argparse, datetime as dt, json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rh import VERSION, config, gitx, schedule, files, churn, roslyn, site
from rh.facts import Facts

def log(msg): print(msg, file=sys.stderr, flush=True)

def write(path, rec):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(rec, f, separators=(',', ':'), sort_keys=True); f.write('\n')
    os.replace(tmp, path)

def read(path):
    try:
        with open(path, encoding='utf-8') as f: return json.load(f)
    except (OSError, json.JSONDecodeError): return None

def default_cache():
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), '.cache')
    return os.path.join(base, 'repo-history')

def prepare_repo(a):
    if a.clone and not os.path.isdir(os.path.join(a.repo, '.git')):
        log(f'cloning into {a.repo} (full history)')
        subprocess.run(['git', 'clone', '--no-checkout', a.clone, a.repo], check=True)
    if not os.path.isdir(a.repo): raise SystemExit(f'--repo {a.repo} not found (pass --clone URL to clone it)')
    if gitx.git(a.repo, 'rev-parse', '--is-shallow-repository').strip() == 'true':
        log('shallow clone: fetching full history'); gitx.git(a.repo, 'fetch', '--unshallow', '--quiet')
    if a.fetch: gitx.git(a.repo, 'fetch', '--quiet', 'origin')

def cmd_plan(a):
    cfg = config.load(a.config); ref = cfg['ref'] or gitx.default_ref(a.repo)
    p = schedule.plan(a.repo, ref, cfg, a.d_from, a.d_to)
    for d, c in p: print(d, c[:12])
    log(f'{len(p)} snapshots on {ref}, {len({c for _, c in p})} distinct commits')

def cmd_run(a):
    os.makedirs(a.out, exist_ok=True)
    prepare_repo(a)
    cfg = config.load(config.find(a.out, a.config))
    ref = cfg['ref'] or gitx.default_ref(a.repo)
    name = cfg['name'] or os.path.basename(os.path.abspath(a.repo))
    plan = schedule.plan(a.repo, ref, cfg, a.d_from, a.d_to)
    if not plan: raise SystemExit(f'no commits on {ref}')
    steps = set(a.steps.split(','))
    write(os.path.join(a.out, 'run.json'), {'name': name, 'ref': ref, 'toolkit_version': VERSION, 'config': cfg,
                                            'started': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                                            'first_commit': gitx.first_commit_date(a.repo, ref), 'snapshots': len(plan)})
    log(f'{name}: {len(plan)} snapshots on {ref}, {plan[0][0]} to {plan[-1][0]}')
    facts = Facts(a.cache, cfg['tokens']['model'])
    if 'files' in steps and cfg['tokens']['enabled'] and not os.environ.get('ANTHROPIC_API_KEY'):
        log('ANTHROPIC_API_KEY not set: token counts stay incomplete; rerun with it set to fill them in')
    key = bool(os.environ.get('ANTHROPIC_API_KEY'))
    t0 = time.time()
    if 'files' in steps or 'churn' in steps:
        for d in ('files', 'churn'): os.makedirs(os.path.join(a.out, d), exist_ok=True)
        prev = (None, None)
        for i, (d, c) in enumerate(plan, 1):
            note = []
            if 'files' in steps:
                p = os.path.join(a.out, 'files', f'{d}.json'); r = read(p)
                stale = not r or r.get('commit') != c[:12] or r.get('version') != VERSION or a.redo or \
                        (key and r.get('tokens_missing')) or (facts.cloc_bin and not r.get('cloc'))
                if stale:
                    r = files.collect(a.repo, d, c, cfg, facts, log); write(p, r)
                    note.append(f"files {sum(v.get('files', 0) for v in r['totals'].values())} tokens_missing={r['tokens_missing']}")
            if 'churn' in steps:
                p = os.path.join(a.out, 'churn', f'{d}.json'); r = read(p)
                if not r or r.get('commit') != c[:12] or r.get('version') != VERSION or r.get('prev') != (prev[1][:12] if prev[1] else None) or a.redo:
                    r = churn.collect(a.repo, d, c, prev[0], prev[1], cfg); write(p, r)
                    note.append(f"churn {r['commits']} commits")
            prev = (d, c)
            if note: log(f'[{i}/{len(plan)}] {d} {c[:9]} ' + ' · '.join(note) + f' ({time.time() - t0:.0f}s)')
    if 'roslyn' in steps and cfg['roslyn']['enabled']: run_roslyn(a, cfg, plan)
    site.build(a.out, name)
    log(f'done in {time.time() - t0:.0f}s. View: python -m http.server -d "{os.path.join(a.out, "site")}" then http://localhost:8000')

def run_roslyn(a, cfg, plan):
    exe = shutil.which(a.reforge) or a.reforge
    have = roslyn.reforge_version(exe)
    want = cfg['roslyn']['reforge_version']
    if not have: log(f'reforge not found ({a.reforge}): Roslyn step skipped'); return
    if want and have != want and not a.any_reforge:
        log(f'reforge {have} installed, config pins {want}: Roslyn step skipped (install the pinned version, or pass --any-reforge)'); return
    if not shutil.which('dotnet'): log('dotnet not found: Roslyn step skipped'); return
    out = os.path.join(a.out, 'roslyn'); os.makedirs(out, exist_ok=True)
    by_commit = {}
    for f in os.listdir(out):
        r = read(os.path.join(out, f)) if f.endswith('.json') else None
        if r and r.get('reforge_version') == have and r.get('version') == VERSION: by_commit.setdefault(r['commit'], r)
    fails, limit, t0 = 0, cfg['roslyn']['stop_after_failures'], time.time()
    newest_first = list(reversed(plan))
    for i, (d, c) in enumerate(newest_first, 1):
        p = os.path.join(out, f'{d}.json'); r = read(p)
        if r and r.get('commit') == c[:12] and r.get('reforge_version') == have and r.get('version') == VERSION and not a.redo: pass
        elif c[:12] in by_commit and not a.redo:
            r = {**by_commit[c[:12]], 'date': d, 'reused_from': by_commit[c[:12]]['date']}; write(p, r)
        else:
            if limit and fails >= limit:
                log(f'roslyn: {fails} failed snapshots in a row; older snapshots not tried (raise roslyn.stop_after_failures to go further)'); break
            log(f'[roslyn {i}/{len(plan)}] {d} {c[:9]} ...')
            r = roslyn.collect(a.repo, d, c, cfg, read(os.path.join(a.out, 'files', f'{d}.json')), exe, log)
            write(p, r); by_commit[c[:12]] = r
            log(f"  {r['status']} seen={r.get('seen')} {r['seconds']} {(r.get('error') or '')[:200]}")
        fails = fails + 1 if r.get('status') in ('failed', 'no-solution') else 0

def cmd_site(a):
    meta = read(os.path.join(a.out, 'run.json')) or {}
    site.build(a.out, meta.get('name') or os.path.basename(os.path.abspath(a.out)))

def cmd_batch(a):
    import tomllib
    with open(a.list, 'rb') as f: repos = tomllib.load(f).get('repo', [])
    base = os.path.dirname(os.path.abspath(a.list))
    for r in repos:
        out = os.path.join(a.root, r['name'])
        args = argparse.Namespace(**{**vars(a), 'repo': os.path.join(base, r['path']), 'clone': r.get('clone'), 'out': out,
                                     'config': os.path.join(base, r['config']) if r.get('config') else None})
        log(f'===== {r["name"]}')
        try: cmd_run(args)
        except Exception as e: log(f'{r["name"]} failed: {e}')   # one broken repo does not stop the batch
    site.portfolio(a.root)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    def common(p, out=True):
        p.add_argument('--repo', required=p.prog.split()[-1] in ('run', 'plan')); p.add_argument('--clone', help='git URL to clone into --repo when it is missing')
        p.add_argument('--config'); p.add_argument('--from', dest='d_from'); p.add_argument('--to', dest='d_to')
        p.add_argument('--fetch', action='store_true', help='git fetch origin before planning')
        p.add_argument('--steps', default='files,churn,roslyn'); p.add_argument('--redo', action='store_true')
        p.add_argument('--cache', default=default_cache(), help='shared per-blob cache (default %%LOCALAPPDATA%%/repo-history or ~/.cache/repo-history)')
        p.add_argument('--reforge', default='reforge'); p.add_argument('--any-reforge', action='store_true')
        if out: p.add_argument('--out', required=True)
    common(sub.add_parser('run')); common(sub.add_parser('plan'), out=False)
    p = sub.add_parser('site'); p.add_argument('--out', required=True)
    p = sub.add_parser('batch'); common(p, out=False); p.add_argument('--list', required=True); p.add_argument('--root', required=True)
    p = sub.add_parser('portfolio'); p.add_argument('--root', required=True)
    a = ap.parse_args()
    {'run': cmd_run, 'plan': cmd_plan, 'site': cmd_site, 'batch': cmd_batch, 'portfolio': lambda a: site.portfolio(a.root)}[a.cmd](a)

if __name__ == '__main__':
    main()
