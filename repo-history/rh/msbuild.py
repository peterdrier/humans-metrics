"""Static MSBuild reading for the files producer: no MSBuild, no SDK, no restore, so it works on any historical tree.

Best effort, not an evaluation. For one project file it applies, in MSBuild's order:
  Directory.Build.props (the nearest one, plus each parent it imports through GetPathOfFileAbove or a relative Import)
  the project file, with any relative <Import> of a file in the tree followed
  Directory.Build.targets (same lookup)
and Directory.Packages.props for Central Package Management. Conditions are evaluated against the properties set
so far plus MSBuildProjectName, Configuration=Debug and Platform=AnyCPU; string functions EndsWith, StartsWith and
Contains on a property are understood, Exists() is taken as true, and a condition it cannot read counts as true.
SDK defaults and properties that targets compute are not modelled.
"""
import os, re, xml.etree.ElementTree as ET
from .facts import decode

PROPS_OF_INTEREST = ['Nullable', 'TreatWarningsAsErrors', 'WarningsAsErrors', 'NoWarn', 'EnableNETAnalyzers', 'AnalysisLevel',
                     'AnalysisMode', 'EnforceCodeStyleInBuild', 'ImplicitUsings', 'LangVersion', 'CodeAnalysisRuleSet',
                     'RunAnalyzers', 'TargetFramework', 'TargetFrameworks', 'TargetFrameworkVersion', 'AssemblyName',
                     'IsTestProject', 'OutputType', 'TestingPlatformDotnetTestSupport', 'UseMicrosoftTestingPlatformRunner',
                     'ManagePackageVersionsCentrally']
FUNC = re.compile(r"\$\((\w+)\.(EndsWith|StartsWith|Contains)\(\s*'([^']*)'\s*\)\)", re.I)
PROP = re.compile(r'\$\((\w+)\)')
IMPORT_ABOVE = re.compile(r'GetPathOfFileAbove\(\s*\'?([\w.]+)', re.I)

def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and '}' in el.tag: el.tag = el.tag.split('}', 1)[1]
    return root

def parse(text):
    if not text: return None
    try: return _strip_ns(ET.fromstring(text.encode('utf-8')))
    except ET.ParseError:
        try: return _strip_ns(ET.fromstring(re.sub(r'<\?xml[^>]*\?>', '', text)))
        except ET.ParseError: return None

def expand(value, props, depth=0):
    if value is None: return None
    if depth > 5 or '$(' not in value: return value
    return expand(PROP.sub(lambda m: props.get(m.group(1).lower(), ''), value), props, depth + 1)

def condition(cond, props):
    """True/False; True when the condition cannot be read."""
    if not cond or not cond.strip(): return True
    c = FUNC.sub(lambda m: "'true'" if _strfunc(props.get(m.group(1).lower(), ''), m.group(2), m.group(3)) else "'false'", cond)
    c = re.sub(r'(?i)exists\s*\(\s*\'[^\']*\'\s*\)', "'true'", c)
    c = re.sub(r'(?i)\$\(\[[^\]]+\]::[^)]*\)\)?', 'X', c)       # property functions: unknown
    c = PROP.sub(lambda m: props.get(m.group(1).lower(), ''), c)
    if '$(' in c or '@(' in c or '%(' in c: return True
    toks = re.findall(r"'[^']*'|==|!=|<=|>=|<|>|\(|\)|!|\b(?:and|or|true|false)\b|\S+", c, re.I)
    py = []
    for t in toks:
        tl = t.lower()
        if t.startswith("'"): py.append(repr(t[1:-1].strip().lower()))
        elif tl in ('and', 'or'): py.append(tl)
        elif tl in ('true', 'false'): py.append(repr(tl))
        elif t == '!': py.append('not ')
        elif t in ('==', '!=', '(', ')'): py.append(t)
        else: return True        # numeric comparisons and anything else: unknown
    try: return bool(_truthy(eval(' '.join(py), {'__builtins__': {}}, {})))
    except Exception: return True

def _strfunc(value, fn, arg):
    v, a = value.lower(), arg.lower()
    return {'endswith': v.endswith, 'startswith': v.startswith, 'contains': lambda x: x in v}[fn.lower()](a)

def _truthy(v):
    return v not in ('false', '', False) if isinstance(v, (str, bool)) else bool(v)

class Tree:
    """The files of one commit, read lazily: paths -> blob, and a reader for blob texts."""
    def __init__(self, files, raw):
        self.blob = {p: b for p, b, _ in files}
        self.lower = {p.lower(): p for p in self.blob}
        self.raw = raw            # {blob: bytes}, preloaded for every msbuild-ish file
        self._parsed = {}

    def root(self, path):
        if path not in self._parsed: self._parsed[path] = parse(decode(self.raw.get(self.blob.get(path), b'')) if path in self.blob else None)
        return self._parsed[path]

    def find(self, path):
        return self.lower.get(os.path.normpath(path).replace('\\', '/').lower())

    def above(self, start_dir, name):
        """Nearest `name` in start_dir or a parent folder, as a tree path, or None."""
        d = start_dir
        while True:
            p = self.find(f'{d}/{name}' if d else name)
            if p: return p
            if not d: return None
            d = os.path.dirname(d)

def _chain(tree, start_dir, name):
    """[path] of `name` files in import order (outermost first): the nearest, plus parents it imports."""
    out, d = [], start_dir
    while True:
        p = tree.above(d, name)
        if not p or p in out: break
        out.insert(0, p)
        root = tree.root(p)
        imports_parent = root is not None and any(
            IMPORT_ABOVE.search(i.get('Project', '')) or re.search(r'\.\.[\\/]+' + re.escape(name), i.get('Project', ''), re.I)
            for i in root.iter('Import'))
        if not imports_parent or not os.path.dirname(p): break
        d = os.path.dirname(os.path.dirname(p))
    return out

class Project:
    """Static facts for one project: properties, package references, project references."""
    def __init__(self, tree, path, config='Debug'):
        self.tree, self.path, self.dir = tree, path, os.path.dirname(path)
        name = os.path.splitext(os.path.basename(path))[0]
        self.props = {'msbuildprojectname': name, 'projectname': name, 'configuration': config, 'platform': 'AnyCPU',
                      'msbuildprojectdirectory': self.dir, 'solutiondir': ''}
        self.set_by = {}          # property -> file that set it last
        self.items = []           # (kind, include/update, metadata dict, cond-ok, file)
        self.seen = set()
        root = tree.root(path)
        self.ok = root is not None
        self.sdk = bool(root is not None and (root.get('Sdk') or root.find('Sdk') is not None or
                                             any('Sdk' in (i.attrib or {}) for i in root.iter('Import'))))
        for p in _chain(tree, self.dir, 'Directory.Build.props'): self._file(p)
        if root is not None: self._file(path)
        for p in _chain(tree, self.dir, 'Directory.Build.targets'): self._file(p)
        self.central_file = tree.above(self.dir, 'Directory.Packages.props')
        self.central = {}
        self.central_on = False
        if self.central_file:
            for p in _chain(tree, self.dir, 'Directory.Packages.props'): self._file(p, central=True)
            self.central_on = self.prop('ManagePackageVersionsCentrally', '').lower() == 'true'

    def prop(self, name, default=None):
        return self.props.get(name.lower(), default)

    def _file(self, p, central=False, depth=0):
        if p in self.seen or depth > 6: return
        self.seen.add(p)
        root = self.tree.root(p)
        if root is None: return
        here = os.path.dirname(p)
        self.props['msbuildthisfiledirectory'] = (here + '/') if here else ''
        self._walk(root, p, here, central, depth)

    def _walk(self, el, p, here, central, depth):
        for child in el:
            tag = child.tag if isinstance(child.tag, str) else ''
            if tag == 'PropertyGroup':
                if not condition(child.get('Condition'), self.props): continue
                for prop in child:
                    if not isinstance(prop.tag, str) or not condition(prop.get('Condition'), self.props): continue
                    self.props[prop.tag.lower()] = expand((prop.text or '').strip(), self.props)
                    self.set_by[prop.tag.lower()] = p
            elif tag == 'ItemGroup':
                gc = child.get('Condition')
                for it in child:
                    if not isinstance(it.tag, str): continue
                    meta = {m.tag.lower(): (m.text or '').strip() for m in it if isinstance(m.tag, str)}
                    meta.update({k.lower(): v for k, v in it.attrib.items()})
                    self.items.append((it.tag, meta, gc, it.get('Condition'), p, central))
            elif tag == 'Import':
                if not condition(child.get('Condition'), self.props): continue
                proj = child.get('Project') or ''
                if 'GetPathOfFileAbove' in proj or proj.lower().endswith(('sdk.props', 'sdk.targets')): continue
                target = self.tree.find(os.path.join(here, expand(proj, self.props).replace('\\', '/')))
                if target and not target.endswith(('Directory.Build.props', 'Directory.Build.targets', 'Directory.Packages.props')):
                    saved = self.props.get('msbuildthisfiledirectory')
                    self._file(target, central, depth + 1)
                    self.props['msbuildthisfiledirectory'] = saved
            elif tag == 'Choose':
                for w in child:
                    if w.tag == 'When' and condition(w.get('Condition'), self.props): self._walk(w, p, here, central, depth); break
                    if w.tag == 'Otherwise': self._walk(w, p, here, central, depth); break

    def _live(self):
        for kind, meta, gc, ic, p, central in self.items:
            if condition(gc, self.props) and condition(ic, self.props): yield kind, meta, p, central

    def packages(self):
        """{id: version or ''} after Update items and central versions; plus GlobalPackageReference."""
        refs, central = {}, {}
        for kind, meta, p, is_central in self._live():
            inc = expand(meta.get('include') or '', self.props)
            upd = expand(meta.get('update') or '', self.props)
            ver = expand(meta.get('versionoverride') or meta.get('version') or '', self.props)
            if kind == 'PackageVersion' and inc: central[inc.lower()] = (inc, ver)
            elif kind == 'GlobalPackageReference' and inc: refs[inc.lower()] = (inc, ver)
            elif kind == 'PackageReference':
                for x in (s.strip() for s in inc.split(';') if s.strip()):
                    refs[x.lower()] = (x, ver or refs.get(x.lower(), (x, ''))[1])
                for x in (s.strip() for s in upd.split(';') if s.strip()):
                    if x.lower() in refs and ver: refs[x.lower()] = (refs[x.lower()][0], ver)
        out = {}
        for k, (name, ver) in refs.items():
            if not ver and k in central: ver = central[k][1]
            out[name] = ver
        self.central = central
        return out

    def project_refs(self):
        """Repo paths of referenced projects that exist in the tree."""
        out = []
        for kind, meta, _, _ in self._live():
            if kind != 'ProjectReference': continue
            for inc in expand(meta.get('include') or '', self.props).split(';'):
                if not inc.strip(): continue
                t = self.tree.find(os.path.join(self.dir, inc.strip().replace('\\', '/')))
                if t: out.append(t)
        return out

    def hygiene(self):
        """Effective values of the build-hygiene properties (None when nothing sets them)."""
        g = lambda n: self.prop(n) or None
        nowarn = [c.strip() for c in re.split(r'[;,]', self.prop('NoWarn') or '') if c.strip() and '$(' not in c]
        return {'Nullable': g('Nullable'), 'TreatWarningsAsErrors': g('TreatWarningsAsErrors'), 'WarningsAsErrors': g('WarningsAsErrors'),
                'NoWarn': len(set(nowarn)), 'EnableNETAnalyzers': g('EnableNETAnalyzers'), 'AnalysisLevel': g('AnalysisLevel'),
                'AnalysisMode': g('AnalysisMode'), 'EnforceCodeStyleInBuild': g('EnforceCodeStyleInBuild'),
                'ImplicitUsings': g('ImplicitUsings'), 'LangVersion': g('LangVersion'), 'CodeAnalysisRuleSet': bool(g('CodeAnalysisRuleSet'))}

def packages_config(tree, project_dir):
    """{id: version} from packages.config next to a project (pre-SDK NuGet)."""
    p = tree.find(f'{project_dir}/packages.config' if project_dir else 'packages.config')
    root = tree.root(p) if p else None
    if root is None: return {}
    return {e.get('id'): e.get('version') or '' for e in root.iter('package') if e.get('id')}

def is_msbuild_file(path):
    low = path.lower()
    return low.endswith(('.csproj', '.vbproj', '.fsproj', '.props', '.targets')) or low.endswith('packages.config')

TEST_SUFFIX = re.compile(r'[.](Unit|Integration|Functional|Acceptance|E2E|Api|Web)?(Tests?|Specs?)$', re.I)
FRAMEWORKS = [('xunit', re.compile(r'^xunit(\.v3)?(\.core)?$', re.I)), ('nunit', re.compile(r'^nunit$', re.I)),
              ('mstest', re.compile(r'^(mstest(\.testframework)?|MSTest\.Sdk)$', re.I)), ('tunit', re.compile(r'^TUnit(\.Core)?$', re.I)),
              ('mspec', re.compile(r'^Machine\.Specifications$', re.I)), ('fixie', re.compile(r'^Fixie$', re.I))]

def test_info(name, pkgs, proj=None):
    """(is_test, runnable, framework, runner) for a project from its name, packages and properties.
    runnable: has a test host (Microsoft.NET.Test.Sdk, IsTestProject or MSTest.Sdk), so `dotnet test` can run it.
    runner: vstest | mtp | vstest-dll (see below)."""
    ids = {k.lower(): k for k in pkgs}
    fw = next((n for n, rx in FRAMEWORKS if any(rx.match(i) for i in ids)), None)
    prop = (lambda n: (proj.prop(n) or '').lower()) if proj else (lambda n: '')
    root = proj.tree.root(proj.path) if proj else None
    sdk_attr = (root.get('Sdk') or '').lower() if root is not None else ''
    runnable = 'microsoft.net.test.sdk' in ids or prop('IsTestProject') == 'true' or 'mstest.sdk' in ids or 'mstest.sdk' in sdk_attr
    adapter = any(re.match(r'^(NUnit3?TestAdapter|xunit\.runner\.visualstudio|MSTest\.TestAdapter)$', i, re.I) for i in ids)
    if prop('IsTestProject') == 'false': runnable = adapter = False
    suffix = bool(TEST_SUFFIX.search(name))
    is_test = runnable or (suffix and (fw is not None or (proj is not None and not proj.sdk)))
    mtp = ('xunit.v3' in ids or 'tunit' in ids or 'mstest.sdk' in ids or 'mstest.sdk' in sdk_attr or
           prop('TestingPlatformDotnetTestSupport') == 'true' or prop('UseMicrosoftTestingPlatformRunner') == 'true' or
           prop('EnableMSTestRunner') == 'true' or prop('EnableNUnitRunner') == 'true')
    # vstest      dotnet test in VSTest mode, with Microsoft.Testing.Platform's bridge switched off: on the .NET 10 SDK
    #             that bridge refuses VSTest mode, so an xunit.v3/MSTest project with a VSTest adapter runs through it
    # mtp         no VSTest adapter, Microsoft.Testing.Platform only: the built test application is run directly
    # vstest-dll  a test adapter but no Microsoft.NET.Test.Sdk (common in older SDK-style net4x trees): `dotnet test`
    #             skips the project, but `dotnet vstest <assembly>` runs it with the adapter copied next to the assembly
    if runnable and adapter: runner = 'vstest'
    elif mtp: runner = 'mtp'
    elif runnable: runner = 'vstest'
    elif adapter: runner = 'vstest-dll'
    else: runner = 'vstest'
    return is_test, runnable or adapter or (mtp and is_test), fw, runner
