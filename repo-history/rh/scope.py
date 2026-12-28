"""Solution scope: which solution a snapshot measures, and which project folders it names.

With classify.scope = "solution", files and churn count only paths inside a project folder the snapshot's
solution references, so tools, orphaned projects and repo-level files outside the solution are left out.
roslyn.solution may be one path or a list; the first that exists in the snapshot's tree wins, else the biggest
.slnx/.sln at the shallowest level.
"""
import os, re
from . import gitx

PROJ = re.compile(r'"([^"]+\.(?:csproj|vbproj|fsproj))"', re.I)
SLNX = re.compile(r'Path="([^"]+\.(?:csproj|vbproj|fsproj))"', re.I)

def pick(files, configured):
    """files: [(path, blob, size)]. Returns the solution path in the tree, or None."""
    sizes = {p: s for p, _, s in files}
    wanted = [configured] if isinstance(configured, str) else list(configured or [])
    for w in wanted:
        if w and w in sizes: return w
    if wanted and any(wanted): return None
    sols = [p for p in sizes if p.lower().endswith(('.sln', '.slnx'))]
    if not sols: return None
    depth = min(p.count('/') for p in sols)
    return max((p for p in sols if p.count('/') == depth), key=lambda p: sizes[p])

def project_files(repo, commit, sln):
    """Project files (repo-relative, '/') the solution references, in solution order."""
    text = gitx.git(repo, 'show', f'{commit}:{sln}', check=False) or ''
    base = os.path.dirname(sln)
    rx = SLNX if sln.lower().endswith('.slnx') else PROJ
    out = []
    for p in rx.findall(text):
        full = os.path.normpath(os.path.join(base, p.replace('\\', '/'))).replace('\\', '/')
        if full not in out: out.append(full)
    return out

def project_dirs(repo, commit, sln):
    """Folders (repo-relative, '/') of every project the solution references."""
    return {os.path.dirname(p) for p in project_files(repo, commit, sln)}

def resolve(repo, commit, cfg, files=None):
    """(solution path, set of project dirs) when classify.scope is 'solution', else (None, None)."""
    if cfg['classify'].get('scope', 'repo') != 'solution': return None, None
    files = files if files is not None else gitx.tree(repo, commit)
    sln = pick(files, cfg['roslyn']['solution'])
    return (sln, project_dirs(repo, commit, sln)) if sln else (None, set())
