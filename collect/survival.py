"""Count cohort lines that are unchanged in a later Git snapshot."""

import ast
from collections import defaultdict
from io import BytesIO
import re
import subprocess

from churnstats import DEFAULT, Kinds


HUNK = re.compile(rb'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def _ranges(repo, before, after, *, side):
    # Compare endpoint bytes even if a cohort source file later becomes binary.
    # For additions, retain Git's binary detection, as production churn does.
    binary = ['--text'] if side == 'old' else []
    patch = subprocess.run([
        'git', '-C', str(repo), '-c', 'core.quotePath=true', 'diff', '--patch',
        '--find-renames=50%', '--rename-empty', '-l0', '--unified=0',
        '--inter-hunk-context=0', '--diff-algorithm=myers', '--no-indent-heuristic',
        '--no-color', '--no-ext-diff', '--no-textconv', '--no-relative',
        '--src-prefix=a/', '--dst-prefix=b/', '--output-indicator-new=+',
        '--output-indicator-old=-', '--output-indicator-context= ', '--submodule=short',
        *binary, before, after, '--',
    ], capture_output=True, check=True).stdout
    header, prefix, group = (b'--- ', 'a/', 1) if side == 'old' else (b'+++ ', 'b/', 3)
    path = None
    in_hunks = False
    ranges = defaultdict(list)
    for line in BytesIO(patch):
        if line.startswith(b'diff --git '):
            path = None
            in_hunks = False
        elif not in_hunks and line.startswith(header):
            name = line[len(header):].removesuffix(b'\n').removesuffix(b'\t')
            if name.startswith(b'"'):
                name = ast.literal_eval('b' + name.decode('ascii'))
            name = name.decode('utf-8', errors='surrogateescape')
            path = name[len(prefix):] if name.startswith(prefix) else None
        elif line.startswith(b'@@ '):
            in_hunks = True
            match = HUNK.match(line)
            if path is not None and match:
                start = int(match[group])
                length = int(match[group + 1] or 1)
                if length:
                    ranges[path].append(range(start, start + length))
    return ranges


def _overlap(additions, removals):
    """Count intersecting lines across two sorted sequences of disjoint ranges."""
    total = 0
    removed = iter(removals)
    removal = next(removed, None)
    for addition in additions:
        while removal and removal.start < addition.stop:
            total += max(0, min(addition.stop, removal.stop) - max(addition.start, removal.start))
            if removal.stop > addition.stop:
                break
            removal = next(removed, None)
    return total


def measure(repo, base, cohort, head, settings):
    """Count added and replaced production lines by their section at the cohort commit.

    An endpoint diff measures survival. Intermediate edits that were reverted
    before the head snapshot have no effect on the count.
    """
    kind = Kinds({**DEFAULT, **(settings.get('churn') or {})})
    pattern = re.compile(settings['section_re'])
    renames = settings.get('renames') or {}
    additions = {path: ranges for path, ranges in _ranges(repo, base, cohort, side='new').items()
                 if kind(path) == 'prod'}
    removals = _ranges(repo, cohort, head, side='old') if additions else {}
    sections = defaultdict(lambda: dict(added=0, survived=0))
    for path, ranges in additions.items():
        match = pattern.search(path)
        name = match[1].removesuffix('.Contracts') if match else 'Other'
        section = sections[renames.get(name, name)]
        added = sum(map(len, ranges))
        section['added'] += added
        section['survived'] += added - _overlap(ranges, removals.get(path, ()))
    rows = [dict(section=name, **counts) for name, counts in sorted(sections.items())]
    return dict(added=sum(row['added'] for row in rows),
                survived=sum(row['survived'] for row in rows), sections=rows)
