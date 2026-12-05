"""Roslyn producer: <out>/roslyn/<date>.json from reforge, in a throwaway worktree of the snapshot's commit.

Steps (each timed; the first failure ends the snapshot and is recorded):
  restore   dotnet restore (and nuget restore for packages.config trees when nuget.exe is on PATH); a
            failed restore is recorded as restored=false and scoring goes on with what loads
  tests     optional: dotnet build + dotnet test under dotnet-coverage, reduced with ../collect/coverage.py
  snapshot  reforge snapshot: the solution-wide row (size, reach, core, cycles, fan-out, complexity, class sizes)
  assembly  reforge snapshot --by-assembly: one row per project (+ --coverage when tests ran)
  health    reforge health reduced to the ten largest classes, most complex methods and riskiest classes

status: ok | partial | failed | no-solution. A tree Roslyn cannot load (pre-SDK projects, a missing SDK)
fails or loads little code: `seen` compares reforge's C# lines with cloc's C# lines from the files
record; under 20% is failed, under 80% partial. global.json is removed so the installed SDK measures every
tree, and any reforge.surface-score.json is removed so every snapshot scores under reforge's defaults.
"""
import collections, glob, json, os, re, shutil, subprocess, sys, tempfile, time
from . import gitx, VERSION
from .classify import Classifier

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'collect'))
import coverage as covmod   # humans-metrics/collect/coverage.py

ENV = {**os.environ, 'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1', 'MSBUILDDISABLENODEREUSE': '1',
       'DOTNET_CLI_USE_MSBUILD_SERVER': '0', 'DOTNET_SKIP_FIRST_TIME_EXPERIENCE': '1'}

def reforge_version(exe):
    try: return subprocess.run([exe, '--version'], capture_output=True, encoding='utf-8').stdout.strip().split('+')[0]
    except OSError: return None

def run(cmd, cwd, timeout):
    t = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, encoding='utf-8', errors='replace', env=ENV, timeout=timeout)
        return p.returncode, p.stdout, p.stderr, round(time.time() - t)
    except subprocess.TimeoutExpired:
        return -1, '', f'timed out after {timeout}s', round(time.time() - t)

def pick_solution(tree, configured):
    if configured:
        p = os.path.join(tree, configured)
        return p if os.path.exists(p) else None
    for depth in range(0, 4):
        pat = os.path.join(tree, *(['*'] * depth))
        found = glob.glob(os.path.join(pat, '*.slnx')) + glob.glob(os.path.join(pat, '*.sln'))
        if found: return max(found, key=os.path.getsize)   # several at one level: the biggest names the most projects
    return None

def csharp_lines(files_rec):
    """cloc C# code + comment lines in code and test kinds, the corpus reforge should see."""
    lang = (files_rec or {}).get('languages', {}).get('C#') or {}
    return sum(lang.get(k, 0) for k in ('code', 'comment', 'test_code', 'test_comment'))

def add_worktree(repo, commit):
    tree = tempfile.mkdtemp(prefix='rh')
    os.rmdir(tree)
    gitx.git(repo, 'worktree', 'add', '--detach', '-f', tree, commit)
    return tree

def drop_worktree(repo, tree):
    for _ in range(3):
        gitx.git(repo, 'worktree', 'remove', '--force', tree, check=False)
        if not os.path.exists(tree): break
        shutil.rmtree(tree, ignore_errors=True); time.sleep(2)   # Windows: a lingering build node may hold a file
    gitx.git(repo, 'worktree', 'prune', check=False)

def collect(repo, date, commit, cfg, files_rec, exe, log):
    rc = cfg['roslyn']; to = rc['timeout_minutes'] * 60
    rec = {'date': date, 'commit': commit[:12], 'version': VERSION, 'reforge_version': reforge_version(exe), 'seconds': {}}
    tree = add_worktree(repo, commit)
    try:
        for f in glob.glob(os.path.join(tree, '**', 'reforge.surface-score.json'), recursive=True): os.remove(f)
        gj = os.path.join(tree, 'global.json')
        if os.path.exists(gj): os.remove(gj); rec['sdk_override'] = True
        sln = pick_solution(tree, rc['solution'])
        if not sln: rec['status'] = 'no-solution'; return rec
        rec['solution'] = os.path.relpath(sln, tree).replace('\\', '/')
        # Restore first: without project.assets.json Roslyn loads the code but not its package references,
        # which lowers reach and fan-out (on Humans, by about 15%). A restore that fails is recorded, not fatal.
        code, out, err, s = run(['dotnet', 'restore', sln, '-v', 'quiet', '-nologo', '-p:NuGetAudit=false'], tree, to)
        rec['seconds']['restore'] = s; rec['restored'] = code == 0
        if code: rec['restore_error'] = (out + err)[-800:]
        nuget = shutil.which('nuget')
        if nuget and glob.glob(os.path.join(tree, '**', 'packages.config'), recursive=True):   # pre-SDK projects restore through nuget.exe
            code, out, err, s = run([nuget, 'restore', sln, '-NonInteractive'], tree, to)
            rec['seconds']['nuget_restore'] = s; rec['nuget_restored'] = code == 0
        cov = None
        if rc['tests']:
            cov = tests(rec, tree, sln, rc, to)
            if rec.get('status'): return rec
        code, out, err, s = run([exe, 'snapshot', '--solution', sln, '--format', 'json'], tree, to); rec['seconds']['snapshot'] = s
        if code or not out.strip().startswith('{'):
            rec['status'] = 'failed'; rec['error'] = ('snapshot: ' + (err or out))[-1500:]; return rec
        snap = json.loads(out); rec['snapshot'] = {k: v for k, v in snap.items() if k not in ('commit', 'commitDate', 'solution')}
        want = csharp_lines(files_rec)
        got = (snap.get('locProd') or 0) + (snap.get('locTest') or 0)
        rec['seen'] = round(got / want, 3) if want else None
        rec['status'] = 'failed' if not got or (want and got / want < 0.2) else 'partial' if want and got / want < 0.8 else 'ok'
        if rec['status'] == 'failed': rec['error'] = f'reforge loaded {got} C# lines of {want}'; return rec
        cl = Classifier(cfg, [p for p, _, _ in gitx.tree(repo, commit)])
        if rc['by_assembly']:
            cmd = [exe, 'snapshot', '--solution', sln, '--by-assembly', '--format', 'json', '--top-files', '5']
            if not rc['score']: cmd.append('--no-score')
            if cov: cmd += ['--coverage', cov]
            code, out, err, s = run(cmd, tree, to); rec['seconds']['assembly'] = s
            if code: rec['assembly_error'] = (err or out)[-1500:]
            else: rec['assemblies'] = json.loads(out)
        if rc['health']:
            code, out, err, s = run([exe, 'health', '--solution', sln, '--top', '100000', '--format', 'json'], tree, to); rec['seconds']['health'] = s
            if code: rec['health_error'] = (err or out)[-1500:]
            else:
                types = [t for t in json.loads(out).get('results', []) if cl.kind(t['file'].replace('\\', '/')) not in ('generated', 'excluded')]
                sec = lambda t: cl.section(t['file'].replace('\\', '/'))
                c = lambda t: dict(name=t['name'], section=sec(t), file=t['file'], lines=t['lines'], methods=t['methodCount'], risk=t['score'])
                rec['top'] = dict(
                    classes=[c(t) for t in sorted(types, key=lambda t: -t['lines'])[:10]],
                    risk=[c(t) for t in sorted(types, key=lambda t: -t['score'])[:10]],
                    methods=[dict(name=f"{t['name']}.{t['maxComplexityMethod']}", section=sec(t), cyclomatic=t['maxCyclomaticComplexity'], classLines=t['lines'])
                             for t in sorted(types, key=lambda t: -t['maxCyclomaticComplexity'])[:10]])
        return rec
    finally:
        drop_worktree(repo, tree)

def tests(rec, tree, sln, rc, to):
    """dotnet build + test under dotnet-coverage. Returns a reduced Cobertura path for reforge, or None.
    Sets rec['status'] = 'failed' when the tree does not build (Roslyn needs a loadable tree, not a built
    one, but a tree that does not build under the installed SDK will not load either)."""
    code, out, err, s = run(['dotnet', 'build', sln, '-c', 'Release', '-v', 'quiet', '-nologo', '-nodeReuse:false',
                             '-p:NuGetAudit=false', '-p:RunAnalyzers=false', '-p:TreatWarningsAsErrors=false'], tree, to)
    rec['seconds']['build'] = s
    if code: rec['status'] = 'failed'; rec['error'] = ('build: ' + out + err)[-1500:]; return None
    cv = shutil.which('dotnet-coverage')
    if not cv: rec['tests'] = {'error': 'dotnet-coverage not on PATH'}; return None
    covf = os.path.join(tree, 'coverage.cobertura.xml')
    inner = f'dotnet test "{sln}" --no-build -c Release -v quiet --blame-hang-timeout 5m' + (f' --filter "{rc["test_filter"]}"' if rc['test_filter'] else '')
    code, out, err, s = run([cv, 'collect', '-f', 'cobertura', '-o', covf, inner], tree, to)
    tot = collections.Counter()
    for l in out.splitlines():
        for k, v in re.findall(r'(Failed|Passed|Skipped):\s+(\d+)', l): tot[k.lower()] += int(v)
    rec['tests'] = dict(exit=code, seconds=s, **tot); rec['seconds']['tests'] = s
    if not os.path.exists(covf): rec['tests']['error'] = (out + err)[-800:]; return None
    doc = {'assemblies': covmod.reduce(covf, keep=lambda n: not re.search(r'\.(Unit|Integration)?Tests?$', n))}
    rec['tests']['covered'], rec['tests']['lines'] = covmod.totals(doc)
    red = os.path.join(tree, 'coverage.reduced.xml'); covmod.materialize(doc, red)
    return red
