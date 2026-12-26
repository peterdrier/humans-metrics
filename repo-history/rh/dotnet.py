"""Shared plumbing for the producers that check a snapshot out and run .NET tools (roslyn, coverage)."""
import glob, os, shutil, signal, subprocess, tempfile, time
from . import gitx

ENV = {**os.environ, 'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1', 'MSBUILDDISABLENODEREUSE': '1',
       'DOTNET_CLI_USE_MSBUILD_SERVER': '0', 'DOTNET_SKIP_FIRST_TIME_EXPERIENCE': '1', 'UseSharedCompilation': 'false'}

def _kill_tree(p):
    """Kill a process and everything it started (dotnet test spawns test hosts that outlive their parent)."""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True)
    else:
        try: os.killpg(p.pid, signal.SIGKILL)
        except OSError: p.kill()

def run(cmd, cwd, timeout, env=None):
    """(exit, stdout, stderr, seconds). On timeout the whole process tree is killed and exit is -1."""
    t = time.time()
    kw = {'start_new_session': True} if os.name != 'nt' else {}
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', errors='replace',
                         env=env or ENV, **kw)
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out, err, round(time.time() - t)
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        try: out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired: out, err = '', ''
        return -1, out or '', (err or '') + f'\ntimed out after {timeout}s', round(time.time() - t)

def tool_version(cmd):
    try: return subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace', timeout=60).stdout.strip().splitlines()[0].split('+')[0]
    except (OSError, IndexError, subprocess.TimeoutExpired): return None

def pick_solution(tree, configured):
    if isinstance(configured, list):
        for c in configured:
            p = os.path.join(tree, c)
            if os.path.exists(p): return p
        return None
    if configured:
        p = os.path.join(tree, configured)
        return p if os.path.exists(p) else None
    for depth in range(0, 4):
        pat = os.path.join(tree, *(['*'] * depth))
        found = glob.glob(os.path.join(pat, '*.slnx')) + glob.glob(os.path.join(pat, '*.sln'))
        if found: return max(found, key=os.path.getsize)   # several at one level: the biggest names the most projects
    return None

def add_worktree(repo, commit):
    tree = os.path.realpath(tempfile.mkdtemp(prefix='rh'))   # realpath: the long form, as compilers write it into PDBs
    os.rmdir(tree)
    gitx.git(repo, 'worktree', 'add', '--detach', '-f', tree, commit)
    return tree

def drop_worktree(repo, tree):
    for _ in range(3):
        gitx.git(repo, 'worktree', 'remove', '--force', tree, check=False)
        if not os.path.exists(tree): break
        shutil.rmtree(tree, ignore_errors=True); time.sleep(2)   # Windows: a lingering build node may hold a file
    gitx.git(repo, 'worktree', 'prune', check=False)

def neutralize(tree):
    """Remove global.json (so the installed SDK measures every tree) and any reforge.surface-score.json (so every
    snapshot scores under reforge's defaults). Returns True when a global.json was removed."""
    for f in glob.glob(os.path.join(tree, '**', 'reforge.surface-score.json'), recursive=True): os.remove(f)
    found = glob.glob(os.path.join(tree, '**', 'global.json'), recursive=True)   # project folders can pin an SDK too
    for f in found: os.remove(f)
    return bool(found)
