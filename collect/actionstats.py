#!/usr/bin/env python3
"""Collect daily GitHub Actions workflow runs by UTC creation date.

GitHub lists at most 1,000 results per filtered search. Split busy days into
smaller time ranges to collect all completed runs. Duration measures elapsed
wall time from run_started_at to updated_at. Billable minutes are not collected.

Version 2 preserves the daily totals and per-workflow success and failure
counts. Each workflow adds all conclusions, the number of valid duration
samples, and nearest-rank p50 and p90 durations in seconds. A workflow with
no valid duration samples has null percentiles.
"""
import argparse
from collections import Counter
import datetime as dt
from itertools import islice
import json
from math import ceil
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prstats import iso, paged
import target as tgt

VERSION = 2
SEARCH_LIMIT = 1000
SECOND = dt.timedelta(seconds=1)
DAY = dt.timedelta(days=1)


def runs_in_range(repo, start, end):
    created = f'{start.isoformat()}Z..{end.isoformat()}Z'
    runs = list(islice(paged(f'/repos/{repo}/actions/runs', created=created,
                           status='completed', key='workflow_runs'), SEARCH_LIMIT))
    if len(runs) < SEARCH_LIMIT:
        return runs
    if start == end:
        raise RuntimeError(f'Actions search reached {SEARCH_LIMIT} runs at {start.isoformat()}Z')

    midpoint = start + ((end - start) // SECOND // 2) * SECOND
    return runs_in_range(repo, start, midpoint) + runs_in_range(repo, midpoint + SECOND, end)


def wall_seconds(run):
    started = run.get('run_started_at')
    updated = run.get('updated_at')
    if not started or not updated:
        return None
    try:
        elapsed = (iso(updated) - iso(started)).total_seconds()
    except (TypeError, ValueError):
        return None
    return int(elapsed) if elapsed >= 0 else None


def day_record(day, runs):
    conclusions = Counter()
    events = Counter()
    workflows = {}
    reruns = 0
    count = 0
    for run in runs:
        if run['created_at'][:10] != day:
            continue
        count += 1
        conclusion = run['conclusion'] or 'none'
        conclusions[conclusion] += 1
        reruns += run['run_attempt'] > 1
        events[run['event']] += 1

        workflow = workflows.setdefault(run['name'], (Counter(), []))
        outcomes, durations = workflow
        outcomes[conclusion] += 1
        duration = wall_seconds(run)
        if duration is not None:
            durations.append(duration)

    summaries = {}
    for name, (outcomes, durations) in sorted(workflows.items()):
        durations.sort()
        samples = len(durations)
        summary = dict(runs=sum(outcomes.values()), failure=outcomes['failure'],
                       success=outcomes['success'], conclusions=dict(outcomes),
                       duration_samples=samples,
                       duration_p50_s=durations[ceil(0.5 * samples) - 1] if samples else None,
                       duration_p90_s=durations[ceil(0.9 * samples) - 1] if samples else None)
        if samples:
            summary['duration_s'] = sum(durations)
        summaries[name] = summary

    return dict(date=day, collector_version=VERSION, runs=count, conclusions=dict(conclusions),
                reruns=reruns, events=dict(events), workflows=summaries)


def collect(repos, outdir, start, end):
    """repos: owner/repo, or a function from an ISO day to the repos that served it."""
    if isinstance(repos, str):
        repos = (lambda repo: lambda day: [repo])(repos)
    records = []
    day = start
    while day <= end:
        start_time = dt.datetime.combine(day, dt.time.min)
        runs = [run for repo in repos(day.isoformat())
                for run in runs_in_range(repo, start_time, start_time + DAY - SECOND)]
        record = day_record(day.isoformat(), runs)
        records.append(record)
        print(f"  {day}: {record['runs']} runs", file=sys.stderr)
        day += DAY

    # Fetch the complete requested range before updating any saved files.
    outdir.mkdir(parents=True, exist_ok=True)
    for record in records:
        path = outdir / f"{record['date']}.json"
        if path.exists() and json.loads(path.read_bytes())['runs'] > record['runs']:
            # Retention can remove completed runs from historical listings.
            print(f'  {path.stem}: keeping existing record with more runs', file=sys.stderr)
            continue
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=outdir,
                                         delete=False) as output:
            json.dump(record, output, indent=1)
        tmp = Path(output.name)
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    print(f'actions: {len(records)} days {start}..{end}', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--gh', help="owner/repo (default: the target's gh)")
    parser.add_argument('--from', dest='d_from')
    parser.add_argument('--to', dest='d_to')
    tgt.add_arg(parser)
    args = parser.parse_args()
    target = tgt.load(args.target)
    outdir = Path(args.out) / 'actions'
    end = dt.date.fromisoformat(args.d_to) if args.d_to else dt.datetime.now(dt.timezone.utc).date() - DAY
    if args.d_from:
        start = dt.date.fromisoformat(args.d_from)
    else:
        have = sorted(outdir.glob('????-??-??.json'))
        start = dt.date.fromisoformat(have[-1].stem if have else target['start'])
    collect(args.gh or (lambda day: tgt.repos_on(target, day)), outdir, start, end)


if __name__ == '__main__':
    main()
