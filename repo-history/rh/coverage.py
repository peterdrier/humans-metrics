"""Coverage producer: <out>/coverage/<date>.json (+ <out>/coverage/lines/<commit>.json.gz), from the snapshot's own
test projects, in a throwaway worktree.

  discover  test projects in the snapshot's solution, read statically (rh/msbuild.py): a test host package
            (Microsoft.NET.Test.Sdk, MSTest.Sdk, IsTestProject) or a test framework plus a .Tests-style name.
            Pre-SDK projects are `legacy` (not attempted); integration/E2E/UI-automation projects, by name or by
            package (Testcontainers, Playwright, Selenium, ...), are `excluded`; coverage.include/exclude override
  build     dotnet build <sln> -c Debug once (Release is broken more often by solution configuration maps)
  test      per test project: dotnet-coverage collect (Cobertura) around dotnet test --no-build --logger trx
            --blame-hang-timeout, each with its own timeout; counts come from the TRX files (VSTest and
            Microsoft.Testing.Platform both write them), stdout only as a fallback
  reduce    the Cobertura files merged (a line covered by any test project is covered) and reduced to per-project
            line and branch coverage, attributed by path to the production section (the same sections as the
            files producer); test projects, generated code and paths outside the solution's projects are left
            out of the denominator

status: ok | partial (some projects crashed, timed out or did not build) | failed (the build failed and nothing ran)
| skipped (no solution, no test projects, only pre-SDK test projects, or a tool missing). Failing tests are data.
"""
import base64, collections, glob, gzip, json, os, re, shutil, time, xml.etree.ElementTree as ET
from . import gitx, VERSIONS, msbuild, dotnet
from . import scope as scopemod
from .classify import Classifier

TRX_NS = '{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}'
COND = re.compile(r'\((\d+)/(\d+)\)')

def _pack(bits, n):
    buf = bytearray((n + 7) // 8)
    for i in bits: buf[(i - 1) >> 3] |= 1 << ((i - 1) & 7)
    return base64.b64encode(bytes(buf)).decode()

def _unpack(s, n):
    buf = base64.b64decode(s)
    return {i for i in range(1, n + 1) if buf[(i - 1) >> 3] >> ((i - 1) & 7) & 1}

# ------------------------------------------------------------------ discovery
def discover(repo, commit, cfg, files):
    """(solution, [test project dicts]) from the snapshot's tree, no checkout."""
    sln = scopemod.pick(files, cfg['roslyn']['solution'])
    if not sln: return None, []
    projs = [p for p in scopemod.project_files(repo, commit, sln) if p.lower().endswith(('.csproj', '.vbproj', '.fsproj'))]
    raw = gitx.read_blobs(repo, [b for p, b, _ in files if msbuild.is_msbuild_file(p)])
    tree = msbuild.Tree(files, raw)
    cc = cfg['coverage']
    inc = [re.compile(x, re.I) for x in cc['include']]; exc = [re.compile(x, re.I) for x in cc['exclude']]
    pexc = [re.compile(x, re.I) for x in cc['exclude_packages']]
    out = []
    for p in projs:
        if p not in tree.blob: continue
        name = os.path.splitext(os.path.basename(p))[0]
        pj = msbuild.Project(tree, p, cc['configuration'])
        pkgs = {**msbuild.packages_config(tree, os.path.dirname(p)), **(pj.packages() if pj.ok else {})}
        is_test, runnable, fw, runner = msbuild.test_info(name, pkgs, pj)
        if not is_test: continue
        row = {'project': p, 'name': name, 'framework': fw, 'runner': runner, 'assembly': pj.prop('AssemblyName') or name}
        forced = any(r.search(name) for r in inc)
        bad_pkg = next((k for k in pkgs if any(r.search(k) for r in pexc)), None)
        if not pj.sdk: row.update(status='legacy', reason='pre-SDK project: needs Visual Studio MSBuild and vstest.console')
        elif not runnable: row.update(status='not-runnable', reason='no test host or adapter (Microsoft.NET.Test.Sdk, IsTestProject, a VSTest adapter)')
        elif not forced and any(r.search(name) for r in exc): row.update(status='excluded', reason='name matches coverage.exclude')
        elif not forced and bad_pkg: row.update(status='excluded', reason=f'references {bad_pkg}')
        out.append(row)
    return sln, out

# ------------------------------------------------------------------ results
def trx_counts(paths):
    tot = collections.Counter(); seen = False
    for p in paths:
        try: root = ET.parse(p).getroot()
        except (ET.ParseError, OSError): continue
        c = root.find(f'{TRX_NS}ResultSummary/{TRX_NS}Counters')
        if c is None: c = next((e for e in root.iter() if e.tag.endswith('Counters')), None)
        if c is None: continue
        seen = True
        g = lambda k: int(c.get(k) or 0)
        tot['total'] += g('total'); tot['passed'] += g('passed')
        tot['failed'] += g('failed') + g('error') + g('timeout') + g('aborted')
        tot['skipped'] += g('notExecuted') + g('inconclusive') + g('notRunnable')
    return dict(tot) if seen else None

def stdout_counts(text):
    """VSTest 'Failed: 1, Passed: 2, Skipped: 0, Total: 3' and MTP 'total: 3 failed: 1 succeeded: 2 skipped: 0' summaries."""
    tot = collections.Counter(); seen = False
    for line in text.splitlines():
        found = dict((k.lower(), int(v)) for k, v in re.findall(r'\b(failed|passed|succeeded|skipped|total)\s*:\s*(\d+)', line, re.I))
        if len(found) >= 3:
            seen = True
            tot['failed'] += found.get('failed', 0); tot['passed'] += found.get('passed', found.get('succeeded', 0))
            tot['skipped'] += found.get('skipped', 0); tot['total'] += found.get('total', 0)
    return dict(tot) if seen else None

def read_cobertura(path, roots, keep, acc):
    """Merge one Cobertura file into acc: {assembly: {relpath: [measured set, covered set, {line: (covered, valid)}]}}.
    roots: lowercase absolute prefixes of the worktree; keep(relpath) -> bool."""
    try: root = ET.parse(path).getroot()
    except (ET.ParseError, OSError): return False
    for pkg in root.iter('package'):
        asm = pkg.get('name') or ''
        for cls in pkg.iter('class'):
            fn = (cls.get('filename') or '').replace('/', '\\')
            low = fn.lower()
            pre = next((r for r in roots if low.startswith(r)), None)
            if not pre: continue
            rel = fn[len(pre):].lstrip('\\').replace('\\', '/')
            if not keep(rel): continue
            f = acc.setdefault(asm, {}).setdefault(rel, [set(), set(), {}])
            for line in cls.iter('line'):
                try: n = int(line.get('number')); h = int(line.get('hits') or 0)
                except (TypeError, ValueError): continue
                f[0].add(n)
                if h > 0: f[1].add(n)
                if (line.get('branch') or '').lower() == 'true':
                    m = COND.search(line.get('condition-coverage') or '')
                    if m:
                        cov, val = int(m.group(1)), int(m.group(2)); old = f[2].get(n, (0, val))
                        f[2][n] = (max(old[0], cov), max(old[1], val))
    return True

def summarize(acc, cl, asm_exclude):
    """(totals, projects) from the merged accumulator; sections come from the classifier, like the files producer."""
    proj = collections.defaultdict(lambda: collections.Counter())
    names = collections.defaultdict(set)
    for asm, files in acc.items():
        if any(r.search(asm) for r in asm_exclude): continue
        for rel, (m, c, br) in files.items():
            sec = cl.section(rel)
            if any(r.search(sec) for r in asm_exclude): continue
            p = proj[sec]; names[sec].add(asm)
            p['lines_valid'] += len(m); p['lines_covered'] += len(c & m); p['files'] += 1
            p['branches_valid'] += sum(v for _, v in br.values()); p['branches_covered'] += sum(min(c_, v) for c_, v in br.values())
    tot = collections.Counter()
    out = {}
    for sec, p in sorted(proj.items()):
        tot.update(p)
        out[sec] = {**{k: p[k] for k in ('lines_covered', 'lines_valid', 'branches_covered', 'branches_valid', 'files')},
                    'line_rate': round(p['lines_covered'] / p['lines_valid'], 4) if p['lines_valid'] else None,
                    'branch_rate': round(p['branches_covered'] / p['branches_valid'], 4) if p['branches_valid'] else None,
                    'assemblies': sorted(names[sec])}
    totals = {k: tot[k] for k in ('lines_covered', 'lines_valid', 'branches_covered', 'branches_valid')}
    totals['line_rate'] = round(tot['lines_covered'] / tot['lines_valid'], 4) if tot['lines_valid'] else None
    totals['branch_rate'] = round(tot['branches_covered'] / tot['branches_valid'], 4) if tot['branches_valid'] else None
    return totals, out

def save_lines(acc, path, asm_exclude):
    doc = {'format': 1, 'assemblies': {}}
    for asm, files in acc.items():
        if any(r.search(asm) for r in asm_exclude): continue
        d = {}
        for rel, (m, c, _) in files.items():
            if not m: continue
            n = max(m); d[rel] = {'n': n, 'm': _pack(m, n), 'c': _pack(c & m, n)}
        if d: doc['assemblies'][asm] = d
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with gzip.open(tmp, 'wt', encoding='utf-8') as f: json.dump(doc, f, separators=(',', ':'))
    os.replace(tmp, path)

def materialize(lines_path, out_xml):
    """A minimal Cobertura (package = assembly, line hits 0/1) for `reforge snapshot --by-assembly --coverage`."""
    with gzip.open(lines_path, 'rt', encoding='utf-8') as f: doc = json.load(f)
    cov = ET.Element('coverage', {'version': 'repo-history'}); pkgs = ET.SubElement(cov, 'packages')
    for asm, files in doc['assemblies'].items():
        p = ET.SubElement(pkgs, 'package', {'name': asm}); cs = ET.SubElement(p, 'classes')
        for fn, e in files.items():
            c = ET.SubElement(cs, 'class', {'name': fn, 'filename': fn}); ls = ET.SubElement(c, 'lines')
            m = _unpack(e['m'], e['n']); hit = _unpack(e['c'], e['n'])
            for n in sorted(m): ET.SubElement(ls, 'line', {'number': str(n), 'hits': '1' if n in hit else '0'})
    ET.ElementTree(cov).write(out_xml, encoding='utf-8', xml_declaration=True)
    return out_xml

def _tail(text, n=1500):
    errs = [l.strip() for l in text.splitlines() if re.search(r'\berror\b|exception|failed', l, re.I)]
    t = '\n'.join(dict.fromkeys(errs)) or text
    return t[-n:]

# ------------------------------------------------------------------ run
def collect(repo, date, commit, cfg, out_dir, log):
    cc = cfg['coverage']; t_all = time.time()
    rec = {'date': date, 'commit': commit[:12], 'version': VERSIONS['coverage'], 'configuration': cc['configuration'], 'seconds': {}}
    files = gitx.tree(repo, commit)
    sln, tps = discover(repo, commit, cfg, files)
    rec['solution'] = sln; rec['test_projects'] = tps
    runnable = [t for t in tps if 'status' not in t]
    def skip(reason):
        rec.update(status='skipped', reason=reason); rec['seconds']['total'] = round(time.time() - t_all); return rec
    if not sln: return skip('no solution')
    if not tps: return skip('no test projects')
    if not runnable:
        kinds = collections.Counter(t['status'] for t in tps)
        return skip('only pre-SDK test projects' if set(kinds) == {'legacy'} else f'no runnable test projects ({", ".join(f"{k} {n}" for k, n in kinds.items())})')
    cv = shutil.which('dotnet-coverage')
    if not shutil.which('dotnet'): return skip('dotnet not on PATH')
    if not cv: return skip('dotnet-coverage not on PATH (dotnet tool install --global dotnet-coverage)')
    rec['tool'] = f"dotnet-coverage {dotnet.tool_version([cv, '--version'])}"
    env = {**dotnet.ENV, 'DOTNET_ROLL_FORWARD': 'Major'}   # old netcoreapp test hosts run on the installed runtime
    t = time.time(); tree = dotnet.add_worktree(repo, commit); rec['seconds']['worktree'] = round(time.time() - t)
    try:
        if dotnet.neutralize(tree): rec['sdk_override'] = True
        rec['sdk'] = dotnet.tool_version(['dotnet', '--version'])
        sln_abs = os.path.join(tree, sln)
        build_cmd = ['dotnet', 'build', sln_abs, '-c', cc['configuration'], '-v', 'quiet', '-nologo', '-nodeReuse:false',
                     '-p:NuGetAudit=false', '-p:RunAnalyzers=false', '-p:TreatWarningsAsErrors=false', '-p:UseSharedCompilation=false']
        code, out, err, s = dotnet.run(build_cmd, tree, cc['build_timeout_minutes'] * 60, env)
        rec['seconds']['build'] = s
        if code and re.search(r"'field' is a keyword|CS9258|CS9273", out + err):
            # LangVersion latest/preview on an old tree meets a newer compiler's keywords: build as C# 13 instead
            build_cmd = build_cmd + ['-p:LangVersion=13.0']
            code, out, err, s2 = dotnet.run(build_cmd, tree, cc['build_timeout_minutes'] * 60, env)
            rec['seconds']['build'] += s2; rec['lang_version_override'] = '13.0'
        rec['build'] = {'exit': code, 'error': _tail(out + err) if code else None}
        if code: log(f'  coverage: build failed ({s}s); running the test projects that did build')
        res = os.path.join(tree, '.rh-coverage'); os.makedirs(res, exist_ok=True)
        to = cc['project_timeout_minutes'] * 60
        cobs = []
        tot = collections.Counter()
        for i, tp in enumerate(runnable):
            rdir = os.path.join(res, str(i)); os.makedirs(rdir, exist_ok=True)
            cob = os.path.join(res, f'{i}.cobertura.xml')
            proj_abs = os.path.join(tree, tp['project'])
            built = lambda: sorted(p for p in glob.glob(os.path.join(os.path.dirname(proj_abs), 'bin', cc['configuration'], '**', tp['assembly'] + '.dll'),
                                                          recursive=True) if os.sep + 'ref' + os.sep not in p)
            if tp['runner'] in ('vstest-dll', 'mtp'):
                dlls = built()
                if not dlls:
                    tp.update(status='not-built', exit=None, seconds=0, error='no built test assembly found')
                    log(f"  coverage: {tp['name']} not-built"); continue
            if tp['runner'] == 'vstest-dll':
                inner = ['dotnet', 'vstest', *dlls, '--logger:trx', f'--ResultsDirectory:{rdir}']
                if cc['filter']: inner.append(f"--TestCaseFilter:{cc['filter']}")
            elif tp['runner'] == 'mtp':   # the test application itself (one per target framework; the newest wins)
                inner = ['dotnet', 'exec', dlls[-1], '--results-directory', rdir, '--report-trx']
            else:
                # VSTest mode with the Microsoft.Testing.Platform bridge off (the .NET 10 SDK refuses the bridge in VSTest mode)
                inner = ['dotnet', 'test', proj_abs, '--no-build', '-c', cc['configuration'], '--logger', 'trx', '--results-directory', rdir,
                         '--blame-hang-timeout', cc['hang_timeout'], '-p:IsTestingPlatformApplication=false', '-p:TestingPlatformDotnetTestSupport=false']
                if cc['filter']: inner += ['--filter', cc['filter']]
            t0 = time.time()
            code, out, err, s = dotnet.run([cv, 'collect', '-f', 'cobertura', '-o', cob, subprocess_line(inner)], tree, to, env)
            if tp['runner'] == 'mtp' and re.search(r"unknown option|'--report-trx'", out + err, re.I):   # no TRX extension: counts from stdout
                code, out, err, s2 = dotnet.run([cv, 'collect', '-f', 'cobertura', '-o', cob, subprocess_line(inner[:-1])], tree, to, env); s += s2
            trx = [p for p in glob.glob(os.path.join(rdir, '**', '*.trx'), recursive=True)] + \
                  [p for p in glob.glob(os.path.join(os.path.dirname(proj_abs), 'bin', '**', 'TestResults', '**', '*.trx'), recursive=True)
                   if os.path.getmtime(p) >= t0 - 1]
            counts = trx_counts(trx) or stdout_counts(out) or {}
            tp.update({'exit': code, 'seconds': s, **{k: counts.get(k, 0) for k in ('passed', 'failed', 'skipped', 'total')},
                       'results': 'trx' if trx else 'stdout' if counts else None})
            if code == -1: tp['status'] = 'timeout'
            elif code == 0: tp['status'] = 'ok'
            elif counts.get('failed'): tp['status'] = 'tests-failed'
            elif re.search(r'not (been )?built|does not exist|could not find|MSB1009|The test source file .* was not found', out + err, re.I): tp['status'] = 'not-built'
            else: tp['status'] = 'crashed'
            if tp['status'] not in ('ok', 'tests-failed'): tp['error'] = _tail(out + err, 800)
            if os.path.exists(cob): cobs.append(cob)
            tot.update({k: counts.get(k, 0) for k in ('passed', 'failed', 'skipped', 'total')})
            log(f"  coverage: {tp['name']} {tp['status']} {tp.get('passed', 0)} passed {tp.get('failed', 0)} failed ({s}s)")
        rec['seconds']['tests'] = sum(t.get('seconds', 0) for t in runnable)
        rec['tests'] = {'projects': len(runnable), **{k: tot.get(k, 0) for k in ('passed', 'failed', 'skipped', 'total')}}
        t = time.time()
        dirs = scopemod.project_dirs(repo, commit, sln) if cfg['classify'].get('scope') == 'solution' else None
        cl = Classifier(cfg, [p for p, _, _ in files], dirs)
        keep = lambda rel: cl.kind(rel) == 'code' and rel.lower().endswith(('.cs', '.vb', '.fs', '.cshtml', '.razor'))
        roots = sorted({(r.lower().rstrip('\\') + '\\') for r in (tree.replace('/', '\\'), os.path.realpath(tree).replace('/', '\\'))}, key=len, reverse=True)
        acc = {}
        for cob in cobs: read_cobertura(cob, roots, keep, acc)
        asm_ex = [re.compile(x, re.I) for x in cc['assembly_exclude']]
        rec['coverage'], rec['projects'] = summarize(acc, cl, asm_ex)
        if acc:
            lp = os.path.join(out_dir, 'lines', f'{commit[:12]}.json.gz'); save_lines(acc, lp, asm_ex)
            rec['lines_file'] = os.path.relpath(lp, out_dir).replace('\\', '/')
        rec['seconds']['reduce'] = round(time.time() - t)
        bad = [t for t in runnable if t['status'] in ('timeout', 'crashed', 'not-built')]
        ran = [t for t in runnable if t['status'] in ('ok', 'tests-failed')]
        if not ran: rec['status'] = 'failed'; rec['error'] = (rec['build'].get('error') or (bad[0].get('error') if bad else '') or 'no test project ran')[-1500:]
        elif bad or code_failed(rec): rec['status'] = 'partial'
        else: rec['status'] = 'ok'
        return rec
    finally:
        rec['seconds']['total'] = round(time.time() - t_all)
        dotnet.drop_worktree(repo, tree)

def code_failed(rec):
    return bool(rec.get('build', {}).get('exit'))

def subprocess_line(args):
    """One command line for dotnet-coverage's <command> argument."""
    import subprocess
    return subprocess.list2cmdline(args)
