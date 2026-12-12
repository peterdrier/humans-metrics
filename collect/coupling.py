"""Find section pairs that co-change without a direct dependency at the window head."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
import posixpath
import re
import subprocess
from xml.etree import ElementTree

from churnstats import DEFAULT, Kinds
from collect import line_counts


EXCLUDED = {'Base', 'Analyzers', 'Web'}
MAX_SECTIONS = 5
MIN_TOGETHER = 3
MAX_PAIRS = 10


def git_bytes(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], capture_output=True, check=True).stdout


def canonical(name, renames):
    name = name.removesuffix('.Contracts')
    return renames.get(name, name)


def compile_pairs(repo, head, section_of):
    """Read literal compile references between tracked source projects at head."""
    projects = {}
    blobs = []
    for entry in git_bytes(repo, 'ls-tree', '-r', '-z', head, '--', 'src').split(b'\0'):
        if not entry:
            continue
        meta, raw_path = entry.split(b'\t', 1)
        _, kind, oid = meta.split()
        path = raw_path.decode('utf-8', errors='surrogateescape')
        if kind == b'blob' and path.endswith('.csproj') and (section := section_of(path)):
            projects[path] = section
            blobs.append((path, oid.decode('ascii')))

    pairs = set()
    for path, (_, body) in line_counts(repo, blobs).items():
        source = projects[path]
        for ref in ElementTree.fromstring(body).iterfind('.//{*}ProjectReference'):
            compile_output = ref.get('ReferenceOutputAssembly', ref.findtext('{*}ReferenceOutputAssembly', 'true'))
            if compile_output.strip().lower() == 'false':
                continue
            for include in ref.get('Include', '').split(';'):
                relative = include.strip().replace('\\', '/')
                destination = posixpath.normpath(posixpath.join(posixpath.dirname(path), relative))
                target = projects.get(destination)
                if target and source != target:
                    pairs.add(tuple(sorted((source, target))))
    return pairs


def commit_paths(repo, base, head):
    """Yield edited text paths per non-merge commit without reading commit messages."""
    data = git_bytes(repo, 'log', '--no-merges', '--no-show-signature', '--format=%x01%H', '-M',
                     '--no-ext-diff', '--no-textconv', '--numstat', '-z', f'{base}..{head}')
    fields = iter(data.split(b'\0'))
    commit, paths = None, []
    for field in fields:
        if field.startswith(b'\x01'):
            if paths:
                yield commit, paths
            commit, paths = field[1:].decode('ascii'), []
        elif field:
            added, deleted, path = field.split(b'\t', 2)
            if not path:
                # Git emits two extra NUL-terminated paths for renames.
                next(fields)
                path = next(fields)
            if added.strip() != b'-' and (int(added) or int(deleted)):
                paths.append(path.decode('utf-8', errors='surrogateescape'))
    if paths:
        yield commit, paths


def measure(repo, base, head, edges, settings):
    """Return eligible commit counts and the highest-ranked hidden co-change pairs."""
    kind = Kinds({**DEFAULT, **(settings.get('churn') or {})})
    pattern = re.compile(settings['section_re'])
    renames = settings.get('renames') or {}

    def section_of(path):
        match = pattern.search(path)
        if match:
            name = canonical(match[1], renames)
            if name not in EXCLUDED:
                return name
        return None

    direct = compile_pairs(repo, head, section_of)
    direct.update(tuple(sorted((canonical(edge['from'], renames), canonical(edge['to'], renames))))
                  for edge in edges)

    commits = broad = 0
    touches = Counter()
    together = Counter()
    examples = defaultdict(list)
    for commit, paths in commit_paths(repo, base, head):
        sections = {section for path in paths if kind(path) == 'prod' and (section := section_of(path))}
        if len(sections) > MAX_SECTIONS:
            broad += 1
        elif sections:
            commits += 1
            touches.update(sections)
            for pair in combinations(sorted(sections), 2):
                if pair in direct:
                    continue
                together[pair] += 1
                if len(examples[pair]) < 3:
                    examples[pair].append(commit)

    pairs = [dict(a=a, b=b, together=count, touchesA=touches[a], touchesB=touches[b], examples=examples[a, b])
             for (a, b), count in together.items() if count >= MIN_TOGETHER]

    def rank(row):
        count = row['together']
        union = row['touchesA'] + row['touchesB'] - count
        return -Fraction(count, union), -count, row['a'], row['b']

    pairs.sort(key=rank)
    return dict(commits=commits, broad=broad, pairCount=len(pairs), pairs=pairs[:MAX_PAIRS])
