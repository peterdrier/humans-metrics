"""Small, self-contained landing page dataset derived from the daily producers."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
from math import ceil
from pathlib import Path
from statistics import median

import coverage as covmod


def shift(day, delta):
    return (date.fromisoformat(day) + timedelta(days=delta)).isoformat()


def comparable(days, window):
    """Stop at a change of scoring regime, including mixed or estimated token counts."""
    if not days:
        return []
    last = days[-1]
    cutoff = shift(last['date'], -window)
    signature = ('version', 'config', 'tokSrc')
    rows = []
    for day in reversed(days):
        if day['date'] < cutoff or any(not last.get(k) or day.get(k) != last[k] for k in signature):
            break
        rows.append(day)
    return rows[::-1]


def score_summary(days, window):
    rows = comparable(days, window)
    points = []
    for day in rows:
        sol = day['sections'].get('(solution)', {})
        if sol.get('loc') and sol.get('score') is not None:
            points.append(dict(date=day['date'], loc=sol['loc'], score=sol['score'],
                               surf=sol.get('surf'), impl=sol.get('impl')))
    if len(points) < 2 or points[-1]['date'] != days[-1]['date']:
        return dict(points=points, moves=[], rules=[])
    base = next(d for d in rows if d['date'] == points[0]['date'])
    now = rows[-1]
    moves = []
    for name, row in now['sections'].items():
        if name == '(solution)' or row.get('score') is None:
            continue
        old = base['sections'].get(name, {})
        delta = row['score'] - old['score'] if old.get('score') is not None else None
        if delta:
            moves.append(dict(section=name, delta=delta))
    moves.sort(key=lambda m: (-abs(m['delta']), m['section']))
    rules = []
    if base.get('byRule') and now.get('byRule'):
        for name in sorted(base['byRule'].keys() | now['byRule'].keys()):
            delta = now['byRule'].get(name, 0) - base['byRule'].get(name, 0)
            if delta:
                rules.append(dict(name=name, delta=delta))
        rules.sort(key=lambda r: -abs(r['delta']))
    return dict(points=points, moves=moves[:3], rules=rules[:4])


def boundaries(records, points, renames):
    """Compare directed service dependencies, counting a mutual pair only once."""
    if len(points) < 2:
        return None

    def graph(day):
        counts = Counter()
        for edge in day['edges']:
            pair = tuple(renames.get(edge[k], edge[k]) for k in ('from', 'to'))
            if 'Base' not in pair and pair[0] != pair[1]:
                counts[pair] += edge.get('count', 0)
        return counts

    def mutual(edges):
        return {pair for pair in edges if pair[0] < pair[1] and pair[::-1] in edges}

    first, last = (records[p['date']] for p in (points[0], points[-1]))
    if first.get('edges') is None or last.get('edges') is None:
        return None
    before, after = graph(first), graph(last)
    added, removed = after.keys() - before.keys(), before.keys() - after.keys()
    growth = [(after[k] - before[k], *k) for k in before.keys() & after.keys() if after[k] > before[k]]
    return dict(start=first['date'], end=last['date'], before=len(before), after=len(after),
                added=len(added), removed=len(removed),
                newEdges=sorted(((after[k], *k) for k in added), reverse=True)[:3],
                growth=sorted(growth, reverse=True)[:3],
                mutual=len(mutual(after)), gained=sorted(mutual(after) - mutual(before)),
                lost=sorted(mutual(before) - mutual(after)))


def coverage_issue(record, doc, settings):
    tests = record.get('tests') or {}
    if tests.get('exit') or tests.get('failed') or tests.get('error'):
        return 'Test run failed or incomplete'
    if not doc:
        return 'Coverage report absent'
    if record.get('commit') != doc.get('commit') or record['date'] != doc.get('date'):
        return 'Coverage and Reforge snapshots differ'
    if 'coverage_settings' in doc and doc['coverage_settings'] != settings:
        return 'Coverage settings differ from target'
    tests = doc.get('tests') or {}
    if (doc.get('format') != 2 or doc.get('tool') != 'dotnet-coverage' or not doc.get('assemblies')
            or tests.get('exit') != 0 or tests.get('failed') or tests.get('error')):
        return 'Coverage report incomplete'
    return None


def coverage_groups(doc):
    groups = {}
    for files in doc['assemblies'].values():
        for path, entry in files.items():
            name = 'Razor' if path.endswith(('.cshtml', '.razor')) else (
                'Controllers' if '/Controllers/' in path.replace('\\', '/') else 'Other source')
            measured, covered = covmod.lines(entry)
            row = groups.setdefault(name, dict(name=name, measured=0, covered=0))
            row['measured'] += len(measured)
            row['covered'] += len(covered)
    return sorted(groups.values(), key=lambda r: r['covered'] - r['measured'])


def test_summary(root, records, target):
    settings = dict(test_filter=target.get('test_filter') or '', coverage_prefixes=target.get('coverage_prefixes', []))
    issues, latest = [], None
    for record in records:
        if not record.get('rows'):
            continue
        path = root / 'coverage' / (record['date'] + '.json')
        doc = json.loads(path.read_bytes()) if path.exists() else None
        issue = coverage_issue(record, doc, settings)
        if issue:
            issues.append(dict(date=record['date'], reason=issue))
        else:
            latest = doc
    if not latest:
        return dict(issues=issues, groups=[])
    return dict(issues=issues, date=latest['date'], commit=latest['commit'],
                groups=coverage_groups(latest))


def changes_summary(root, records, coverage):
    """Keep the per-day history small. File and section detail is for the latest snapshot."""
    commits = {d['date']: d['commit'] for d in records}
    bad = {d['date'] for d in coverage['issues']}
    history, latest = [], None
    for path in sorted((root / 'changes').glob('????-??-??.json')):
        day = json.loads(path.read_bytes())
        key = day['date']
        if key in bad or not day.get('commit') or commits.get(key, day['commit']) != day['commit']:
            continue
        point = dict(date=key)
        for period, row in day['windows'].items():
            if 'reason' not in row:
                base = row['baseDate']
                if base in bad or commits.get(base, row['baseCommit']) != row['baseCommit']:
                    day['windows'][period] = dict(reason='Baseline coverage no longer matches the saved snapshot.')
                    continue
                point[period] = [row['covered'], row['measured']]
        history.append(point)
        if key == coverage.get('date') and day['commit'] == coverage.get('commit'):
            latest = day
    return latest, history


def evolution_summary(root, records):
    """Keep the trends compact and reject data computed against replaced snapshots."""
    history, latest = [], None
    for path in sorted((root / 'evolution').glob('????-??-??.json')):
        day = json.loads(path.read_bytes())
        key = day['date']
        head = records.get(key)
        if not head or day['commit'] != head['commit']:
            continue
        point = dict(date=key)
        for period, row in day['windows'].items():
            if 'reason' in row:
                continue
            if records.get(row['baseDate'], {}).get('commit') != row['baseCommit']:
                day['windows'][period] = dict(reason='The start snapshot changed. Recompute this window.')
                continue
            retention, pairs = row['survival'], row['coupling']
            if 'reason' not in retention:
                if records.get(retention['fromDate'], {}).get('commit') != retention['fromCommit']:
                    row['survival'] = dict(reason='The origin snapshot changed. Recompute this window.')
                else:
                    point['survival' + period] = [retention['survived'], retention['added']]
                    # The complete per-section breakdown stays in the source record.
                    retention['sections'].sort(key=lambda s: (s['survived'] - s['added'], s['section']))
                    retention['sections'] = retention['sections'][:5]
            if (day.get('reforge_version') != head.get('reforge_version')
                    or day.get('config_hash') != head.get('config_hash') or head.get('edges') is None):
                row['coupling'] = dict(reason='The dependency graph is missing or has changed.')
            elif 'reason' not in pairs:
                point['pairs' + period] = pairs['pairCount']
        history.append(point)
        latest = day
    return latest, history


def ci_summary(actions, window):
    if not actions:
        return None
    end = actions[-1]['date']
    start = shift(end, 1 - window)
    rows = [r for r in actions if r['date'] >= start]
    counts = Counter()
    startup = Counter()
    for row in rows:
        counts.update(row['conclusions'])
        for name, wf in row['workflows'].items():
            failures = wf.get('conclusions', {}).get('startup_failure', 0)
            if failures:
                startup[name] += failures
    runs = sum(r['runs'] for r in rows)
    # A quiet scheduled job can disappear from the latest window entirely.
    jobs = []
    for name in ('Build and Test', 'Integration tests', 'E2E Tests (QA)'):
        seen = [r for r in actions if r['workflows'].get(name, {}).get('runs')]
        if not seen:
            continue
        good = next((r['date'] for r in reversed(seen) if r['workflows'][name].get('success')), None)
        current = [r['workflows'][name] for r in seen if r['date'] >= start]
        jobs.append(dict(name=name, last=seen[-1]['date'], passed=good,
                         runs=sum(w['runs'] for w in current),
                         failed=sum(w['failure'] for w in current)))
    return dict(start=start, end=end, days=len(rows), runs=runs, counts=dict(counts), jobs=jobs,
                startupByWorkflow=startup.most_common(),
                unattributed=counts['startup_failure'] - sum(startup.values()))


def pr_summary(raw, end, window):
    """Count PRs once. Review submissions exclude authors, bots and post-merge activity."""
    start = shift(end, 1 - window)
    merged = [r for r in raw if r.get('merged') and start <= r['merged'][:10] <= end]

    def metrics(pulls):
        hours = []
        reviewed = approved = 0
        for pr in pulls:
            reviews = [rv['state'] for rv in pr.get('reviews', [])
                       if rv.get('type') == 'User' and rv['by'].casefold() != pr['author'].casefold()
                       and rv.get('at') and rv['at'] <= pr['merged'] and rv['state'] != 'PENDING']
            reviewed += bool(reviews)
            approved += 'APPROVED' in reviews
            elapsed = datetime.fromisoformat(pr['merged'].replace('Z', '+00:00')) - datetime.fromisoformat(pr['created'].replace('Z', '+00:00'))
            hours.append(elapsed.total_seconds() / 3600)
        hours.sort()
        return dict(merged=len(pulls), reviewed=reviewed, approved=approved,
                    median=round(median(hours), 2) if hours else None,
                    p90=round(hours[ceil(.9 * len(hours)) - 1], 2) if hours else None)

    lanes = {lane: metrics([r for r in merged if r['lane'] == lane]) for lane in sorted({r['lane'] for r in merged})}
    return dict(start=start, end=end, lanes=lanes, **metrics(merged))


def overview(data, target, records, datasets):
    root = Path(data)
    days = datasets['secDays']
    coverage = test_summary(root, records, target)
    changes, history = changes_summary(root, records, coverage)
    datasets['changes'] = history
    by_date = {d['date']: d for d in records}
    evolution, datasets['evolution'] = evolution_summary(root, by_date)
    sources = {k: datasets[k][-1]['date'] if datasets[k] else None
               for k in ('git', 'churn', 'prs', 'actions', 'files', 'secDays', 'changes', 'evolution')}
    sources.update(stats=datasets['generated'], coverage=coverage.get('date'))
    cursor, raw = root / 'prs' / 'cursor.json', root / 'prs' / 'raw.jsonl'
    updated = json.loads(cursor.read_bytes()).get('pr_updated') if cursor.exists() else None
    pulls = []
    if updated and raw.exists():
        with raw.open(encoding='utf-8') as stream:
            pulls = [json.loads(line) for line in stream if line.strip()]
    windows = {}
    for window in (7, 28):
        score = score_summary(days, window)
        windows[str(window)] = dict(
            score=score, ci=ci_summary(datasets['actions'], window),
            edges=boundaries(by_date, score['points'], target.get('renames') or {}),
            prs=pr_summary(pulls, shift(updated[:10], -1), window) if pulls else None)
    last = days[-1] if days else {}
    regime = comparable(days, 30)
    rules = [d for d in regime if d.get('byRule')]
    return dict(repo=target.get('gh'), sources=sources, windows=windows, coverage=coverage,
                changes=changes, evolution=evolution, version=last.get('version'), config=last.get('config'),
                tokens=last.get('tokSrc'), failed=[r['date'] for r in datasets['secFailed']],
                scoreBase=regime[0]['date'] if len(regime) > 1 else None,
                ruleBase=rules[0]['date'] if len(rules) > 1 else None)
