"""Files producer: <out>/files/<date>.json. Git-only (no checkout, no build), so it runs on every snapshot
back to the first commit, whatever the toolchain was then.

Record: {date, commit, version, tokens_model, tokens_missing,
  totals: {kind: {files, lines, bytes, code, comment, blank, tokens}},      kinds: code test docs generated other
  sections: {section: {kind: {...same}}},
  languages: {cloc language: {files, code, comment, tokens, test_files, test_code, test_comment, test_tokens}}
  dotnet: {projects, sdk_style, legacy, frameworks: {tfm: projects}, solutions: [paths], packages_config}}
Binary files count in files/bytes only. Excluded paths (vendored, build output, lockfiles) are left out entirely.
"""
import collections, re
from . import gitx, VERSION
from .classify import Classifier, PROJ_EXT
from .facts import ext, decode

TFM = re.compile(r'<TargetFrameworks?>\s*([^<]+?)\s*</TargetFrameworks?>', re.I)
TFV = re.compile(r'<TargetFrameworkVersion>\s*v?([\d.]+)\s*</TargetFrameworkVersion>', re.I)
SDK = re.compile(r'<Project[^>]*\bSdk\s*=', re.I)

def dotnet_facts(repo, files):
    projs = [(p, b) for p, b, _ in files if p.lower().endswith(PROJ_EXT)]
    props = [(p, b) for p, b, _ in files if p.endswith('Directory.Build.props')]
    raw = gitx.read_blobs(repo, [b for _, b in projs + props])
    inherited = None
    for _, b in props:
        m = TFM.search(decode(raw.get(b, b'')) or '')
        if m: inherited = m.group(1)
    fw = collections.Counter(); sdk = legacy = 0
    for p, b in projs:
        t = decode(raw.get(b, b'')) or ''
        if SDK.search(t): sdk += 1
        else: legacy += 1
        m, v = TFM.search(t), TFV.search(t)
        tfms = m.group(1) if m else (f'net{v.group(1).replace(".", "")}' if v else inherited or '?')
        for x in {x.strip() for x in tfms.split(';') if x.strip()}: fw[x] += 1
    sols = sorted(p for p, _, _ in files if p.lower().endswith(('.sln', '.slnx')))
    return {'projects': len(projs), 'sdk_style': sdk, 'legacy': legacy, 'frameworks': dict(fw), 'solutions': sols,
            'packages_config': sum(1 for p, _, _ in files if p.endswith('packages.config'))}

def collect(repo, date, commit, cfg, facts, log):
    files = gitx.tree(repo, commit)
    cl = Classifier(cfg, [p for p, _, _ in files])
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
    return {'date': date, 'commit': commit[:12], 'commit_date': gitx.commit_date(repo, commit), 'version': VERSION,
            'tokens_model': tk['model'] if tk['enabled'] else None, 'tokens_missing': missing, 'tokens_too_big': skipped_big,
            'cloc': facts.cloc_version if facts.cloc_bin else None,
            'totals': {k: dict(v) for k, v in totals.items()},
            'sections': {s: {k: dict(v) for k, v in ks.items()} for s, ks in sorted(sections.items())},
            'languages': {k: dict(v) for k, v in sorted(langs.items(), key=lambda kv: -(kv[1]['code'] + kv[1]['test_code']))},
            'dotnet': dotnet_facts(repo, files)}
