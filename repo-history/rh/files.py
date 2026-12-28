"""Files producer: <out>/files/<date>.json. Git-only (no checkout, no build), so it runs on every snapshot
back to the first commit, whatever the toolchain was then.

Record: {date, commit, version, tokens_model, tokens_missing,
  totals: {kind: {files, lines, bytes, code, comment, blank, tokens}},      kinds: code test docs generated other
  sections: {section: {kind: {...same}}},
  languages: {cloc language: {files, code, comment, tokens, test_files, test_code, test_comment, test_tokens}}
  tests: {methods, by_attribute: {Fact: n, ...}, sections: {section: methods}, frameworks: {xunit: projects, ...}}
  dotnet: {projects, sdk_style, legacy, frameworks: {tfm: projects}, solutions: [paths], packages_config,
           references, packages, hygiene, analyzers, app}}      (see README "Record fields")
Binary files count in files/bytes only. Excluded paths (vendored, build output, lockfiles) are left out entirely.
The dotnet extras come from a static read of the project files (rh/msbuild.py), not an MSBuild evaluation.
"""
import collections, os, re
from . import gitx, VERSIONS
from .classify import Classifier, PROJ_EXT
from . import scope as scopemod, msbuild
from .facts import ext, decode, Table

TFM = re.compile(r'<TargetFrameworks?>\s*([^<]+?)\s*</TargetFrameworks?>', re.I)
TFV = re.compile(r'<TargetFrameworkVersion>\s*v?([\d.]+)\s*</TargetFrameworkVersion>', re.I)
SDK = re.compile(r'<Project[^>]*\bSdk\s*=', re.I)

ANALYZERS = re.compile(r'analy[sz]er|^Roslynator|^AsyncFixer|^StyleCop|^SonarAnalyzer|^codecracker|^SecurityCodeScan|^Puma\.Security|'
                       r'^ErrorProne\.NET|^IDisposableAnalyzers|^ReflectionAnalyzers|^Meziantou\.Analyzer|^Microsoft\.CodeAnalysis\.(NetAnalyzers|'
                       r'FxCopAnalyzers|BannedApiAnalyzers|PublicApiAnalyzers)|^Microsoft\.VisualStudio\.Threading\.Analyzers|^Text\.Analyzers', re.I)
NOT_ANALYZERS = re.compile(r'^Microsoft\.CodeAnalysis\.(CSharp|VisualBasic|Common|Workspaces)', re.I)

# Per-blob regex counts, cached by blob id like the other facts (scan-<n>.tsv; bump n when a pattern changes).
SCAN_VERSION = 1
TEST_ATTR = re.compile(r'[\[<,]\s*<?\s*(?:\w+\.)*(Fact|Theory|Test|TestMethod|DataTestMethod|TestCase|TestCaseSource|'
                       r'SkippableFact|SkippableTheory)(?:Attribute)?\s*[\](,>]')
CONTROLLER = re.compile(r'\bclass\s+\w*Controller\b[^{;]*?:\s*[\w.<>, ]*?Controller(Base)?\b|'
                        r'\bClass\s+\w*Controller\s+Inherits\s+[\w.]*Controller', re.I)
API_CONTROLLER = re.compile(r'\[\s*ApiController\s*\]')
DBCONTEXT = re.compile(r'\bclass\s+\w+\s*(<[^>{]*>)?\s*:\s*[\w.<>, ]*?\b\w*(DbContext|ObjectContext)\b(?!\w)')
DBSET = re.compile(r'\b(public|internal|protected)\s+(virtual\s+)?I?DbSet<')
SCAN_EXT = ('.cs', '.vb', '.fs')
ATTRS = ['Fact', 'Theory', 'Test', 'TestMethod', 'DataTestMethod', 'TestCase', 'TestCaseSource', 'SkippableFact', 'SkippableTheory']
MIGRATION = re.compile(r'(^|/)Migrations/[^/]+\.(cs|vb)$', re.I)
NOT_MIGRATION = re.compile(r'\.Designer\.(cs|vb)$|ModelSnapshot\.(cs|vb)$|(^|/)Configuration\.(cs|vb)$', re.I)

def scan_text(t):
    """[test methods, controllers, api controllers, dbcontexts, dbsets, *per-attribute counts]."""
    methods = 0; attrs = collections.Counter(); in_block = False; block_test = False
    for line in t.splitlines():
        s = line.strip()
        if not s or s.startswith(('//', "'", '/*', '*')): continue
        if s.startswith(('[', '<')):
            found = TEST_ATTR.findall(s)
            for a in found: attrs[a] += 1
            if found and not block_test: methods += 1; block_test = True   # one method, however many test attributes
            in_block = True
            continue
        in_block = block_test = False
    return [methods, len(CONTROLLER.findall(t)), len(API_CONTROLLER.findall(t)), len(DBCONTEXT.findall(t)), len(DBSET.findall(t))] + \
           [attrs[a] for a in ATTRS]

def scan(repo, facts, items):
    """{blob: [counts]} for (path, blob) items, reading only blobs the scan cache lacks."""
    if not hasattr(facts, '_scan'): facts._scan = Table(os.path.join(os.path.dirname(facts.text.path), f'scan-{SCAN_VERSION}.tsv'))
    tab = facts._scan
    need = sorted({b for p, b in items if tab.get(b) is None})
    for i in range(0, len(need), 2000):
        for b, raw in gitx.read_blobs(repo, need[i:i + 2000]).items():
            t = decode(raw)
            tab.put(b, scan_text(t) if t is not None else [0] * (5 + len(ATTRS)))
    tab.flush()
    return {b: [int(x) for x in tab.get(b)] for p, b in items if tab.get(b)}

def dotnet_facts(repo, files, cl, cfg):
    """files: every file of the commit; projects are the in-scope ones (cl.in_scope)."""
    projs = [(p, b) for p, b, _ in files if p.lower().endswith(PROJ_EXT) and cl.in_scope(p)]
    build_files = [b for p, b, _ in files if msbuild.is_msbuild_file(p) and (not p.lower().endswith(PROJ_EXT) or cl.in_scope(p))]
    raw = gitx.read_blobs(repo, build_files)
    inherited = None
    for p, b, _ in files:
        if p.endswith('Directory.Build.props'):
            m = TFM.search(decode(raw.get(b, b'')) or '')
            if m: inherited = m.group(1)
    fw = collections.Counter(); sdk = legacy = 0
    tree = msbuild.Tree(files, raw)
    strip = re.compile(cfg['sections']['strip']) if cfg['sections']['strip'] else None
    nodes, by_path, pkg_rows = {}, {}, {}
    hyg, analyzers = {}, collections.Counter()
    test_fw = collections.Counter()
    central_any = False; pc_projects = 0; fw_of = {}
    for p, b in projs:
        t = decode(raw.get(b, b'')) or ''
        is_sdk = bool(SDK.search(t))
        if is_sdk: sdk += 1
        else: legacy += 1
        m, v = TFM.search(t), TFV.search(t)
        tfms = m.group(1) if m else (f'net{v.group(1).replace(".", "")}' if v else inherited or '?')
        for x in {x.strip() for x in tfms.split(';') if x.strip()}: fw[x] += 1
        stem = os.path.splitext(os.path.basename(p))[0]
        name = (strip.sub('', stem) or stem) if strip else stem
        if name in nodes: name = f'{name} ({os.path.dirname(p)})'
        pj = msbuild.Project(tree, p)
        pkgs = pj.packages() if pj.ok else {}
        pc = msbuild.packages_config(tree, os.path.dirname(p))
        if pc: pc_projects += 1
        pkgs = {**pc, **pkgs}
        central_any |= pj.central_on
        is_test, runnable, tfw, _ = msbuild.test_info(stem, pkgs, pj)
        if is_test and tfw: test_fw[tfw] += 1
        fw_of[name] = tfms
        nodes[name] = {'section': cl.section(p), 'test': is_test, 'sdk': is_sdk, 'fan_in': 0, 'fan_out': 0}
        by_path[p] = (name, pj)
        pkg_rows[name] = pkgs
        hyg[name] = {**pj.hygiene(), 'test': is_test} if pj.ok else None
        for k in pkgs:
            if ANALYZERS.search(k) and not NOT_ANALYZERS.search(k): analyzers[k] += 1
    edges = set()
    for p, (name, pj) in by_path.items():
        if not pj.ok: continue
        for r in pj.project_refs():
            if r in by_path and by_path[r][0] != name: edges.add((name, by_path[r][0]))
    for a, z in edges: nodes[a]['fan_out'] += 1; nodes[z]['fan_in'] += 1
    n = len(nodes)
    items = collections.defaultdict(lambda: {'versions': collections.Counter(), 'projects': 0})
    refs = 0
    for name, pkgs in pkg_rows.items():
        for k, ver in pkgs.items():
            it = items[k]; it['versions'][ver or '?'] += 1; it['projects'] += 1; refs += 1
    sols = sorted(p for p, _, _ in files if p.lower().endswith(('.sln', '.slnx')))
    return {'projects': len(projs), 'sdk_style': sdk, 'legacy': legacy, 'frameworks': dict(fw), 'solutions': sols,
            'packages_config': sum(1 for p, _, _ in files if p.endswith('packages.config') and cl.in_scope(p)),
            'references': {'nodes': nodes, 'edges': sorted([a, z] for a, z in edges), 'count': len(edges),
                           'density': round(len(edges) / (n * (n - 1)), 4) if n > 1 else 0},
            'packages': {'distinct': len(items), 'references': refs, 'central': central_any, 'packages_config_projects': pc_projects,
                         'multi_version': sum(1 for it in items.values() if len(it['versions']) > 1),
                         'items': {k: {'versions': dict(it['versions']), 'projects': it['projects']} for k, it in sorted(items.items(), key=lambda kv: kv[0].lower())}},
            'hygiene': hygiene_summary(hyg, fw_of, {nm: nd['sdk'] for nm, nd in nodes.items()}),
            'analyzers': dict(sorted(analyzers.items(), key=lambda kv: (-kv[1], kv[0].lower()))),
            '_test_frameworks': dict(test_fw)}

def _modern(tfm):
    """True for net5+ TFMs, where the SDK turns the .NET analyzers on by default."""
    return any(re.fullmatch(r'net([5-9]|\d\d)\.\d+(-\w+)?', t.strip().lower()) for t in tfm.split(';') if t.strip())

def hygiene_summary(hyg, fw_of, sdk_of):
    rows = {k: v for k, v in hyg.items() if v}
    def share(pred):
        return round(sum(1 for k, v in rows.items() if pred(k, v)) / len(rows), 3) if rows else None
    low = lambda v: (v or '').strip().lower()
    return {'static': True, 'projects': rows, 'shares': {
        'nullable': share(lambda k, v: low(v['Nullable']) == 'enable'),
        'treat_warnings_as_errors': share(lambda k, v: low(v['TreatWarningsAsErrors']) == 'true'),
        'warnings_as_errors': share(lambda k, v: bool(low(v['WarningsAsErrors']))),
        'net_analyzers': share(lambda k, v: low(v['EnableNETAnalyzers']) == 'true' or
                               (v['EnableNETAnalyzers'] is None and sdk_of.get(k) and _modern(fw_of.get(k, '')))),
        'analysis_level': share(lambda k, v: bool(v['AnalysisLevel'] or v['AnalysisMode'])),
        'enforce_code_style': share(lambda k, v: low(v['EnforceCodeStyleInBuild']) == 'true'),
        'implicit_usings': share(lambda k, v: low(v['ImplicitUsings']) in ('enable', 'true')),
        'ruleset': share(lambda k, v: v['CodeAnalysisRuleSet']),
        'no_warn': share(lambda k, v: v['NoWarn'] > 0)}}

def collect(repo, date, commit, cfg, facts, log):
    files = gitx.tree(repo, commit)
    sln, dirs = scopemod.resolve(repo, commit, cfg, files)
    cl = Classifier(cfg, [p for p, _, _ in files], dirs)
    keep = []
    for p, b, size in files:
        sec, kind = cl.classify(p)
        if kind != 'excluded': keep.append((p, b, size, sec, kind))
    facts.ensure(repo, [(p, b, s) for p, b, s, _, _ in keep])
    tk = cfg['tokens']
    if tk['enabled']:
        facts.count(repo, [b for p, b, s, _, k in keep if k in tk['kinds'] and not facts.text_of(b)[0]], tk['max_bytes'], tk['workers'], log)
    missing = 0
    z = lambda: collections.Counter()
    totals, sections, langs = collections.defaultdict(z), collections.defaultdict(lambda: collections.defaultdict(z)), collections.defaultdict(z)
    skipped_big = 0
    for p, b, size, sec, kind in keep:
        binary, lines, nbytes = facts.text_of(b)
        row = collections.Counter(files=1, bytes=nbytes)
        if not binary:
            row['lines'] = lines
            c = facts.cloc_of(b, ext(p))
            if c and c[0]:
                row.update(code=c[3], comment=c[2], blank=c[1])
                if kind in ('code', 'test'):
                    pre = '' if kind == 'code' else 'test_'
                    langs[c[0]].update({pre + 'files': 1, pre + 'code': c[3], pre + 'comment': c[2]})
                    langs[c[0]][pre + 'tokens'] += max(facts.tokens_of(b) or 0, 0)
            if tk['enabled'] and kind in tk['kinds']:
                n = facts.tokens_of(b)
                if n is not None and n >= 0: row['tokens'] = n
                elif n == -1: skipped_big += 1
        totals[kind].update(row); sections[sec][kind].update(row)
    if tk['enabled']:
        missing = sum(1 for p, b, s, _, k in keep if k in tk['kinds'] and not facts.text_of(b)[0] and facts.tokens_of(b) is None)
    # Regex census over C#/VB/F# sources: test methods (code and test kinds), controllers, DbContexts, DbSets (code kind)
    src = [(p, b, sec, kind) for p, b, _, sec, kind in keep if kind in ('code', 'test') and p.lower().endswith(SCAN_EXT)]
    counts = scan(repo, facts, [(p, b) for p, b, _, _ in src])
    tests = collections.Counter(); by_attr = collections.Counter(); app = collections.Counter()
    for p, b, sec, kind in src:
        c = counts.get(b)
        if not c: continue
        if c[0]: tests[sec] += c[0]
        for a, n in zip(ATTRS, c[5:]): by_attr[a] += n
        if kind == 'code': app.update(controllers=c[1], api_controllers=c[2], dbcontexts=c[3], dbsets=c[4])
    app['migrations'] = sum(1 for p, _, _, _, k in keep if MIGRATION.search(p) and not NOT_MIGRATION.search(p))
    dn = dotnet_facts(repo, files, cl, cfg)
    dn['app'] = {k: app.get(k, 0) for k in ('controllers', 'api_controllers', 'dbcontexts', 'dbsets', 'migrations')}
    tfw = dn.pop('_test_frameworks')
    return {'date': date, 'commit': commit[:12], 'commit_date': gitx.commit_date(repo, commit), 'version': VERSIONS['files'],
            'tokens_model': tk['model'] if tk['enabled'] else None, 'tokens_missing': missing, 'tokens_too_big': skipped_big,
            'cloc': facts.cloc_version if facts.cloc_bin else None,
            'totals': {k: dict(v) for k, v in totals.items()},
            'sections': {s: {k: dict(v) for k, v in ks.items()} for s, ks in sorted(sections.items())},
            'languages': {k: dict(v) for k, v in sorted(langs.items(), key=lambda kv: -(kv[1]['code'] + kv[1]['test_code']))},
            'tests': {'methods': sum(tests.values()), 'by_attribute': {a: n for a, n in by_attr.items() if n},
                      'sections': dict(sorted(tests.items())), 'frameworks': tfw},
            'scope': {'solution': sln, 'projects': len(dirs)} if dirs is not None else None,
            'dotnet': dn}
