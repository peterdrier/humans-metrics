"""Static page per repo: <out>/site/{index.html, app.js, style.css, data/*.json}, plus a portfolio page over many.

The page fetches its data (no inlining), so serve it: python -m http.server -d <out>/site.

data/
  meta.json      name, span, refs per period, timeline events, Roslyn availability, latest languages
  series.json    one row per snapshot: files totals, languages, frameworks, churn, Roslyn solution row
  sections.json  {section: {date: [code tok, test tok, code lines, test lines, comment, code, churn lines, commits]}}
  projects.json  per-project Roslyn rows over time: {dates, cols, data: {project: [row|null per date]}, latest, coverage}
  top.json       latest Roslyn top classes / methods / risk
  extras.json    newer producer fields (coverage, references, packages, hygiene, who, prs, hotspots, bus factor,
                 age, surface by rule, health, cycle suggestions), normalized; a key is absent when no record has it
summary.json     one row for the portfolio page

The _norm helpers accept the shapes listed in their docstrings, since some producer fields are newer than this
module. Nothing here estimates a number: a missing value stays null and the page shows a dash.
"""
import collections, datetime as dt, glob, json, os, re, shutil
from . import roslyn
from . import VERSIONS, current as _current

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KINDS = ['code', 'test', 'docs', 'other', 'generated']
OK = ('ok', 'partial')

# Per-project columns shipped in projects.json, in this order. Missing fields stay null.
PCOLS = ['scoreTotal', 'scoreImplementation', 'scoreSurface', 'sectionSizeCharge', 'classSizeCharge', 'testScore',
         'locProd', 'testLoc', 'files', 'testFiles', 'classes', 'interfaces', 'methods', 'testMethods', 'testMethodsPerClass',
         'testTokenRatio', 'cyclomaticAvg', 'cyclomaticP95', 'cyclomaticMax', 'cognitiveAvg', 'cognitiveP95', 'cognitiveMax',
         'maxClassLoc', 'maxClassLocName', 'exportedTypes', 'internalTypes', 'exportedReadMethods', 'exportedWriteMethods',
         'internalReadMethods', 'internalWriteMethods', 'exportedTypesUnusedExternally', 'exportedMethodsUnusedExternally',
         'exportedWriteMethodsUnusedExternally', 'coveragePercent', 'coverageCovered', 'coverageTotal']
# Composition roots and wiring files: high reach by design, so "most entangled file" skips them (and fanOut <= 1).
WIRING = re.compile(r'(^|/)(Program|Startup|Global\.asax|AssemblyInfo)\.cs$|Bootstrapper|ServiceCollectionExtensions|'
                    r'DependencyInjection|ServiceRegistration|Registrations?\.cs$|Module\.cs$|CompositionRoot', re.I)

def _load(d):
    out = {}
    for p in sorted(glob.glob(os.path.join(d, '*.json'))):
        try:
            with open(p, encoding='utf-8') as f: r = json.load(f)
            out[r.get('date') or os.path.basename(p)[:-5]] = r
        except (OSError, json.JSONDecodeError, AttributeError): pass
    return out

def family(tfm):
    t = tfm.lower()
    if re.fullmatch(r'net[1-4]\d*', t) or re.fullmatch(r'v?[1-4](\.\d+)*', t): return '.NET Framework'
    m = re.fullmatch(r'netcoreapp(\d+\.\d+)', t)
    if m: return f'.NET Core {m.group(1)}'
    if t.startswith('netstandard'): return '.NET Standard'
    m = re.match(r'net(\d+)\.\d+', t)
    if m: return f'.NET {m.group(1)}'
    return 'other'

def _dump(path, v):
    with open(path, 'w', encoding='utf-8') as f: json.dump(v, f, separators=(',', ':')); f.write('\n')

def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

def _r(v, n=3):
    return round(v, n) if isinstance(v, float) else v

def _cfg(out):
    """The run's merged config (run.json), else config.toml, else {}. Read only for refs, events and the section strip."""
    try:
        with open(os.path.join(out, 'run.json'), encoding='utf-8') as f: run = json.load(f)
        return run.get('config') or {}, run.get('ref')
    except (OSError, json.JSONDecodeError): pass
    try:
        import tomllib
        with open(os.path.join(out, 'config.toml'), 'rb') as f: c = tomllib.load(f)
        return c, c.get('ref')
    except (OSError, ValueError, ImportError): return {}, None

def _ref_for(cfg, ref, date):
    """The ref a snapshot walked: the first ref_until entry covering the date, else the run's ref (as schedule.plan picks it)."""
    return next((str(o.get('ref')) for o in cfg.get('ref_until') or [] if date <= str(o.get('until'))), ref or cfg.get('ref') or None)

def _back(dates, i, weeks=None, n=None):
    """Index of the snapshot n steps before i, or of the newest one at least `weeks` weeks (less 3 days) before dates[i]."""
    if n is not None: return i - n if i - n >= 0 else None
    cut = (dt.date.fromisoformat(dates[i]) - dt.timedelta(days=7 * weeks - 3)).isoformat()
    return max((k for k, d in enumerate(dates) if d <= cut), default=None)

# ---------- normalizers for fields newer producers add
def _frac(v):
    v = _num(v)
    if v is None: return None
    return v / 100 if v > 1.0001 else v

def _cov(d):
    """Coverage in any usual spelling -> {line, branch (0..1), linesCovered, linesTotal, branchesCovered, branchesTotal}.
    Accepts line/line_rate/lineRate/linePct/percent, lines_covered+lines_total, covered+lines, and the branch equivalents."""
    if not isinstance(d, dict): return None
    g = lambda *ks: next((d[k] for k in ks if _num(d.get(k)) is not None), None)
    lc, lt = g('lines_covered', 'linesCovered', 'covered', 'coveredLines'), g('lines_total', 'lines_valid', 'linesTotal', 'lines', 'measured', 'totalLines', 'linesValid')
    bc, bt = g('branches_covered', 'branchesCovered', 'coveredBranches'), g('branches_total', 'branches_valid', 'branchesTotal', 'branches', 'branchesValid')
    line = _frac(g('line', 'line_rate', 'lineRate', 'linePct', 'line_pct', 'percent', 'coveragePercent'))
    if line is None and lc is not None and lt: line = lc / lt
    branch = _frac(g('branch', 'branch_rate', 'branchRate', 'branchPct', 'branch_pct'))
    if branch is None and bc is not None and bt: branch = bc / bt
    if line is None and branch is None: return None
    return {'line': _r(line, 4), 'branch': _r(branch, 4), 'linesCovered': lc, 'linesTotal': lt, 'branchesCovered': bc, 'branchesTotal': bt}

def _tests(d):
    if not isinstance(d, dict): return None
    out = {k: _num(d.get(k)) for k in ('passed', 'failed', 'skipped', 'total', 'seconds')}
    return out if any(v is not None for v in out.values()) else None

def _named(v, keys=('name', 'project', 'assembly', 'section', 'id')):
    """{name: obj} or [{name: ..}] -> {name: obj}."""
    if isinstance(v, dict): return v
    out = {}
    for x in v if isinstance(v, list) else []:
        if isinstance(x, dict):
            n = next((x[k] for k in keys if isinstance(x.get(k), str)), None)
            if n: out[n] = x
    return out

def _pname(p):
    b = str(p).replace('\\', '/').rstrip('/').rsplit('/', 1)[-1]
    return re.sub(r'\.(cs|vb|fs)proj$', '', b, flags=re.I)

def _norm_coverage(rec, strip):
    """coverage/<date>.json (rh/coverage.py): {status, reason, coverage: {line_rate, branch_rate, lines_covered, lines_valid, ..},
    projects: {section: {same, files, assemblies}}, tests: {projects, passed, failed, skipped, total}, seconds: {tests, ..},
    test_projects: [{name, status}]}. Older spellings (solution|totals|summary, assemblies, a list of named rows) still read."""
    s = next((rec[k] for k in ('coverage', 'solution', 'totals', 'summary') if isinstance(rec.get(k), dict)), rec)
    projs = {}
    for n, v in _named(rec.get('projects') or rec.get('assemblies')).items():
        c = _cov(v)
        if c: projs[strip(_pname(n))] = c
    t = _tests(rec.get('tests') if isinstance(rec.get('tests'), dict) else rec)
    sec = rec.get('seconds') if isinstance(rec.get('seconds'), dict) else {}
    if t is not None and t.get('seconds') is None and _num(sec.get('tests')) is not None: t['seconds'] = sec['tests']
    tp = collections.Counter(x.get('status') or '?' for x in rec.get('test_projects') or [] if isinstance(x, dict))
    return {'solution': _cov(s), 'projects': projs, 'tests': t, 'status': rec.get('status'),
            'reason': (rec.get('reason') or rec.get('error') or '')[:300] or None, 'testProjects': dict(tp) or None}

def _edges(refs, strip):
    """dotnet.references: [{from,to}] | [[from,to]] | {project: [refs]} | {edges: [...]} -> [[from, to]] (project names)."""
    out = set()
    if isinstance(refs, dict):
        if isinstance(refs.get('edges'), list): return _edges(refs['edges'], strip)
        for a, bs in refs.items():
            for b in bs if isinstance(bs, list) else []: out.add((strip(_pname(a)), strip(_pname(b))))
    elif isinstance(refs, list):
        for e in refs:
            if isinstance(e, dict): a, b = e.get('from') or e.get('source'), e.get('to') or e.get('target')
            elif isinstance(e, (list, tuple)) and len(e) >= 2: a, b = e[0], e[1]
            else: continue
            if a and b: out.add((strip(_pname(a)), strip(_pname(b))))
    return [list(e) for e in sorted(out)]

def _packages(pk):
    """dotnet.packages: {id: {versions|version, projects}} | {id: [versions]} | {id: version} | [{id|name, version, project}]
    | {packages: ...} -> {id: {versions: [..], projects: n|None}}."""
    out = {}
    if isinstance(pk, dict):
        if isinstance(pk.get('items'), dict): return _packages(pk['items'])   # rh/files.py: {distinct, multi_version, items: {id: {versions: {v: n}, projects}}}
        if isinstance(pk.get('packages'), (list, dict)): return _packages(pk['packages'])
        for i, v in pk.items():
            if isinstance(v, dict):
                vs = v.get('versions') or ([v['version']] if v.get('version') else [])
                pr = v.get('projects')
                out[i] = {'versions': sorted({str(x) for x in vs}), 'projects': len(pr) if isinstance(pr, list) else _num(pr)}
            elif isinstance(v, list): out[i] = {'versions': sorted({str(x) for x in v}), 'projects': None}
            elif isinstance(v, str): out[i] = {'versions': [v], 'projects': None}
    elif isinstance(pk, list):
        acc = collections.defaultdict(lambda: [set(), set()])
        for x in pk:
            if not isinstance(x, dict): continue
            i = x.get('id') or x.get('name') or x.get('package')
            if not i: continue
            if x.get('version'): acc[i][0].add(str(x['version']))
            if x.get('project'): acc[i][1].add(x['project'])
        out = {i: {'versions': sorted(v), 'projects': len(p) or None} for i, (v, p) in acc.items()}
    return out

def _truthy(v):
    if isinstance(v, bool): return v
    if isinstance(v, str): return v.strip().lower() in ('true', 'enable', 'enabled', 'yes', '1', 'all', 'warnings', 'annotations')
    return bool(v) if v is not None else None

def _hygiene(h, strip):
    """dotnet.hygiene: {project: {setting: value}} | [{project, setting: value}] | {projects: ...} -> {project: {setting: scalar}}."""
    if isinstance(h, dict) and isinstance(h.get('projects'), (dict, list)): h = h['projects']
    rows = {}
    for n, v in _named(h).items():
        if isinstance(v, dict): rows[strip(_pname(n))] = {k: x for k, x in v.items() if k not in ('name', 'project', 'path') and not isinstance(x, (dict, list))}
    return rows

def _numdict(d):
    if not isinstance(d, dict): return None
    out = {k: _num(v) for k, v in d.items() if _num(v) is not None}
    return out or None

def _shares(d):
    """churn.who: {human|bot|ai: {commits, added, deleted}, models, tools} (rh/churn.py), or {human, bot, ai: n},
    optionally under 'commits' -> {k: commits}."""
    if isinstance(d, dict) and isinstance(d.get('commits'), dict): d = d['commits']
    if isinstance(d, dict) and any(isinstance(d.get(k), dict) for k in ('human', 'bot', 'ai')):
        return {k: _num(d[k].get('commits')) for k in ('human', 'bot', 'ai') if isinstance(d.get(k), dict) and _num(d[k].get('commits')) is not None} or None
    return _numdict(d)

def _bus(v):
    """churn.bus_factor: {weeks, overall: {authors, bus_factor, top_share}, sections: {s: {same}}} -> {value, by, weeks, authors, topShare}."""
    if isinstance(v, dict) and isinstance(v.get('overall'), dict):
        o = v['overall']
        by = {s: _num(x.get('bus_factor')) for s, x in (v.get('sections') or {}).items() if isinstance(x, dict)}
        return {'value': _num(o.get('bus_factor')), 'by': by or None, 'weeks': v.get('weeks'), 'authors': _num(o.get('authors')), 'topShare': _num(o.get('top_share'))}
    return _scalar_or_map(v, 'solution', 'value', 'repo', 'total')

def _byrule(v):
    """surface byRule: {rule: n} or [{rule|name, total|score|points}] -> {rule: n}."""
    if isinstance(v, list):
        return {str(x.get('rule') or x.get('name') or x.get('id')): _num(next((x[k] for k in ('total', 'score', 'points', 'value') if _num(x.get(k)) is not None), None))
                for x in v if isinstance(x, dict) and (x.get('rule') or x.get('name') or x.get('id'))} or None
    if isinstance(v, dict):
        return {k: _num(x) if _num(x) is not None else _num(next((x[j] for j in ('total', 'score', 'points') if isinstance(x, dict) and _num(x.get(j)) is not None), None))
                for k, x in v.items()} or None
    return None

def _health(hv, strip):
    """roslyn.health (rh/roslyn.py health_detail): {types, risk_histogram: [10], coupling: {avg_dependencies, avg_dependents,
    avg_instability, max_dependents: {name, file, count}}, cohesion: {avg, low_share, types_measured},
    sections: {s: {types, mean_risk, high_risk, avg_instability, avg_cohesion}}, files: {path: [maxCyclomatic, lines, risk]}}.
    Any other shape: scalars, {bucket: n} maps and record lists, read generically."""
    if not isinstance(hv, dict): return None
    if 'risk_histogram' in hv or 'coupling' in hv:
        cp, ch = hv.get('coupling') or {}, hv.get('cohesion') or {}
        sc = {'types': hv.get('types'), 'avg dependencies': cp.get('avg_dependencies'), 'avg dependents': cp.get('avg_dependents'),
              'avg instability': cp.get('avg_instability'), 'avg cohesion': ch.get('avg'), 'low-cohesion share': ch.get('low_share')}
        sc = {k: _num(v) for k, v in sc.items() if _num(v) is not None}
        h = hv.get('risk_histogram')
        maps = {'types by risk score': {f'{10 * i}–{10 * i + 9 if i < 9 else 100}': n for i, n in enumerate(h)}} if isinstance(h, list) and len(h) == 10 else {}
        tables = {}
        secs = [{'section': strip(k), **{j: _r(x.get(j)) for j in ('types', 'mean_risk', 'high_risk', 'avg_instability', 'avg_cohesion')}}
                for k, x in (hv.get('sections') or {}).items() if isinstance(x, dict)]
        if secs: tables['sections by mean risk'] = sorted(secs, key=lambda x: -(x['mean_risk'] or 0))[:15]
        fl = [{'file': f, 'risk': v[2], 'max cyclomatic': v[0], 'lines': v[1]} for f, v in (hv.get('files') or {}).items() if isinstance(v, list) and len(v) >= 3]
        if fl: tables['riskiest files'] = sorted(fl, key=lambda x: (-(x['risk'] or 0), -(x['max cyclomatic'] or 0)))[:15]
        md = cp.get('max_dependents')
        if isinstance(md, dict) and md.get('name'): tables['most depended-on type'] = [{'type': md.get('name'), 'file': md.get('file'), 'dependents': md.get('count')}]
        return {'scalars': sc or None, 'maps': maps, 'tables': tables}
    return {'scalars': _numdict(hv), 'maps': {k: _numdict(v) for k, v in hv.items() if _numdict(v)},
            'tables': {k: _rows(v, 15) for k, v in hv.items() if _rows(v, 15)}}

def _scalar_or_map(v, *keys):
    """A number, or {<one of keys>: n, sections|projects|by_section: {name: n}} -> {value, by}."""
    if _num(v) is not None: return {'value': v}
    if isinstance(v, dict):
        out = {'value': next((_num(v.get(k)) for k in keys if _num(v.get(k)) is not None), None)}
        m = next((v[k] for k in ('sections', 'projects', 'by_section', 'bySection') if isinstance(v.get(k), dict)), None)
        if m: out['by'] = {s: _num(x) if _num(x) is not None else _num(x.get('value')) if isinstance(x, dict) else None for s, x in m.items()}
        if out['value'] is None and not out.get('by') and _numdict(v): out['by'] = _numdict(v)
        return out if out['value'] is not None or out.get('by') else None
    return None

def _rows(v, limit=25):
    """A list of flat records for a generic table (hotspots, cycle suggestions); also under items/results/files/suggestions/top."""
    if isinstance(v, dict):
        v = next((v[k] for k in ('items', 'results', 'files', 'suggestions', 'top', 'cuts') if isinstance(v.get(k), list)), None)
    if not isinstance(v, list): return None
    out = [{k: _r(x) for k, x in r.items() if not isinstance(x, (dict, list))} for r in v[:limit] if isinstance(r, dict)]
    return out or None

# ---------- build
# Status codes per snapshot and step, oldest first: d done, p partial, f failed, s skipped, o outdated (an older
# producer version or another reforge), . pending, w working on it now, - not scheduled (coverage.every), x not tried
# (the step stopped after repeated failures).
def _progress(out, cfg, F, C, R, COV):
    try:
        with open(os.path.join(out, 'progress.json'), encoding='utf-8') as fh: pg = json.load(fh)
    except (OSError, ValueError): pg = {}
    plan = [tuple(x) for x in pg.get('plan') or []] or [(d, F[d].get('commit')) for d in sorted(F)]
    if not plan: return None
    pin = pg.get('reforge') or (cfg.get('roslyn') or {}).get('reforge_version')
    every = max(1, int(pg.get('every') or (cfg.get('coverage') or {}).get('every') or 1))
    steps = pg.get('steps') or ['files', 'churn', 'coverage', 'roslyn']
    cur = pg.get('current') or {}
    running = pg.get('state') == 'running'
    stopped = pg.get('stopped') or {}
    def st(step, recs, i, d, commit):
        r = recs.get(d)
        if running and cur.get('date') == d and cur.get('step') == step: return 'w'
        if r and r.get('commit') == (commit or '')[:12] and _current(r, step) and (step != 'roslyn' or not pin or r.get('reforge_version') == pin):
            s = r.get('status')
            return {'ok': 'd', None: 'd', 'partial': 'p', 'failed': 'f', 'no-solution': 'f', 'skipped': 's'}.get(s, 'd')
        if step == 'coverage' and not (i % every == 0 or i == len(plan) - 1): return '-'
        if stopped.get(step): return 'x' if not r else 'o'
        return 'o' if r else '.'
    recs = {'files': F, 'churn': C, 'coverage': COV, 'roslyn': R}
    cells = {s: ''.join(st(s, recs[s], i, d, c) for i, (d, c) in enumerate(plan)) for s in steps if s in recs}
    # time per snapshot for the slow steps, from the last few records that ran on this machine
    def secs(recs, key):
        v = [((r.get('seconds') or {}).get(key) if key else sum(x for x in (r.get('seconds') or {}).values() if isinstance(x, (int, float))))
             for d, r in sorted(recs.items())[-8:] if not r.get('reused_from')]
        v = [x for x in v if x]
        return sum(v) / len(v) if v else None
    per = {'roslyn': secs(R, None), 'coverage': secs(COV, 'total')}
    left = 0
    for s, sec in per.items():
        if s in cells and sec: left += sec * sum(1 for ch in cells[s] if ch in '.ow')
    return {'state': pg.get('state') or ('done' if all('.' not in v and 'w' not in v for v in cells.values()) else None),
            'pid': pg.get('pid'), 'started': pg.get('started'), 'updated': pg.get('updated'), 'current': cur or None,
            'error': pg.get('error'), 'stopped': stopped, 'reforge': pin, 'every': every,
            'dates': [d for d, _ in plan], 'cells': cells, 'secondsPerSnapshot': per, 'secondsLeft': round(left) if left else 0}

def build(out, name):
    F, C, R = (_load(os.path.join(out, d)) for d in ('files', 'churn', 'roslyn'))
    COV = _load(os.path.join(out, 'coverage'))
    if not F: raise SystemExit(f'no records in {out}/files')
    cfg, run_ref = _cfg(out)
    sx = (cfg.get('sections') or {}).get('strip') or ''
    srx = re.compile(sx) if sx else None
    strip = (lambda s: srx.sub('', s) or s) if srx else (lambda s: s)
    dates = sorted(F)
    series = []
    ext = collections.defaultdict(dict)   # newer fields: key -> {date: normalized value}
    for d in dates:
        f, c, r = F[d], C.get(d, {}), R.get(d)
        t = f.get('totals') or {}; dn = f.get('dotnet') or {}
        fam = collections.Counter()
        for tfm, n in (dn.get('frameworks') or {}).items(): fam[family(tfm)] += n
        langs = {}
        for lg, v in (f.get('languages') or {}).items():
            lr = [v.get('code', 0), v.get('test_code', 0), v.get('tokens', 0), v.get('test_tokens', 0)]
            if any(lr): langs[lg] = lr
        row = {'date': d, 'commit': f.get('commit'), 'ref': f.get('ref') or _ref_for(cfg, run_ref, d),
               'kinds': {k: {x: t.get(k, {}).get(x, 0) for x in ('files', 'lines', 'code', 'comment', 'blank', 'bytes', 'tokens')} for k in KINDS},
               'tokensMissing': f.get('tokens_missing', 0), 'cloc': f.get('cloc'), 'langs': langs,
               'projects': dn.get('projects'), 'sdkStyle': dn.get('sdk_style'), 'legacy': dn.get('legacy'), 'families': dict(fam),
               'frameworks': dn.get('frameworks') or {}, 'packagesConfig': dn.get('packages_config'),
               'churn': {k: c.get(k) for k in ('days', 'commits', 'merges', 'authors', 'added', 'deleted', 'files', 'net_added', 'net_deleted',
                                              'generated_added', 'generated_deleted')} if c else None,
               'roslyn': None}
        if r:
            # recompute seen from this snapshot's files record, so older records get the 'C# Generated' fix too
            _want = roslyn.csharp_lines(f); _snap = r.get('snapshot') or {}
            _got = (_snap.get('locProd') or 0) + (_snap.get('locTest') or 0)
            seen = round(_got / _want, 3) if _want and _got else r.get('seen')
            rr = {'status': r.get('status'), 'seen': seen, 'reforge': r.get('reforge_version'), 'solution': r.get('solution'),
                  'error': (r.get('error') or '')[:300], 'assemblyError': (r.get('assembly_error') or '')[:200] or None,
                  'restored': r.get('restored'), 'sdkOverride': r.get('sdk_override'), 'reusedFrom': r.get('reused_from'),
                  'seconds': r.get('seconds') or {}, **(r.get('snapshot') or {})}
            asm = r.get('assemblies') or []
            sol = next((x for x in asm if x.get('section') == '(solution)'), None)
            if sol: rr.update({k: sol.get(k) for k in ('scoreTotal', 'scoreImplementation', 'scoreSurface', 'sectionSizeCharge', 'classSizeCharge',
                                                      'methods', 'testMethods', 'exportedTypes', 'exportedTypesUnusedExternally',
                                                      'exportedMethodsUnusedExternally', 'cognitiveAvg', 'cognitiveP95', 'cognitiveMax')})
            lf = [x['loadFailures'] for x in asm if _num(x.get('loadFailures')) is not None]
            rlf = r.get('load_failures') if isinstance(r.get('load_failures'), list) else None   # [{project, reason}] from reforge's stderr
            rr['loadFailures'] = max(lf) if lf else len(rlf) if rlf is not None else None
            names = next((x[k] for x in asm for k in ('loadFailureProjects', 'loadFailedProjects', 'loadFailureNames', 'failedProjects')
                          if isinstance(x.get(k), list)), None)
            if names is None and rlf: names = [f"{_pname(x.get('project'))}: {x.get('reason')}" if isinstance(x, dict) else x for x in rlf]
            if names: rr['loadFailureNames'] = [str(n)[:200] for n in names][:50]
            _sn = r.get('snapshot') or {}
            _b = {v: _sn[k] for k, v in {'clean': 'clean', 'projectsLoaded': 'projects_loaded', 'projectsTotal': 'projects_total', 'compileErrors': 'compile_errors', 'unresolvedRefs': 'unresolved_refs'}.items() if k in _sn}
            _b.update({k: v for k, v in (r.get('build') or {}).items() if k != 'causes' and v is not None})
            if _b: rr['build'] = _b
            best = None   # most entangled file with wiring dropped, over every project's topFiles
            for x in asm:
                if x.get('section') == '(solution)': continue
                for tf in x.get('topFiles') or []:
                    fl = (tf.get('file') or '').replace('\\', '/')
                    if WIRING.search(fl) or (tf.get('fanOut') or 0) <= 1: continue
                    if best is None or (tf.get('reach') or 0) > best[0]: best = (tf.get('reach') or 0, fl)
            if best: rr['maxReachNoWiring'], rr['maxReachNoWiringFile'] = best
            if r.get('tests'):
                tt = r['tests']
                rr['coverage'] = (tt.get('covered') or 0) / tt['lines'] if tt.get('lines') else None
                rr['tests'] = {k: tt.get(k) for k in ('passed', 'failed', 'skipped', 'seconds', 'exit')}
            row['roslyn'] = rr
            sv = r.get('surface')   # reforge surface-score: {total, surfaceTotal, implementationShapeTotal, testTotal, byRule, degraded, ..}
            if isinstance(sv, dict):
                g = lambda *ks: next((_num(sv.get(k)) for k in ks if _num(sv.get(k)) is not None), None)
                ext['surface'][d] = {'total': g('total'), 'surface': g('surfaceTotal', 'surface'), 'internal': g('implementationShapeTotal', 'internal'),
                                     'test': g('testTotal'), 'types': g('typesAnalyzed'), 'degraded': sv.get('degraded'),
                                     'compilationErrors': g('compilation_errors'), 'unresolved': g('unresolved_references'),
                                     'byRule': _byrule(sv.get('byRule') or sv.get('by_rule'))}
            hv = _health(r.get('health'), strip)
            if hv: ext['health'][d] = hv
            cs = r.get('cycles_suggest')   # {cycleCount, totalFiles, sccs: [{rank, size, pctOfCodebase}], suggestions: [{.., file}]}
            if cs is not None:
                ext['cycles_suggest'][d] = _rows(cs.get('suggestions') if isinstance(cs, dict) and 'suggestions' in cs else cs, 15)
                if isinstance(cs, dict) and isinstance(cs.get('sccs'), list): ext['cycleSccs'][d] = _rows(cs['sccs'], 10)
        if 'references' in dn: ext['references'][d] = _edges(dn['references'], strip)
        if 'packages' in dn: ext['packages'][d] = _packages(dn['packages'])
        if 'hygiene' in dn:
            ext['hygiene'][d] = _hygiene(dn['hygiene'], strip)
            if isinstance(dn['hygiene'], dict) and isinstance(dn['hygiene'].get('shares'), dict): ext['hygieneShares'][d] = dn['hygiene']['shares']
        if isinstance(dn.get('app'), dict): ext['app'][d] = _numdict(dn['app'])            # {controllers, api_controllers, dbcontexts, dbsets, migrations}
        if isinstance(dn.get('analyzers'), dict): ext['analyzers'][d] = _numdict(dn['analyzers'])   # {package: projects}
        ft = f.get('tests') if isinstance(f.get('tests'), dict) else {}
        if ft.get('methods') is not None:
            m = ft['methods']
            if _num(m) is not None and isinstance(ft.get('sections'), dict): m = {'total': m, 'sections': {strip(k): v for k, v in ft['sections'].items()}}
            ext['testMethods'][d] = _scalar_or_map(m, 'total', 'methods', 'count')
        if isinstance(ft.get('by_attribute'), dict): ext['testAttributes'][d] = _numdict(ft['by_attribute'])
        if isinstance(ft.get('frameworks'), dict): ext['testFrameworks'][d] = _numdict(ft['frameworks'])
        if c:
            if 'who' in c: ext['who'][d] = _shares(c['who'])
            if 'prs' in c:
                p = c['prs']
                ext['prs'][d] = {'merged': p} if _num(p) is not None else _numdict(p) if isinstance(p, dict) else {'merged': len(p)} if isinstance(p, list) else None
            if 'hotspots' in c:
                ext['hotspots'][d] = _rows(c['hotspots'])
                if isinstance(c['hotspots'], dict) and c['hotspots'].get('weeks'): ext['hotspotWeeks'][d] = c['hotspots']['weeks']
            if 'bus_factor' in c: ext['busFactor'][d] = _bus(c['bus_factor'])
            if 'age' in c:
                a = c['age']
                ext['age'][d] = _numdict(a.get('buckets') if isinstance(a, dict) and isinstance(a.get('buckets'), dict) else a)
        if d in COV: ext['coverage'][d] = _norm_coverage(COV[d], strip)
        series.append(row)
    extras = _extras(ext)
    # sections: per snapshot, per section, code/test tokens and lines; churn lines
    secs = collections.defaultdict(dict)
    for d in dates:
        for s, ks in (F[d].get('sections') or {}).items():
            secs[s][d] = [ks.get('code', {}).get('tokens', 0), ks.get('test', {}).get('tokens', 0),
                          ks.get('code', {}).get('lines', 0), ks.get('test', {}).get('lines', 0),
                          ks.get('code', {}).get('comment', 0), ks.get('code', {}).get('code', 0)]
        for s, v in (C.get(d, {}).get('sections') or {}).items():
            secs[s].setdefault(d, [0] * 6); secs[s][d] = secs[s][d][:6] + [v.get('added', 0) + v.get('deleted', 0), v.get('commits', 0)]
    last = dates[-1]
    # Roslyn availability: newest run of ok/partial snapshots back from today, and what stopped it
    newest_ok = [d for d in reversed(dates) if R.get(d, {}).get('status') in OK]
    avail = None
    if newest_ok:
        span, stop = [], None
        for d in reversed(dates):
            if d > newest_ok[0]: continue
            st = R.get(d, {}).get('status')
            if st in OK: span.append(d)
            else:
                stop = d if st else None; break   # untried: older snapshots simply have not been run yet
        avail = {'from': span[-1], 'to': span[0], 'snapshots': len(span), 'stoppedAt': stop,
                 'stopReason': (R[stop].get('error') or R[stop]['status'])[:400] if stop else None,
                 'stopDotnet': F[stop].get('dotnet') if stop else None,
                 'untriedBefore': not stop and any(d < span[-1] for d in dates)}
    # per-project series over every Roslyn snapshot that has by-assembly rows
    pdates = [d for d in dates if R.get(d, {}).get('status') in OK and R[d].get('assemblies')]
    pdata = collections.defaultdict(lambda: [None] * len(pdates))
    for i, d in enumerate(pdates):
        for a in R[d]['assemblies']:
            s = a.get('section')
            if not s or s == '(solution)': continue
            v = dict(a)
            if v.get('testLoc') is None and v.get('locTest') is not None: v['testLoc'] = v['locTest']
            pdata[strip(s)][i] = [_r(v.get(k)) for k in PCOLS]
    platest = {}
    if pdates:
        for a in R[pdates[-1]]['assemblies']:
            s = a.get('section')
            if s and s != '(solution)':
                platest[strip(s)] = {'topFiles': [{'file': (x.get('file') or '').replace('\\', '/'), 'reach': x.get('reach'), 'fanOut': x.get('fanOut')}
                                                  for x in a.get('topFiles') or []]}
    pcov = (extras.get('coverage') or {}).pop('projects', None) or {}
    projects = {'dates': pdates, 'cols': PCOLS, 'data': dict(pdata), 'latest': platest,
                'coverage': {p: {d: pcov[d][p] for d in pcov if p in pcov[d]} for p in {p for v in pcov.values() for p in v}}}
    latest_r = R[pdates[-1]] if pdates else next((R[d] for d in reversed(dates) if R.get(d, {}).get('status') in OK), None)
    # timeline events: ref switches, solution switches, config events = [[date, label]]
    events = []
    for a, b in zip(series, series[1:]):
        if a['ref'] != b['ref']: events.append({'date': b['date'], 'label': f"ref {a['ref']} → {b['ref']}", 'kind': 'ref'})
    rsol = [(s['date'], s['roslyn']['solution']) for s in series if s['roslyn'] and s['roslyn'].get('solution')]
    for (_, sa), (db, sb) in zip(rsol, rsol[1:]):
        if sa != sb: events.append({'date': db, 'label': f'solution {sa} → {sb}', 'kind': 'solution'})
    for e in cfg.get('events') or []:
        if isinstance(e, (list, tuple)) and len(e) >= 2: events.append({'date': str(e[0]), 'label': str(e[1]), 'kind': 'config'})
    refs = []
    for row in series:
        if refs and refs[-1]['ref'] == row['ref']: refs[-1]['to'] = row['date']; refs[-1]['snapshots'] += 1
        else: refs.append({'ref': row['ref'], 'from': row['date'], 'to': row['date'], 'snapshots': 1})
    meta = {'name': name, 'from': dates[0], 'to': last, 'snapshots': len(dates), 'commit': F[last].get('commit'),
            'commitDate': F[last].get('commit_date'),
            'tokensModel': F[last].get('tokens_model'), 'tokensMissing': F[last].get('tokens_missing'), 'tokensTooBig': F[last].get('tokens_too_big'),
            'roslyn': avail, 'roslynTried': sum(1 for d in dates if d in R), 'languages': F[last].get('languages', {}),
            'refs': refs, 'events': sorted(events, key=lambda e: e['date']), 'scope': (cfg.get('classify') or {}).get('scope'),
            'solutions': F[last].get('dotnet', {}).get('solutions'), 'scopeSolution': (F[last].get('scope') or {}).get('solution'),
            'progress': _progress(out, cfg, F, C, R, COV), 'built': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}
    top = {'date': latest_r['date'], 'reforge': latest_r.get('reforge_version'), **(latest_r.get('top') or {})} if latest_r else None
    site = os.path.join(out, 'site'); dd = os.path.join(site, 'data'); os.makedirs(dd, exist_ok=True)
    for f in ('index.html', 'app.js', 'style.css'): shutil.copyfile(os.path.join(HERE, 'site', f), os.path.join(site, f))
    _dump(os.path.join(dd, 'meta.json'), meta); _dump(os.path.join(dd, 'series.json'), series)
    _dump(os.path.join(dd, 'sections.json'), secs); _dump(os.path.join(dd, 'top.json'), top)
    _dump(os.path.join(dd, 'projects.json'), projects); _dump(os.path.join(dd, 'extras.json'), extras)
    _dump(os.path.join(site, 'summary.json'), _summary(name, dates, F, C, series, avail, extras, latest_r))
    return site

def _extras(ext):
    """Latest value of the bulky fields, small series of the rest. A key is present only when some record had it."""
    extras = {}
    shares = ext.pop('hygieneShares', {}); hweeks = ext.pop('hotspotWeeks', {})
    for k, byd in ext.items():
        byd = {d: v for d, v in byd.items() if v}
        if not byd: continue
        ld = max(byd)
        if k == 'references':
            extras[k] = {'series': {d: [len({a for e in v for a in e}), len(v)] for d, v in byd.items()}, 'date': ld, 'edges': byd[ld]}
        elif k == 'packages':
            extras[k] = {'series': {d: [len(v), sum(1 for x in v.values() if len(x['versions']) > 1),
                                        sum(x['projects'] or 0 for x in v.values()) or None] for d, v in byd.items()},
                         'date': ld, 'latest': byd[ld]}
        elif k == 'hygiene':
            keys = sorted({s for v in byd.values() for p in v.values() for s in p})
            BOOL = {'true', 'false', 'enable', 'disable', 'enabled', 'disabled', 'yes', 'no', '0', '1'}
            bkeys = [s for s in keys if all(isinstance(p[s], bool) or str(p[s]).strip().lower() in BOOL for v in byd.values() for p in v.values() if s in p)]
            extras[k] = {'keys': keys, 'boolKeys': bkeys, 'date': ld, 'latest': byd[ld],
                         'series': {d: {s: [sum(1 for p in v.values() if _truthy(p.get(s))), len(v)] for s in keys} for d, v in byd.items()}}
            if shares:   # the producer's own shares know the defaults (e.g. .NET analyzers on by default for net5+)
                sk = list(dict.fromkeys(s for v in shares.values() for s in v))
                extras[k].update(boolKeys=sk, shares=True, series={d: {s: [v[s], 1] if _num(v.get(s)) is not None else None for s in sk} for d, v in shares.items()})
        elif k in ('hotspots', 'cycles_suggest', 'cycleSccs'):
            extras[k] = {'date': ld, 'rows': byd[ld]}
            if k == 'hotspots' and ld in hweeks: extras[k]['weeks'] = hweeks[ld]
        elif k == 'analyzers':
            extras[k] = {'date': ld, 'latest': byd[ld], 'series': {d: [len(v)] for d, v in byd.items()}}
        elif k == 'health':
            extras[k] = {'date': ld, 'latest': byd[ld], 'series': {d: v['scalars'] for d, v in byd.items() if v.get('scalars')}}
        elif k == 'coverage':
            extras[k] = {'series': {d: {x: v.get(x) for x in ('solution', 'tests', 'status', 'reason', 'testProjects')} for d, v in byd.items()},
                         'date': ld, 'projects': {d: v['projects'] for d, v in byd.items() if v['projects']}}
        else:
            extras[k] = {'series': byd, 'date': ld}
    return extras

def _summary(name, dates, F, C, series, avail, extras, latest_r):
    last = dates[-1]; k = F[last].get('totals') or {}
    code, test = k.get('code', {}), k.get('test', {})
    ok = [s for s in series if (s['roslyn'] or {}).get('status') in OK and s['roslyn'].get('scoreTotal') is not None]
    def delta(key, **back):
        if len(ok) < 2: return None
        j = _back([r['date'] for r in ok], len(ok) - 1, **back)
        if j is None: return None
        a, b = ok[j]['roslyn'].get(key), ok[-1]['roslyn'].get(key)
        return b - a if a is not None and b is not None else None
    lr = ok[-1]['roslyn'] if ok else {}
    lrow = next((s for s in reversed(series) if s['roslyn']), None)
    cov = extras.get('coverage')
    covsol = (cov['series'][cov['date']].get('solution') or {}) if cov else {}
    recent = [C[d] for d in dates[-13:] if d in C]
    return {
        'name': name, 'from': dates[0], 'to': last, 'snapshots': len(dates), 'commit': F[last].get('commit'), 'lastCommit': F[last].get('commit_date'),
        'tokens': sum(v.get('tokens', 0) for v in k.values()), 'codeTokens': code.get('tokens', 0), 'testTokens': test.get('tokens', 0),
        'codeLines': code.get('lines', 0), 'testLines': test.get('lines', 0),
        'testRatioLines': test.get('lines', 0) / code['lines'] if code.get('lines') else None,
        'testRatioTokens': test.get('tokens', 0) / code['tokens'] if code.get('tokens') else None,
        'commentShare': code.get('comment', 0) / (code.get('comment', 0) + code.get('code', 0)) if code.get('comment', 0) + code.get('code', 0) else None,
        'projects': (F[last].get('dotnet') or {}).get('projects'), 'frameworks': (F[last].get('dotnet') or {}).get('frameworks'),
        'families': series[-1]['families'], 'legacy': series[-1]['legacy'],
        'roslynFrom': avail['from'] if avail else None, 'roslynTo': avail['to'] if avail else None,
        'roslynStatus': lrow['roslyn']['status'] if lrow else None, 'roslynSeen': lrow['roslyn'].get('seen') if lrow else None,
        'loadFailures': lr.get('loadFailures'), 'tokensMissing': F[last].get('tokens_missing'),
        'score': lr.get('scoreTotal'), 'scoreImplementation': lr.get('scoreImplementation'), 'scoreSurface': lr.get('scoreSurface'),
        'scoreDelta4': delta('scoreTotal', n=4), 'scoreDelta52w': delta('scoreTotal', weeks=52),
        'cycles': lr.get('cycleCount'), 'maxReach': lr.get('maxReach'), 'p95Cyclomatic': lr.get('p95Cyclomatic'),
        'coverage': covsol.get('line') if cov else lr.get('coverage'),
        'commits12': sum(c.get('commits', 0) for c in recent) if recent else None,
        'reforge': latest_r.get('reforge_version') if latest_r else None,
    }

def portfolio(root):
    rows = []
    for p in sorted(glob.glob(os.path.join(root, '*', 'site', 'summary.json'))):
        with open(p, encoding='utf-8') as f: s = json.load(f)
        s['href'] = os.path.relpath(os.path.dirname(p), root).replace('\\', '/') + '/'
        rows.append(s)
    _dump(os.path.join(root, 'portfolio.json'), rows)
    shutil.copyfile(os.path.join(HERE, 'site', 'portfolio.html'), os.path.join(root, 'index.html'))
    shutil.copyfile(os.path.join(HERE, 'site', 'style.css'), os.path.join(root, 'style.css'))
    print(f'portfolio: {len(rows)} repos -> {os.path.join(root, "index.html")}')
