"""Thin git wrappers. Output is decoded as UTF-8 on every OS (Windows would otherwise use cp1252)."""
import os, subprocess

ENV = {**os.environ, 'TZ': 'UTC', 'GIT_TERMINAL_PROMPT': '0'}

def git(repo, *args, input=None, check=True):
    p = subprocess.run(['git', '-c', 'core.longpaths=true', '-C', repo, *args], input=input,
                       capture_output=True, env=ENV)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args[:3])} failed: {p.stderr.decode('utf-8', 'replace').strip()[-500:]}")
    return p.stdout if isinstance(input, bytes) else p.stdout.decode('utf-8', 'replace')

def default_ref(repo):
    """origin/HEAD's branch when the clone has one, else the checked-out branch."""
    r = git(repo, 'symbolic-ref', '-q', '--short', 'refs/remotes/origin/HEAD', check=False).strip()
    if r: return r
    for b in ('origin/main', 'origin/master', 'origin/develop'):
        if git(repo, 'rev-parse', '-q', '--verify', b, check=False).strip(): return b
    return 'HEAD'

def first_commit_date(repo, ref):
    """Committer date (UTC) of the oldest commit on ref's first-parent line."""
    out = git(repo, 'log', ref, '--first-parent', '--max-parents=0', '--format=%cd', '--date=format-local:%Y-%m-%d')
    return min(out.split()) if out.strip() else None

def commit_at(repo, ref, date, first_parent=True):
    """Last commit on ref at or before the end of date (UTC): the snapshot's commit."""
    args = ['rev-list', '-1', f'--before={date}T23:59:59Z', ref]
    if first_parent: args.insert(1, '--first-parent')
    out = git(repo, *args, check=False).strip()
    return out or None

def commit_date(repo, sha):
    return git(repo, 'show', '-s', '--format=%cd', '--date=format-local:%Y-%m-%d %H:%M', sha).strip()

def tree(repo, commit):
    """[(path, blob, size)] for every file blob in the commit (submodules and links left out)."""
    files = []
    for e in git(repo, 'ls-tree', '-r', '-z', '--long', commit).split('\0'):
        if not e: continue
        meta, path = e.split('\t', 1)
        mode, kind, blob, size = meta.split()
        if kind != 'blob' or mode == '120000': continue
        files.append((path, blob, int(size)))
    return files

def read_blobs(repo, blobs):
    """{blob: bytes} via one cat-file --batch call."""
    blobs = list(dict.fromkeys(blobs))
    if not blobs: return {}
    out = git(repo, 'cat-file', '--batch', input=('\n'.join(blobs) + '\n').encode())
    res, i = {}, 0
    for b in blobs:
        nl = out.index(b'\n', i)
        head = out[i:nl].split()
        if len(head) < 3 or head[1] == b'missing':
            i = nl + 1; continue
        size = int(head[2]); res[b] = out[nl + 1:nl + 1 + size]; i = nl + 1 + size + 1
    return res
