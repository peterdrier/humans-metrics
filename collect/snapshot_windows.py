"""Shared snapshot selection for Git metrics backed by stored daily commits."""
import argparse
from bisect import bisect_right
from datetime import date, timedelta
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import target

WINDOWS = (7, 28)
COMMIT = re.compile(r'(?:[a-f0-9]{40}|[a-f0-9]{64})\Z')


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True)


def dates_in(directory):
    dates = []
    for path in directory.glob('????-??-??.json'):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if str(day) == path.stem:
            dates.append(day)
    return sorted(dates)


def baseline(dates, cutoff):
    """Use a real snapshot up to a week before the cutoff, never a younger one."""
    i = bisect_right(dates, cutoff) - 1
    return dates[i] if i >= 0 and dates[i] >= cutoff - timedelta(days=7) else None


def ancestry_error(repo, day, base, head):
    result = git(repo, 'merge-base', '--is-ancestor', base, head)
    if result.returncode == 1:
        return f'{day} is not an ancestor of the measured commit'
    if result.returncode:
        # A shallow or incomplete clone must not permanently cache an unavailable window.
        raise RuntimeError(f'Could not verify Git ancestry for {day}. Check the local Git history.')
    return None


def collect(description, source, output, measure_day):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--from', dest='start', type=date.fromisoformat)
    parser.add_argument('--to', dest='end', type=date.fromisoformat)
    parser.add_argument('--redo', action='store_true')
    target.add_arg(parser)
    args = parser.parse_args()
    if args.start and args.end and args.start > args.end:
        parser.error('--from must precede or equal --to')
    if git(args.repo, 'rev-parse', '--git-dir').returncode:
        parser.error('--repo must name a Git repository')
    dates = dates_in(args.out / source)
    if not dates:
        print(f'No stored {source} snapshots')
        return
    directory = args.out / output
    existing = dates_in(directory)
    if args.start or args.end:
        selected = [day for day in dates if (not args.start or day >= args.start) and (not args.end or day <= args.end)]
    elif not existing:
        selected = dates[-1:]
    else:
        selected = [day for day in dates if day > existing[-1]]
        if args.redo and existing[-1] in dates:
            selected.insert(0, existing[-1])
    settings = target.load(args.target)
    for day in selected:
        dest = directory / f'{day}.json'
        if dest.exists() and not args.redo:
            continue
        record = measure_day(args.repo, args.out, dates, day, settings)
        directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory) as staging:
            staged = Path(staging) / dest.name
            staged.write_text(json.dumps(record, separators=(',', ':')) + '\n', encoding='utf-8')
            staged.replace(dest)
        print(f'{output} {day}: ' + ', '.join(f'{key}d {value.get("reason", "collected")}'
                                            for key, value in record['windows'].items()))
