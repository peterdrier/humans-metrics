#!/usr/bin/env python3
"""Measure changed source lines against stored coverage for the same commit."""

import ast
from collections import defaultdict
from datetime import timedelta
import json
import re

import coverage
from snapshot_windows import COMMIT, WINDOWS, ancestry_error, baseline, collect, dates_in, git

VERSION = 1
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


def window(repo, out, dates, day, head, days, settings):
    cutoff = day - timedelta(days=days)
    base_day = baseline(dates, cutoff)
    if base_day is None:
        return {'reason': f'No coverage baseline within seven days before {cutoff}'}
    base, error = snapshot(out, base_day, settings)
    if error:
        return {'reason': f'{base_day}: {error}'}
    error = ancestry_error(repo, base_day, base['commit'], head['commit'])
    if error:
        return {'reason': error}
    patch = git(repo, '-c', 'core.quotePath=true', 'diff', '-M', '-U0', '--inter-hunk-context=0',
                '--no-color', '--no-ext-diff', '--no-textconv', '--src-prefix=a/', '--dst-prefix=b/',
                base['commit'], head['commit'], '--')
    if patch.returncode:
        raise RuntimeError(patch.stderr.decode('utf-8', errors='replace').strip())
    changed = changed_lines(patch.stdout.decode('utf-8', errors='surrogateescape'))
    return dict(baseDate=str(base_day), baseCommit=base['commit'], **measure(changed, head['assemblies'], settings))


def measure_day(repo, out, dates, day, settings):
    head, error = snapshot(out, day, settings)
    windows = {str(days): {'reason': error} if error else window(repo, out, dates, day, head, days, settings)
               for days in WINDOWS}
    return dict(date=str(day), commit=head.get('commit'), collector_version=VERSION, windows=windows)


def main():
    collect(__doc__, 'coverage', 'changes', measure_day)


if __name__ == '__main__':
    main()
