#!/usr/bin/env python3
"""Measure changed source lines against stored coverage for the same commit."""

import argparse
import ast
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import coverage
import target


VERSION = 1
WINDOWS = (7, 28)
BASELINE_SLACK = timedelta(days=7)
COMMIT = re.compile(r'(?:[a-f0-9]{40}|[a-f0-9]{64})\Z')
HUNK = re.compile(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@')
GENERATED = re.compile(r'(^|/)(?:generated|migrations|obj)/|\.(?:g(?:\.i)?|designer|generated)\.(?:cs|cshtml|razor)$', re.I)
SOURCE_ROOT = re.compile(r'(?:^|/)(?=src/)')


def source_file(path):
    return path.startswith('src/') and path.endswith(('.cs', '.cshtml', '.razor')) and not GENERATED.search(path)


def changed_lines(patch):
    """Read new-side ranges from a zero-context Git patch."""
    path = None
    in_hunks = False
    changed = {}
    for line in patch.split('\n'):
        if line.startswith('diff --git '):
            path = None
            in_hunks = False
        elif not in_hunks and line.startswith('+++ '):
            name = line[4:].removesuffix('\t')
            if name.startswith('"'):
                name = ast.literal_eval('b' + name).decode('utf-8', errors='surrogateescape')
            path = name[2:] if name.startswith('b/') else None
        elif line.startswith('@@ '):
            in_hunks = True
            if path and source_file(path):
                hunk = HUNK.match(line)
                if hunk:
                    start, length = hunk.groups()
                    start, count = int(start), int(length) if length is not None else 1
                    if count:
                        changed.setdefault(path, set()).update(range(start, start + count))
    return changed


def coverage_index(assemblies, paths):
    """Match complete repo-relative paths and leave conflicting entries unresolved."""
    entries = {}
    for files in assemblies.values():
        for raw, entry in files.items():
            path = raw.replace('\\', '/')
            for match in SOURCE_ROOT.finditer(path):
                normalized = path[match.end():]
                if normalized in paths:
                    if entries.setdefault(normalized, entry) != entry:
                        entries[normalized] = None
                    break
    return entries


def measure(changed, assemblies, settings):
    entries = coverage_index(assemblies, changed)
    pattern = re.compile(settings['section_re'])
    renames = settings.get('renames', {})
    sections = defaultdict(lambda: dict(added=0, measured=0, covered=0, files=0))
    kinds = {kind: dict(added=0, measured=0, covered=0) for kind in ('C#', 'Razor')}
    unmatched = 0
    top = []
    for path, additions in changed.items():
        match = pattern.search(path)
        name = match[1].removesuffix('.Contracts') if match else 'Other'
        name = renames.get(name, name)
        entry = entries.get(path)
        measured, covered, missed = 0, 0, set()
        if entry is None:
            unmatched += 1
        else:
            all_measured, all_covered = coverage.lines(entry)
            measured_lines = additions & all_measured
            missed = measured_lines - all_covered
            measured = len(measured_lines)
            covered = measured - len(missed)
        values = dict(added=len(additions), measured=measured, covered=covered)
        section = sections[name]
        kind = 'C#' if path.endswith('.cs') else 'Razor'
        for key, value in values.items():
            section[key] += value
            kinds[kind][key] += value
        section['files'] += 1
        if missed:
            top.append(dict(path=path, section=name, **values, line=min(missed)))
    top.sort(key=lambda row: (row['covered'] - row['measured'], row['path']))
    rows = [dict(section=name, **values) for name, values in sorted(sections.items())]
    return dict(**{key: sum(row[key] for row in rows) for key in ('added', 'measured', 'covered')},
                unmatchedFiles=unmatched, byKind=kinds, sections=rows, top=top[:10])


def failed_tests(tests):
    return tests.get('exit', 0) != 0 or bool(tests.get('failed') or tests.get('error'))


def snapshot(out, day, settings):
    path = out / 'coverage' / f'{day}.json'
    try:
        doc = json.loads(path.read_bytes())
        reforge_path = out / 'reforge' / path.name
        reforge = json.loads(reforge_path.read_bytes()) if reforge_path.exists() else None
    except (OSError, ValueError):
        return {}, 'Coverage or Reforge record is unreadable'
    if not isinstance(doc, dict) or (reforge is not None and not isinstance(reforge, dict)):
        return {}, 'Coverage or Reforge record is invalid'
    commit = doc.get('commit')
    if doc.get('date') != str(day) or not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        return doc, 'Coverage snapshot identity is invalid'
    if reforge is not None and reforge.get('commit') != commit:
        return doc, 'Coverage commit differs from Reforge commit'
    expected_scope = dict(test_filter=settings.get('test_filter') or '', coverage_prefixes=settings['coverage_prefixes'])
    if 'coverage_settings' in doc and doc['coverage_settings'] != expected_scope:
        return doc, 'Stored coverage settings differ from the target'
    raw_tests = doc.get('tests') or {}
    reforge_tests = (reforge or {}).get('tests') or {}
    if (doc.get('format') != 2 or doc.get('tool') != 'dotnet-coverage'
            or not isinstance(raw_tests, dict) or raw_tests.get('exit') != 0 or failed_tests(raw_tests)
            or not isinstance(reforge_tests, dict) or failed_tests(reforge_tests)
            or not isinstance(doc.get('assemblies'), dict) or not doc['assemblies']):
        return doc, 'Coverage is missing, failed, or unsupported'
    return doc, None


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True)


def window(repo, out, dates, day, head, days, settings):
    cutoff = day - timedelta(days=days)
    i = bisect_right(dates, cutoff) - 1
    if i < 0 or dates[i] < cutoff - BASELINE_SLACK:
        return {'reason': f'No coverage baseline within seven days before {cutoff}'}
    base_day = dates[i]
    base, error = snapshot(out, base_day, settings)
    if error:
        return {'reason': f'{base_day}: {error}'}
    ancestor = git(repo, 'merge-base', '--is-ancestor', base['commit'], head['commit'])
    if ancestor.returncode != 0:
        if ancestor.returncode == 1:
            return {'reason': f'{base_day} is not an ancestor of the coverage commit'}
        return {'reason': f'Could not verify Git ancestry for {base_day}'}
    patch = git(repo, '-c', 'core.quotePath=true', 'diff', '-M', '-U0', '--inter-hunk-context=0',
                '--no-color', '--no-ext-diff', '--no-textconv', '--src-prefix=a/', '--dst-prefix=b/',
                base['commit'], head['commit'], '--')
    if patch.returncode:
        raise RuntimeError(patch.stderr.decode('utf-8', errors='replace').strip())
    changed = changed_lines(patch.stdout.decode('utf-8', errors='surrogateescape'))
    return dict(baseDate=str(base_day), baseCommit=base['commit'], **measure(changed, head['assemblies'], settings))


def dates_in(directory):
    dates = []
    for path in directory.glob('*.json'):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if str(day) == path.stem:
            dates.append(day)
    return sorted(dates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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
    dates = dates_in(args.out / 'coverage')
    if not dates:
        print('No stored coverage snapshots')
        return
    directory = args.out / 'changes'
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
        head, error = snapshot(args.out, day, settings)
        windows = {str(days): {'reason': error} if error else window(args.repo, args.out, dates, day, head, days, settings)
                   for days in WINDOWS}
        record = dict(date=str(day), commit=head.get('commit'), collector_version=VERSION, windows=windows)
        directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory) as staging:
            staged = Path(staging) / dest.name
            staged.write_text(json.dumps(record, separators=(',', ':')) + '\n', encoding='utf-8')
            staged.replace(dest)
        print(f'{day}: ' + ', '.join(f'{key}d {value.get("reason", "collected")}' for key, value in windows.items()))


if __name__ == '__main__':
    main()
