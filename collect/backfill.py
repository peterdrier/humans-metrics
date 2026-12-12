#!/usr/bin/env python3
"""Backfill Git-derived metrics one calendar month at a time from cached snapshots."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import subprocess
import sys

from snapshot_windows import COMMIT, WINDOWS, dates_in, git
import target

# Only these two producers write files. Their inputs are shared, read-only history.
COLLECTORS = (('coverage', 'changes', 'change_coverage.py'),
              ('reforge', 'evolution', 'evolution.py'))


def calendar(out):
    months = defaultdict(lambda: defaultdict(list))
    for source, _, _ in COLLECTORS:
        for day in dates_in(out / source):
            months[day.isoformat()[:7]][source].append(day)
    return months


def check_day(out, source, output, day):
    """Distinguish a missing result from an unavailable measurement."""
    name = f'{day}.json'
    path = out / output / name
    raw = json.loads((out / source / name).read_bytes())
    row = json.loads(path.read_bytes())
    if (not isinstance(raw, dict) or not isinstance(row, dict)
            or raw.get('date') != str(day) or row.get('date') != str(day)
            or not COMMIT.fullmatch(str(raw.get('commit')))
            or row.get('commit') != raw['commit']):
        raise ValueError(f'{path} does not match the {source} snapshot')
    if source == 'reforge' and any(row.get(k) != raw.get(k) for k in ('reforge_version', 'config_hash')):
        raise ValueError(f'{path} uses a different Reforge version or configuration')
    windows = row.get('windows')
    gaps = 0
    for period in WINDOWS:
        result = windows.get(str(period)) if isinstance(windows, dict) else None
        if not isinstance(result, dict):
            raise ValueError(f'{path} missing {period}-day window')
        if result.get('reason'):
            gaps += 1
            continue
        if not result.get('baseDate') or not result.get('baseCommit'):
            raise ValueError(f'{path} missing {period}-day baseline')
        if source == 'coverage':
            if not {'covered', 'measured'} <= result.keys():
                raise ValueError(f'{path} incomplete {period}-day coverage')
        else:
            for metric, field in (('survival', 'survived'), ('coupling', 'pairCount')):
                value = result.get(metric)
                if not isinstance(value, dict) or not (value.get('reason') or field in value):
                    raise ValueError(f'{path} incomplete {period}-day {metric}')
            gaps += any(result[k].get('reason') for k in ('survival', 'coupling'))
    return gaps


def process_month(args, month, inputs):
    counts = []
    for source, output, script in COLLECTORS:
        days = inputs.get(source, [])
        if days and not args.check:
            # Bound the output dates only. The collectors see every earlier baseline.
            cmd = [sys.executable, Path(__file__).with_name(script),
                   '--repo', args.repo, '--out', args.out, '--from', str(days[0]),
                   '--to', str(days[-1]), '--redo']
            if args.target:
                cmd.extend(['--target', args.target])
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        gaps = sum(check_day(args.out, source, output, day) for day in days)
        counts.append(f'{output}={len(days)} ({gaps} windows with gaps)')
    return f'{month} verified ' + ', '.join(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='With no arguments, show the plan.')
    parser.add_argument('--repo', type=Path, default=Path('../Humans'))
    parser.add_argument('--out', type=Path, default=Path('data'))
    parser.add_argument('--month', action='append', metavar='YYYY-MM', help='limit to one month, repeatable')
    parser.add_argument('--workers', type=int, help='maximum concurrent months, one per worker')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--plan', action='store_true', help='list available months without writing')
    mode.add_argument('--check', action='store_true', help='verify the selected outputs without collecting')
    target.add_arg(parser)
    args = parser.parse_args()
    if args.workers is not None and args.workers < 1:
        parser.error('--workers must be positive')
    months = calendar(args.out)
    if not months:
        parser.error(f'No coverage or Reforge snapshots under {args.out}')
    selected = sorted(set(args.month or months), reverse=True)
    for month in selected:
        if month not in months:
            parser.error(f'No snapshots for {month}. Use --plan to list available months.')
    if args.plan or not (args.check or args.workers or args.month):
        for month in selected:
            counts = ' '.join(f'{s}={len(months[month].get(s, []))}' for s, _, _ in COLLECTORS)
            print(month, counts)
        return 0
    if not args.check and git(args.repo, 'rev-parse', '--is-shallow-repository').stdout.strip() != b'false':
        parser.error('--repo must point to a full Git clone of the measured project')

    failed = []
    with ThreadPoolExecutor(max_workers=min(args.workers or 1, len(selected))) as pool:
        jobs = {pool.submit(process_month, args, month, months[month]): month for month in selected}
        for job in as_completed(jobs):
            try:
                print(job.result(), flush=True)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                failed.append(jobs[job])
                print(f'{jobs[job]} failed: {error}', file=sys.stderr)
    if failed:
        print('Retry months with ' + ' '.join(f'--month {m}' for m in sorted(failed)), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
