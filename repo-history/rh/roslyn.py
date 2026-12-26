"""Roslyn producer: <out>/roslyn/<date>.json from reforge, in a throwaway worktree of the snapshot's commit.

Steps (each timed; the first failure ends the snapshot and is recorded):
  restore   dotnet restore (and nuget restore for packages.config trees when nuget.exe is on PATH); a
            failed restore is recorded as restored=false and scoring goes on with what loads
  snapshot  reforge snapshot: the solution-wide row (size, reach, core, cycles, fan-out, complexity, class sizes);
            its stderr names the projects the workspace could not load (load_failures)
  assembly  reforge snapshot --by-assembly: one row per project (+ --coverage with the coverage producer's merged
            Cobertura for the same commit, when there is one)
  health    reforge health: the ten largest classes, most complex methods and riskiest classes, plus coupling and
            cohesion, a risk histogram, per-section risk and a per-file table (for hotspots)
  surface   reforge surface-score --allow-degraded: score by rule, service edges between sections, build state
  cycles    reforge cycles --suggest (only when the snapshot has cycles): the files to cut first

status: ok | partial | failed | no-solution. A tree Roslyn cannot load (pre-SDK projects, a missing SDK)
fails or loads little code: `seen` compares reforge's C# lines with cloc's C# lines from the files
record; under 20% is failed, under 80% partial. global.json is removed so the installed SDK measures every
tree, and any reforge.surface-score.json is removed so every snapshot scores under reforge's defaults.
Coverage is its own producer (rh/coverage.py); roslyn.tests is retired.
"""
import collections, glob, json, os, re, shutil, subprocess
from . import gitx, VERSIONS
from .classify import Classifier
from . import scope as scopemod
from .dotnet import ENV, run, pick_solution, add_worktree, drop_worktree, neutralize   # noqa: F401 (re-exported)

LOAD_FAIL = re.compile(r"^workspace:\s*(.*?)'([^']+\.\w*proj)'(.*)$", re.I | re.M)

def reforge_version(exe):
    try: return subprocess.run([exe, '--version'], capture_output=True, encoding='utf-8').stdout.strip().split('+')[0]
    except OSError: return None

def csharp_lines(files_rec):
    """cloc C# code + comment lines in code and test kinds, the corpus reforge should see. cloc reports files with an
    auto-generated header as a separate language, 'C# Generated'; reforge compiles and counts those too."""
    langs = (files_rec or {}).get('languages', {})
    return sum((langs.get(l) or {}).get(k, 0) for l in ('C#', 'C# Generated') for k in ('code', 'comment', 'test_code', 'test_comment'))

def load_failures(stderr, tree):
    """[{project, reason}] from reforge's 'workspace:' lines (MSBuildWorkspace load diagnostics)."""
    out = []
    for pre, path, post in LOAD_FAIL.findall(stderr or ''):
        rel = os.path.relpath(path, tree).replace('\\', '/') if os.path.isabs(path) else path.replace('\\', '/')
        reason = re.sub(r'^\s*(with message:|because)\s*', '', post.strip()) or pre.strip().rstrip(':')
        reason = re.sub(r'^(the file extension .*?) is not associated with a language\.?', r'\1 is not associated with a language', reason)
        row = {'project': rel, 'reason': reason[:300]}
        if row not in out: out.append(row)
    return out

def repo_path(f, tree, sln_dir):
    f = f.replace('\\', '/')
    if os.path.isabs(f): return os.path.relpath(f, tree).replace('\\', '/')
    if sln_dir and not os.path.exists(os.path.join(tree, f)) and os.path.exists(os.path.join(tree, sln_dir, f)): return f'{sln_dir}/{f}'
    return f

def health_detail(types, sec, path):
    """Coupling, cohesion, a 10-wide risk histogram, per-section risk, and per-file [maxCyclomatic, lines, risk]."""
    hist = [0] * 10
    by_sec = collections.defaultdict(list)
    for t in types:
        hist[min(int(t.get('score') or 0) // 10, 9)] += 1
        by_sec[sec(t)].append(t)
    avg = lambda xs: round(sum(xs) / len(xs), 3) if xs else None
    files = {}
    for t in types:
        f = path(t)
        r = files.setdefault(f, [0, 0, 0])
        r[0] = max(r[0], t.get('maxCyclomaticComplexity') or 0); r[1] += t.get('lines') or 0; r[2] = max(r[2], t.get('score') or 0)
    top_files = dict(sorted(files.items(), key=lambda kv: (-kv[1][2], -kv[1][0], kv[0]))[:500])
    with_methods = [t for t in types if (t.get('methodCount') or 0) >= 3]
    hub = max(types, key=lambda t: t.get('dependentCount') or 0, default=None)
    return {
        'types': len(types), 'risk_histogram': hist,
        'coupling': {'avg_dependencies': avg([t.get('dependencyCount') or 0 for t in types]),
                     'avg_dependents': avg([t.get('dependentCount') or 0 for t in types]),
                     'avg_instability': avg([t.get('instability') or 0 for t in types]),
                     'max_dependents': {'name': hub['name'], 'file': path(hub), 'count': hub.get('dependentCount')} if hub else None},
        'cohesion': {'avg': avg([t.get('cohesionScore') or 0 for t in with_methods]),
                     'low_share': round(sum(1 for t in with_methods if (t.get('cohesionScore') or 0) < 0.3) / len(with_methods), 3) if with_methods else None,
                     'types_measured': len(with_methods)},
        'sections': {s: {'types': len(ts), 'mean_risk': avg([t.get('score') or 0 for t in ts]),
                         'high_risk': sum(1 for t in ts if (t.get('score') or 0) >= 70),
                         'avg_instability': avg([t.get('instability') or 0 for t in ts]),
                         'avg_cohesion': avg([t.get('cohesionScore') or 0 for t in ts if (t.get('methodCount') or 0) >= 3])}
                     for s, ts in sorted(by_sec.items())},
        'files': top_files}

def collect(repo, date, commit, cfg, files_rec, exe, log, coverage_xml=None, coverage_from=None):
    rc = cfg['roslyn']; to = rc['timeout_minutes'] * 60
    rec = {'date': date, 'commit': commit[:12], 'version': VERSIONS['roslyn'], 'reforge_version': reforge_version(exe), 'seconds': {}}
    tree = add_worktree(repo, commit)
    try:
        if neutralize(tree): rec['sdk_override'] = True
        sln = pick_solution(tree, rc['solution'])
        if not sln: rec['status'] = 'no-solution'; return rec
        rec['solution'] = os.path.relpath(sln, tree).replace('\\', '/')
        sln_dir = os.path.dirname(rec['solution'])
        # Restore first: without project.assets.json Roslyn loads the code but not its package references,
        # which lowers reach and fan-out (on Humans, by about 15%). A restore that fails is recorded, not fatal.
        code, out, err, s = run(['dotnet', 'restore', sln, '-v', 'quiet', '-nologo', '-nodeReuse:false', '-p:NuGetAudit=false'], tree, to)
        rec['seconds']['restore'] = s; rec['restored'] = code == 0
        if code: rec['restore_error'] = (out + err)[-800:]
        nuget = shutil.which('nuget')
        if nuget and glob.glob(os.path.join(tree, '**', 'packages.config'), recursive=True):   # pre-SDK projects restore through nuget.exe
            code, out, err, s = run([nuget, 'restore', sln, '-NonInteractive'], tree, to)
            rec['seconds']['nuget_restore'] = s; rec['nuget_restored'] = code == 0
        code, out, err, s = run([exe, 'snapshot', '--solution', sln, '--format', 'json', '--allow-degraded'], tree, to); rec['seconds']['snapshot'] = s
        rec['load_failures'] = load_failures(err, tree)
        if code or not out.strip().startswith('{'):
            text = err or out
            head = next((l.strip() for l in text.splitlines() if re.search(r'exception|error', l, re.I) and not l.startswith('workspace:')), '')
            rec['status'] = 'failed'; rec['error'] = ('snapshot: ' + head[:600] + '\n' + text[-900:]).strip(); return rec
        snap = json.loads(out); rec['snapshot'] = {k: v for k, v in snap.items() if k not in ('commit', 'commitDate', 'solution')}
        # reforge >= 0.36 reports whether the build was clean; a degraded build is scored (--allow-degraded) and flagged
        bk = {v: snap[k] for k, v in {'clean': 'clean', 'projectsLoaded': 'projects_loaded', 'projectsTotal': 'projects_total', 'compileErrors': 'compile_errors', 'unresolvedRefs': 'unresolved_refs'}.items() if k in snap}
        if bk:
            rec['build'] = bk
            if bk.get('clean') is False and err.strip(): rec['build']['causes'] = err.strip()[-1500:]
        want = csharp_lines(files_rec)
        got = (snap.get('locProd') or 0) + (snap.get('locTest') or 0)
        rec['seen'] = round(got / want, 3) if want else None
        rec['status'] = 'failed' if not got or (want and got / want < 0.2) else 'partial' if want and got / want < 0.8 else 'ok'
        if rec['status'] == 'failed': rec['error'] = f'reforge loaded {got} C# lines of {want}'; return rec
        cl = Classifier(cfg, [p for p, _, _ in gitx.tree(repo, commit)], scopemod.resolve(repo, commit, cfg)[1])
        if rc['by_assembly']:
            cmd = [exe, 'snapshot', '--solution', sln, '--by-assembly', '--format', 'json', '--top-files', '5', '--allow-degraded']
            if not rc['score']: cmd.append('--no-score')
            if coverage_xml: cmd += ['--coverage', coverage_xml]; rec['coverage_from'] = coverage_from
            code, out, err, s = run(cmd, tree, to); rec['seconds']['assembly'] = s
            if code: rec['assembly_error'] = (err or out)[-1500:]
            else: rec['assemblies'] = json.loads(out)
        if rc['health']:
            code, out, err, s = run([exe, 'health', '--solution', sln, '--top', '100000', '--format', 'json', '--allow-degraded'], tree, to); rec['seconds']['health'] = s
            if code: rec['health_error'] = (err or out)[-1500:]
            else:
                path = lambda t: repo_path(t['file'], tree, sln_dir)
                types = [t for t in json.loads(out).get('results', []) if cl.kind(path(t)) not in ('generated', 'excluded')]
                sec = lambda t: cl.section(path(t))
                c = lambda t: dict(name=t['name'], section=sec(t), file=path(t), lines=t['lines'], methods=t['methodCount'], risk=t['score'],
                                   dependencies=t.get('dependencyCount'), dependents=t.get('dependentCount'),
                                   instability=t.get('instability'), cohesion=t.get('cohesionScore'))
                rec['top'] = dict(
                    classes=[c(t) for t in sorted(types, key=lambda t: -t['lines'])[:10]],
                    risk=[c(t) for t in sorted(types, key=lambda t: -t['score'])[:10]],
                    methods=[dict(name=f"{t['name']}.{t['maxComplexityMethod']}", section=sec(t), file=path(t), cyclomatic=t['maxCyclomaticComplexity'], classLines=t['lines'])
                             for t in sorted(types, key=lambda t: -t['maxCyclomaticComplexity'])[:10]])
                rec['health'] = health_detail(types, sec, path)
        if rc.get('surface'):
            code, out, err, s = run([exe, 'surface-score', '--solution', sln, '--format', 'json', '--allow-degraded'], tree, to)
            rec['seconds']['surface'] = s
            if code or not out.strip().startswith('{'): rec['surface_error'] = (err or out)[-1500:]
            else:
                j = json.loads(out); b = j.get('build') or {}
                rec['surface'] = {**{k: j.get(k) for k in ('total', 'surfaceTotal', 'implementationShapeTotal', 'testTotal', 'typesAnalyzed', 'byRule', 'edges')},
                                  'degraded': b.get('degraded'), 'compilation_errors': b.get('compilationErrorCount'),
                                  'unresolved_references': b.get('unresolvedReferenceCount'),
                                  'groups': [{k: g.get(k) for k in ('name', 'surfaceTotal', 'implementationShapeTotal', 'total')} for g in j.get('groups') or []]}
        if rc.get('cycles') and (snap.get('cycleCount') or 0) > 0:
            code, out, err, s = run([exe, 'cycles', '--solution', sln, '--suggest', '--top', str(rc.get('cycles_top', 10)), '--format', 'json'], tree, to)
            rec['seconds']['cycles'] = s
            if code or not out.strip().startswith('{'): rec['cycles_error'] = (err or out)[-1500:]
            else:
                j = json.loads(out)
                rec['cycles_suggest'] = {'cycleCount': j.get('cycleCount'), 'totalFiles': j.get('totalFiles'),
                                         'sccs': [{k: x.get(k) for k in ('rank', 'size', 'pctOfCodebase')} for x in (j.get('sccs') or [])[:10]],
                                         'suggestions': [{**x, 'file': repo_path(x.get('file', ''), tree, sln_dir)} for x in j.get('suggestions') or []]}
        return rec
    finally:
        drop_worktree(repo, tree)
