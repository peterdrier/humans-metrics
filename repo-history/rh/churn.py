"""Churn producer: <out>/churn/<date>.json, the work between the previous snapshot and this one, plus trailing-window
knowledge signals at the snapshot. Git-only, so it runs on every snapshot.

Record: {date, commit, prev, days, commits, merges, authors, added, deleted, files, net_added, net_deleted,
  generated_added, generated_deleted, sections: {section: {added, deleted, commits}},
  who: {human|bot|ai: {commits, added, deleted}, models: {name: commits}, tools: {tool: commits}},
  prs: {count, merge_commits, subjects},
  hotspots: {weeks, files: [{path, lines, commits}]},
  bus_factor: {weeks, overall: {authors, bus_factor, top_share}, sections: {section: {...same}}},
  age: {buckets: {lt_3m, m3_12, y1_3, gt_3y}, lines_blamed, lines_total, files_blamed, files_total, sampled, seconds}}
added/deleted sum every non-merge commit reachable from this snapshot and not from the previous one (work done);
net_added/net_deleted are the plain diff between the two snapshots (what changed). Lines in generated or excluded
paths are kept apart (a regenerated migration or lockfile is not work). Authors are counted by e-mail, never named
or stored; who/bus_factor keep counts only. See README "Record fields" for how bots and AI co-authors are told apart.
"""
import collections, concurrent.futures as cf, datetime as dt, random, re, subprocess, time
from . import gitx, VERSIONS
from .classify import Classifier
from . import scope as scopemod

PR_SUBJECT = re.compile(r'\(#(\d+)\)\s*$|^Merge pull request #(\d+)|^Merged PR (\d+):|\(pull request #(\d+)\)|^Merge branch .* into .* \(#(\d+)\)', re.I)
COAUTHOR = re.compile(r'^\s*co-authored-by:\s*(.+?)\s*$', re.I | re.M)
GENERATED_WITH = re.compile(r'generated (with|by) \[?([\w .-]+?)\]?(\(|$)', re.I | re.M)
TOOLS = [('Claude', r'claude|anthropic'), ('Copilot', r'copilot'), ('Codex', r'codex'), ('ChatGPT', r'openai|chatgpt|\bgpt'),
         ('Cursor', r'cursor'), ('Devin', r'devin'), ('Gemini', r'gemini|jules'), ('Aider', r'aider'), ('Windsurf', r'windsurf|codeium'),
         ('Amazon Q', r'amazon q|codewhisperer'), ('Junie', r'junie'), ('Cline', r'cline|roo ?code'), ('Other AI', r'.')]

def _path(p):
    if ' => ' in p:   # rename: a/{b => c}/d or b => c
        if '{' in p: pre, rest = p.split('{', 1); mid, post = rest.split('}', 1); p = pre + mid.split(' => ')[1] + post
        else: p = p.split(' => ')[1]
        p = p.replace('//', '/')
    return p

def _log(repo, *args):
    """[(sha, email, name, time, parents, subject, body, [(path, added, deleted)])]."""
    out = gitx.git(repo, 'log', *args, '--numstat', '--format=%x1e%H%x1f%ae%x1f%an%x1f%ct%x1f%P%x1f%s%x1f%b%x1d')
    res = []
    for chunk in out.split('\x1e')[1:]:
        head, _, stat = chunk.partition('\x1d')
        sha, email, name, ts, parents, subj, body = head.split('\x1f', 6)
        rows = []
        for line in stat.splitlines():
            p = line.split('\t')
            if len(p) != 3: continue
            a, d = (0, 0) if p[0] == '-' else (int(p[0]), int(p[1]))
            rows.append((_path(p[2]), a, d))
        res.append((sha, email.strip().lower(), name.strip(), int(ts or 0), parents.split(), subj, body, rows))
    return res

def who_of(email, name, body, rx):
    """('human'|'bot'|'ai', [AI co-author names], [tools]). rx: (bot, ai name, ai e-mail) compiled patterns."""
    bot_rx, ai_rx, mail_rx = rx
    def is_ai(n, mail):
        return bool(mail and mail_rx.search(mail)) or (bool(ai_rx.search(n)) and (not mail or 'noreply' in mail.lower() or bool(bot_rx.search(n))))
    ai = []
    for v in COAUTHOR.findall(body or ''):
        m = re.match(r'(.*?)\s*<([^>]*)>\s*$', v)
        n, mail = (m.group(1).strip(), m.group(2)) if m else (v.strip(), '')
        if is_ai(n, mail): ai.append(n or mail)
    ai += [m.group(2).strip() for m in GENERATED_WITH.finditer(body or '') if ai_rx.search(m.group(2).strip())]
    if is_ai(name, email) or (ai_rx.search(name) and bot_rx.search(f'{name} {email}')): ai.append(name)   # agent accounts
    tools = sorted({next(t for t, r in TOOLS if re.search(r, n, re.I)) for n in ai})
    if ai: return 'ai', sorted(set(ai)), tools
    if bot_rx.search(f'{name} {email}'): return 'bot', [], []
    return 'human', [], []

def _bus(lines_by_author):
    tot = sum(lines_by_author.values())
    if not tot: return {'authors': len(lines_by_author), 'bus_factor': 0, 'top_share': None}
    acc = k = 0
    for v in sorted(lines_by_author.values(), reverse=True):
        acc += v; k += 1
        if acc * 2 >= tot: break
    return {'authors': len(lines_by_author), 'bus_factor': k, 'top_share': round(max(lines_by_author.values()) / tot, 3)}

def age(repo, commit, paths_lines, snap_ts, budget, workers):
    """Share of lines by last-modified age (git blame), files taken in a seeded random order until the time budget runs out."""
    buckets = collections.Counter(); t0 = time.time()
    order = sorted(paths_lines); random.Random(commit).shuffle(order)
    total = sum(paths_lines.values()); blamed_lines = blamed_files = 0
    def blame(path):
        if time.time() - t0 > budget: return path, None
        try:   # one slow file must not overrun the budget
            out = subprocess.run(['git', '-c', 'core.longpaths=true', '-C', repo, 'blame', '--incremental', commit, '--', path],
                                 capture_output=True, env=gitx.ENV, timeout=max(2, budget - (time.time() - t0) + 5)).stdout.decode('utf-8', 'replace')
        except subprocess.TimeoutExpired: return path, None
        times, cur, res = {}, None, []
        for line in out.splitlines():
            parts = line.split(' ')
            if len(parts) == 4 and len(parts[0]) == 40 and parts[1].isdigit():
                cur = parts[0]; res.append((cur, int(parts[3])))
            elif line.startswith('committer-time ') and cur: times[cur] = int(line.split()[1])
        return path, [(times.get(s, snap_ts), n) for s, n in res]
    with cf.ThreadPoolExecutor(max(1, workers)) as ex:
        for path, rows in ex.map(blame, order):
            if rows is None: continue
            blamed_files += 1
            for ts, n in rows:
                days = (snap_ts - ts) / 86400; blamed_lines += n
                buckets['lt_3m' if days < 91 else 'm3_12' if days < 365 else 'y1_3' if days < 3 * 365 else 'gt_3y'] += n
    n = sum(buckets.values()) or 1
    return {'buckets': {k: round(buckets[k] / n, 4) for k in ('lt_3m', 'm3_12', 'y1_3', 'gt_3y')},
            'lines_blamed': blamed_lines, 'lines_total': total, 'files_blamed': blamed_files, 'files_total': len(paths_lines),
            'sampled': blamed_files < len(paths_lines), 'seconds': round(time.time() - t0, 1)}

def collect(repo, date, commit, prev_date, prev_commit, cfg, text_lines=None):
    """text_lines: optional callable blob -> line count (the files producer's cache), for the age denominator."""
    cc = cfg['churn']; rx = (re.compile(cc['bot'], re.I), re.compile(cc['ai'], re.I), re.compile(cc['ai_email'], re.I))
    rng = f'{prev_commit}..{commit}' if prev_commit else commit
    tree = gitx.tree(repo, commit)
    cl = Classifier(cfg, [p for p, _, _ in tree], scopemod.resolve(repo, commit, cfg, tree)[1])
    sec = collections.defaultdict(collections.Counter)
    tot = collections.Counter(); authors = set(); commits = merges = 0
    who = {k: collections.Counter(commits=0, added=0, deleted=0) for k in ('human', 'bot', 'ai')}
    models, tools = collections.Counter(), collections.Counter()
    prs, pr_merge, pr_subject = set(), 0, 0
    for sha, email, name, ts, parents, subj, body, rows in _log(repo, rng):
        m = PR_SUBJECT.search(subj)
        if m:
            prs.add(next(g for g in m.groups() if g))
            if len(parents) > 1: pr_merge += 1
            else: pr_subject += 1
        if len(parents) > 1: merges += 1; continue
        authors.add(email); commits += 1
        kind, ai_names, ai_tools = who_of(email, name, body, rx)
        who[kind]['commits'] += 1
        for n in ai_names: models[n] += 1
        for t in ai_tools: tools[t] += 1
        touched = set()
        for path, a, d in rows:
            s, k = cl.classify(path)
            if k in ('generated', 'excluded'):
                tot['generated_added'] += a; tot['generated_deleted'] += d; continue
            tot['added'] += a; tot['deleted'] += d; tot['files'] += 1
            who[kind]['added'] += a; who[kind]['deleted'] += d
            sec[s]['added'] += a; sec[s]['deleted'] += d; touched.add(s)
        for s in touched: sec[s]['commits'] += 1
    net = collections.Counter()   # the diff between the two snapshots: what stayed changed, rewrites inside the period cancel
    if prev_commit:
        for line in gitx.git(repo, 'diff', '--numstat', '--no-renames', prev_commit, commit).splitlines():
            p = line.split('\t')
            if len(p) != 3 or p[0] == '-' or cl.classify(p[2])[1] in ('generated', 'excluded'): continue
            net['net_added'] += int(p[0]); net['net_deleted'] += int(p[1])
    # Trailing windows up to the snapshot: hotspots and bus factor, from one log pass
    snap_ts = int(gitx.git(repo, 'show', '-s', '--format=%ct', commit).strip())
    in_tree = {p for p, _, _ in tree}
    hw, bw = cc['hotspot_weeks'], cc['bus_factor_weeks']
    since = snap_ts - max(hw, bw) * 7 * 86400
    hot = collections.defaultdict(lambda: [0, 0])
    by_sec = collections.defaultdict(collections.Counter); overall = collections.Counter()
    for sha, email, name, ts, parents, subj, body, rows in _log(repo, '--no-merges', f'--since={since}', commit):
        kind = who_of(email, name, body, rx)[0]
        for path, a, d in rows:
            s, k = cl.classify(path)
            if k in ('generated', 'excluded'): continue
            if ts >= snap_ts - hw * 7 * 86400 and path in in_tree and k in ('code', 'test'):
                h = hot[path]; h[0] += a + d; h[1] += 1
            if ts >= snap_ts - bw * 7 * 86400 and kind != 'bot':
                by_sec[s][email] += a + d; overall[email] += a + d
    top = sorted(hot.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))[:cc['hotspots']]
    rec = {'date': date, 'commit': commit[:12], 'prev': prev_commit[:12] if prev_commit else None, 'prev_date': prev_date,
           'days': (dt.date.fromisoformat(date) - dt.date.fromisoformat(prev_date)).days if prev_date else None,
           'version': VERSIONS['churn'], 'commits': commits, 'merges': merges, 'authors': len(authors), **dict(tot), **dict(net),
           'sections': {k: dict(v) for k, v in sorted(sec.items())},
           'who': {**{k: dict(v) for k, v in who.items()}, 'models': dict(models.most_common()), 'tools': dict(tools.most_common())},
           'prs': {'count': len(prs), 'merge_commits': pr_merge, 'subjects': pr_subject},
           'hotspots': {'weeks': hw, 'files': [{'path': p, 'lines': v[0], 'commits': v[1]} for p, v in top]},
           'bus_factor': {'weeks': bw, 'overall': _bus(overall), 'sections': {s: _bus(v) for s, v in sorted(by_sec.items())}}}
    if cc['age']:
        lines = {}
        for p, b, size in tree:
            if cl.classify(p)[1] in ('code', 'test'):
                n = text_lines(b) if text_lines else None
                if n is None or n > 0: lines[p] = n or 0
        rec['age'] = age(repo, commit, lines, snap_ts, cc['age_seconds'], cc['age_workers'])
    return rec
