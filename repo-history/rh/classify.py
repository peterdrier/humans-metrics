"""Path -> (section, kind). Kinds: code, test, docs, generated, other (config, data, markup), excluded."""
import os, re

PROJ_EXT = ('.csproj', '.vbproj', '.fsproj')
TEST_SUFFIX = re.compile(r'[.](Unit|Integration|Functional|Acceptance|E2E|Api|Web)?(Tests?|Specs?)$', re.I)

class Classifier:
    def __init__(self, cfg, paths, scope=None):
        c = cfg['classify']; s = cfg['sections']
        self.lists = [(k, [re.compile(p, re.I) for p in c[k]]) for k in ('exclude', 'generated', 'test', 'docs')]
        self.code_ext = tuple(e.lower() for e in c['code_ext'])
        self.rules = [(r['name'], re.compile(r['pattern'], re.I)) for r in s['rules']]
        self.mode, self.fold = s['mode'], s['fold_tests']
        self.strip = re.compile(s['strip']) if s['strip'] else None
        self.scope = sorted(scope, key=len, reverse=True) if scope is not None else None   # project dirs of the solution
        self.proj_dirs = sorted({os.path.dirname(p) for p in paths if p.lower().endswith(PROJ_EXT)
                                 and (scope is None or os.path.dirname(p) in scope)}, key=len, reverse=True)
        self._cache = {}

    def in_scope(self, path):
        return self.scope is None or any(path.startswith(d + '/') for d in self.scope if d)

    def kind(self, path):
        if not self.in_scope(path): return 'excluded'
        for k, rx in self.lists:
            if any(r.search(path) for r in rx): return 'excluded' if k == 'exclude' else k
        return 'code' if os.path.splitext(path)[1].lower() in self.code_ext else 'other'

    def section(self, path):
        d = path if self.rules else os.path.dirname(path)   # rules may match file names
        if d in self._cache: return self._cache[d]
        name = None
        for n, r in self.rules:
            if r.search(path): name = n; break
        if name is None:
            parts = path.split('/')
            if len(parts) == 1: name = '(root)'
            elif self.mode == 'top': name = parts[0]
            elif self.mode == 'depth2': name = '/'.join(parts[:2]) if len(parts) > 2 else parts[0]
            else:
                pd = next((x for x in self.proj_dirs if x and (path.startswith(x + '/'))), None)
                name = os.path.basename(pd) if pd else parts[0]
            if self.fold: name = TEST_SUFFIX.sub('', name) or name
            if self.strip: name = self.strip.sub('', name) or name
        self._cache[d] = name
        return name

    def is_test_project(self, path):
        pd = next((x for x in self.proj_dirs if x and path.startswith(x + '/')), None)
        return bool(pd and TEST_SUFFIX.search(os.path.basename(pd)))

    def classify(self, path):
        k = self.kind(path)
        if k in ('code', 'other') and self.is_test_project(path) and k == 'code': k = 'test'
        return self.section(path), k
