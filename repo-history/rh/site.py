"""Static page per repo: <out>/site/{index.html, app.js, style.css, data/*.json}, plus a portfolio page over many.

The page fetches its data (no inlining), so serve it: python -m http.server -d <out>/site.
"""
import collections, glob, json, os, re, shutil

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KINDS = ['code', 'test', 'docs', 'other', 'generated']

def _load(d):
    out = {}
    for p in sorted(glob.glob(os.path.join(d, '*.json'))):
        try:
            with open(p, encoding='utf-8') as f: r = json.load(f)
            out[r['date']] = r
        except (OSError, json.JSONDecodeError, KeyError): pass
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

def build(out, name):
    F, C, R = (_load(os.path.join(out, d)) for d in ('files', 'churn', 'roslyn'))
    if not F: raise SystemExit(f'no records in {out}/files')
    dates = sorted(F)
    series = []
    for d in dates:
        f, c, r = F[d], C.get(d, {}), R.get(d)
        t = f['totals']; dn = f['dotnet']
        fam = collections.Counter()
        for tfm, n in dn['frameworks'].items(): fam[family(tfm)] += n
        row = {'date': d, 'commit': f['commit'],
               'kinds': {k: {x: t.get(k, {}).get(x, 0) for x in ('files', 'lines', 'code', 'comment', 'tokens')} for k in KINDS},
               'tokensMissing': f.get('tokens_missing', 0), 'cloc': f.get('cloc'),
               'projects': dn['projects'], 'sdkStyle': dn['sdk_style'], 'legacy': dn['legacy'], 'families': dict(fam),
               'churn': {k: c.get(k) for k in ('days', 'commits', 'merges', 'authors', 'added', 'deleted', 'files')} if c else None,
               'roslyn': None}
        if r:
            row['roslyn'] = {'status': r.get('status'), 'seen': r.get('seen'), 'reforge': r.get('reforge_version'),
                             'error': (r.get('error') or '')[:300], **(r.get('snapshot') or {})}
            if r.get('tests'): row['roslyn']['coverage'] = (r['tests'].get('covered') or 0) / r['tests']['lines'] if r['tests'].get('lines') else None
        series.append(row)
    # sections: per snapshot, per section, code/test tokens and lines; churn lines
    secs = collections.defaultdict(dict)
    for d in dates:
        for s, ks in F[d]['sections'].items():
            secs[s][d] = [ks.get('code', {}).get('tokens', 0), ks.get('test', {}).get('tokens', 0),
                          ks.get('code', {}).get('lines', 0), ks.get('test', {}).get('lines', 0),
                          ks.get('code', {}).get('comment', 0), ks.get('code', {}).get('code', 0)]
        for s, v in (C.get(d, {}).get('sections') or {}).items():
            secs[s].setdefault(d, [0] * 6); secs[s][d] = secs[s][d][:6] + [v.get('added', 0) + v.get('deleted', 0), v.get('commits', 0)]
    last = dates[-1]
    # Roslyn availability: newest run of ok/partial snapshots back from today, and what stopped it
    newest_ok = [d for d in reversed(dates) if R.get(d, {}).get('status') in ('ok', 'partial')]
    avail = None
    if newest_ok:
        span, stop = [], None
        for d in reversed(dates):
            if d > newest_ok[0]: continue
            st = R.get(d, {}).get('status')
            if st in ('ok', 'partial'): span.append(d)
            else:
                stop = d if st else None; break   # untried: older snapshots simply have not been run yet
        avail = {'from': span[-1], 'to': span[0], 'snapshots': len(span), 'stoppedAt': stop,
                 'stopReason': (R[stop].get('error') or R[stop]['status'])[:400] if stop else None,
                 'stopDotnet': F[stop]['dotnet'] if stop else None,
                 'untriedBefore': not stop and any(d < span[-1] for d in dates)}
    latest_r = next((R[d] for d in reversed(dates) if R.get(d, {}).get('status') in ('ok', 'partial')), None)
    meta = {'name': name, 'from': dates[0], 'to': last, 'snapshots': len(dates), 'commit': F[last]['commit'],
            'tokensModel': F[last].get('tokens_model'), 'tokensMissing': F[last].get('tokens_missing'), 'tokensTooBig': F[last].get('tokens_too_big'),
            'roslyn': avail, 'roslynTried': sum(1 for d in dates if d in R), 'languages': F[last].get('languages', {})}
    top = None
    if latest_r:
        top = {'date': latest_r['date'], 'reforge': latest_r.get('reforge_version'), **(latest_r.get('top') or {}),
               'assemblies': [{k: a.get(k) for k in ('section', 'locProd', 'locTest', 'files', 'classes', 'interfaces', 'methods',
                                                     'cognitiveAvg', 'cognitiveMax', 'maxClassLoc', 'exportedTypes', 'internalTypes', 'coveragePercent')}
                              for a in latest_r.get('assemblies') or []]}
    site = os.path.join(out, 'site'); dd = os.path.join(site, 'data'); os.makedirs(dd, exist_ok=True)
    for f in ('index.html', 'app.js', 'style.css'): shutil.copyfile(os.path.join(HERE, 'site', f), os.path.join(site, f))
    _dump(os.path.join(dd, 'meta.json'), meta); _dump(os.path.join(dd, 'series.json'), series)
    _dump(os.path.join(dd, 'sections.json'), secs); _dump(os.path.join(dd, 'top.json'), top)
    k = F[last]['totals']
    _dump(os.path.join(site, 'summary.json'), {
        'name': name, 'from': dates[0], 'to': last, 'snapshots': len(dates),
        'tokens': sum(v.get('tokens', 0) for v in k.values()), 'codeTokens': k.get('code', {}).get('tokens', 0),
        'testTokens': k.get('test', {}).get('tokens', 0), 'codeLines': k.get('code', {}).get('lines', 0),
        'commentShare': (k.get('code', {}).get('comment', 0) / ((k.get('code', {}).get('comment', 0) + k.get('code', {}).get('code', 0)) or 1)),
        'projects': F[last]['dotnet']['projects'], 'frameworks': F[last]['dotnet']['frameworks'],
        'roslynFrom': avail['from'] if avail else None, 'tokensMissing': F[last].get('tokens_missing')})
    return site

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
