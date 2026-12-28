#!/usr/bin/env python3
"""repo-history: weekly-then-monthly metric snapshots over a git repo's whole life, rendered as a static page.

  python rh.py run   --repo PATH --out DIR [--clone URL] [--config FILE] [--steps files,churn,coverage,roslyn]
  python rh.py plan  --repo PATH [--config FILE]            # list the snapshot dates and commits, measure nothing
  python rh.py site  --out DIR                              # rebuild DIR/site from DIR's records
  python rh.py batch --list repos.toml --root DIR           # run every repo in the list, then the portfolio page
  python rh.py portfolio --root DIR                         # DIR/index.html linking every repo's page

Runs are resumable: every record is one file per snapshot per producer, written atomically, and a record
whose commit still matches is never redone (unless --redo). See README.md.
"""
import argparse, datetime as dt, json, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rh import VERSION, VERSIONS, current, config, gitx, schedule, files, churn, coverage, roslyn, site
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
    if cfg.get('retired'): log(f"config: {', '.join(cfg['retired'])} retired; coverage is its own step now ([coverage] in the config)")
    write(os.path.join(a.out, 'run.json'), {'name': name, 'ref': ref, 'toolkit_version': VERSION, 'versions': VERSIONS, 'config': cfg,
                                            'started': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                                            'first_commit': gitx.first_commit_date(a.repo, ref), 'snapshots': len(plan)})
    log(f'{name}: {len(plan)} snapshots on {ref}, {plan[0][0]} to {plan[-1][0]}')
    facts = Facts(a.cache, cfg['tokens']['model'])
    if 'files' in steps and cfg['tokens']['enabled'] and not os.environ.get('ANTHROPIC_API_KEY'):
        log('ANTHROPIC_API_KEY not set: token counts stay incomplete; rerun with it set to fill them in')
    key = bool(os.environ.get('ANTHROPIC_API_KEY'))
    def text_lines(b):
        binary, n, _ = facts.text_of(b)
        return None if binary is None else 0 if binary else n
    t0 = time.time()
    for d in ('files', 'churn'): os.makedirs(os.path.join(a.out, d), exist_ok=True)
    cs = coverage_setup(a, cfg) if 'coverage' in steps and cfg['coverage']['enabled'] else None
    rs = roslyn_setup(a, cfg) if 'roslyn' in steps and cfg['roslyn']['enabled'] else None
    # Newest first: each snapshot gets files, churn, coverage and Roslyn before the next older one starts, so a long
    # backfill fills the page from today backwards and can be stopped at any point. Churn still measures
    # against the next older snapshot in the plan. Coverage runs before Roslyn so reforge can attribute it per project.
    order = list(range(len(plan) - 1, -1, -1))
    prog = Progress(a.out, steps, plan, cfg)
    try:
        _run_loop(a, cfg, plan, order, steps, prog, facts, key, t0, name, cs, rs, text_lines)
    except BaseException as e:
        prog.end('stopped' if isinstance(e, KeyboardInterrupt) else 'crashed', repr(e)[:500]); raise
    prog.end('done')
    site.build(a.out, name)
    log(f'done in {time.time() - t0:.0f}s. View: python -m http.server -d "{os.path.join(a.out, "site")}" then http://localhost:8000')

def _run_loop(a, cfg, plan, order, steps, prog, facts, key, t0, name, cs, rs, text_lines):
    every = max(1, int(cfg['coverage']['every'] or 1))
    for n, i in enumerate(order, 1):
        d, c = plan[i]
        prev = plan[i - 1] if i > 0 else (None, None)
        note = []
        if 'files' in steps:
            prog.step(d, 'files', n)
            p = os.path.join(a.out, 'files', f'{d}.json'); r = read(p)
            stale = not current(r, 'files') or r.get('commit') != c[:12] or a.redo or \
                    (key and r.get('tokens_missing')) or (facts.cloc_bin and not r.get('cloc'))
            if stale:
                r = files.collect(a.repo, d, c, cfg, facts, log); write(p, r)
                note.append(f"files {sum(v.get('files', 0) for v in r['totals'].values())} tokens_missing={r['tokens_missing']}")
        if 'churn' in steps:
            prog.step(d, 'churn', n)
            p = os.path.join(a.out, 'churn', f'{d}.json'); r = read(p)
            if not current(r, 'churn') or r.get('commit') != c[:12] or r.get('prev') != (prev[1][:12] if prev[1] else None) or a.redo:
                r = churn.collect(a.repo, d, c, prev[0], prev[1], cfg, text_lines); write(p, r)
                note.append(f"churn {r['commits']} commits")
        if note: log(f'[{n}/{len(plan)}] {d} {c[:9]} ' + ' · '.join(note) + f' ({time.time() - t0:.0f}s)')
        cov = None
        if cs and (i % every == 0 or i == len(plan) - 1):
            prog.step(d, 'coverage', n); cov = coverage_one(a, cfg, cs, d, c, n, len(plan))
        elif cs: cov = cs['by_commit'].get(c[:12])
        else:   # coverage not run now: still hand Roslyn an existing record for this commit
            cov = read(os.path.join(a.out, 'coverage', f'{d}.json'))
            cov = cov if current(cov, 'coverage') and cov.get('commit') == c[:12] else None
        if rs:
            prog.step(d, 'roslyn', n); roslyn_one(a, cfg, rs, d, c, n, len(plan), cov)
        prog.stopped(rs, cs)
        ran = [x for x in (cs, rs) if x and x.pop('ran', None)]
        if note or ran:
            try: site.build(a.out, name)
            except Exception as e: log(f'site build failed: {e}')

def _by_commit(out, ok):
    by_commit = {}
    for f in sorted(os.listdir(out)):
        r = read(os.path.join(out, f)) if f.endswith('.json') else None
        if r and ok(r): by_commit.setdefault(r['commit'], r)
    return by_commit

def coverage_setup(a, cfg):
    out = os.path.join(a.out, 'coverage'); os.makedirs(out, exist_ok=True)
    return {'out': out, 'by_commit': _by_commit(out, lambda r: current(r, 'coverage')), 'fails': 0,
            'limit': cfg['coverage']['stop_after_failures'], 'stopped': False}

def coverage_one(a, cfg, cs, d, c, n, total):
    """One snapshot's coverage record, cached by commit; walking newest first, stops after `limit` failed builds in a row."""
    p = os.path.join(cs['out'], f'{d}.json'); r = read(p)
    if r and r.get('commit') == c[:12] and current(r, 'coverage') and not a.redo: pass
    elif c[:12] in cs['by_commit'] and not a.redo:
        src = cs['by_commit'][c[:12]]
        r = {**src, 'date': d, 'reused_from': src.get('reused_from') or src['date']}; write(p, r)
    else:
        if cs['stopped']: return None
        if cs['limit'] and cs['fails'] >= cs['limit']:
            log(f"coverage: {cs['fails']} failed snapshots in a row; older snapshots not tried (raise coverage.stop_after_failures to go further)")
            cs['stopped'] = True; return None
        log(f'[coverage {n}/{total}] {d} {c[:9]} ...')
        r = coverage.collect(a.repo, d, c, cfg, cs['out'], log)
        write(p, r); cs['by_commit'][c[:12]] = r; cs['ran'] = True
        cv = r.get('coverage') or {}
        log(f"  coverage {r['status']} {r.get('reason') or ''} line={cv.get('line_rate')} tests={r.get('tests')} {r['seconds']}")
    cs['fails'] = cs['fails'] + 1 if r.get('status') == 'failed' else 0
    return r

class Progress:
    """<out>/progress.json: what this run plans, what it is doing now and when it last wrote, for the page's
    Backfill progress section. Rewritten atomically at every step; a run killed from outside leaves its last state,
    which the page reads as "no update for N minutes"."""
    def __init__(self, out, steps, plan, cfg):
        self.p = os.path.join(out, 'progress.json')
        self.s = {'pid': os.getpid(), 'state': 'running', 'started': _now(), 'updated': _now(), 'steps': sorted(steps),
                  'plan': [[d, c[:12]] for d, c in plan], 'every': int(cfg['coverage']['every'] or 1),
                  'reforge': cfg['roslyn']['reforge_version'], 'current': None, 'stopped': {}}
        self.flush()
    def step(self, d, step, n):
        self.s['current'] = {'date': d, 'step': step, 'n': n, 'since': _now()}; self.flush()
    def stopped(self, rs, cs):
        self.s['stopped'] = {k: True for k, x in (('roslyn', rs), ('coverage', cs)) if x and x.get('stopped')}
    def end(self, state, error=None):
        self.s.update(state=state, current=None, error=error); self.flush()
    def flush(self):
        self.s['updated'] = _now()
        for p in (self.p, os.path.join(os.path.dirname(self.p), 'site', 'data', 'progress.json')):
            try:
                if os.path.isdir(os.path.dirname(p)): write(p, self.s)
            except OSError: pass

def _now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')

def roslyn_setup(a, cfg):
    exe = shutil.which(a.reforge) or a.reforge
    have = roslyn.reforge_version(exe)
    want = cfg['roslyn']['reforge_version']
    if not have: log(f'reforge not found ({a.reforge}): Roslyn step skipped'); return None
    if want and have != want and not a.any_reforge:
        log(f'reforge {have} installed, config pins {want}: Roslyn step skipped (install the pinned version, or pass --any-reforge)'); return None
    if not shutil.which('dotnet'): log('dotnet not found: Roslyn step skipped'); return None
    out = os.path.join(a.out, 'roslyn'); os.makedirs(out, exist_ok=True)
    return {'exe': exe, 'have': have, 'out': out, 'fails': 0, 'limit': cfg['roslyn']['stop_after_failures'], 'stopped': False,
            'by_commit': _by_commit(out, lambda r: r.get('reforge_version') == have and current(r, 'roslyn'))}

def roslyn_one(a, cfg, rs, d, c, n, total, cov=None):
    """One snapshot's Roslyn record; walking newest first, stops trying after `limit` failures in a row.
    cov: the coverage record for this commit, if any; a Roslyn record made without it is redone once it exists."""
    p = os.path.join(rs['out'], f'{d}.json'); r = read(p); have = rs['have']
    lines = os.path.join(a.out, 'coverage', cov['lines_file']) if cov and cov.get('lines_file') else None
    lines = lines if lines and os.path.exists(lines) else None
    fresh = lambda r: r and r.get('reforge_version') == have and current(r, 'roslyn') and (not lines or r.get('coverage_from'))
    if r and r.get('commit') == c[:12] and fresh(r) and not a.redo: pass
    elif c[:12] in rs['by_commit'] and fresh(rs['by_commit'][c[:12]]) and not a.redo:
        r = {**rs['by_commit'][c[:12]], 'date': d, 'reused_from': rs['by_commit'][c[:12]]['date']}; write(p, r)
    else:
        if rs['stopped']: return
        if rs['limit'] and rs['fails'] >= rs['limit']:
            log(f"roslyn: {rs['fails']} failed snapshots in a row; older snapshots not tried (raise roslyn.stop_after_failures to go further)")
            rs['stopped'] = True; return
        log(f'[roslyn {n}/{total}] {d} {c[:9]} ...')
        xml = None
        if lines:
            xml = os.path.join(tempfile.gettempdir(), f'rh-cov-{c[:12]}.xml'); coverage.materialize(lines, xml)
        try:
            r = roslyn.collect(a.repo, d, c, cfg, read(os.path.join(a.out, 'files', f'{d}.json')), rs['exe'], log,
                               coverage_xml=xml, coverage_from=cov['date'] if xml else None)
        finally:
            if xml and os.path.exists(xml): os.remove(xml)
        write(p, r); rs['by_commit'][c[:12]] = r; rs['ran'] = True
        log(f"  {r['status']} seen={r.get('seen')} {r['seconds']} {(r.get('error') or '')[:200]}")
    rs['fails'] = rs['fails'] + 1 if r.get('status') in ('failed', 'no-solution') else 0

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
        p.add_argument('--steps', default='files,churn,coverage,roslyn'); p.add_argument('--redo', action='store_true')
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
