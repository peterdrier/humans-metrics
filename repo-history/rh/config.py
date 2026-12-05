"""Run configuration: built-in defaults, overridden by a TOML file (see ../example.toml)."""
import copy, os, tomllib

DEFAULTS = {
    'name': '',                 # display name; default: the repo folder's name
    'ref': '',                  # branch to walk; default origin/HEAD, else origin/main|master|develop, else HEAD
    'first_parent': True,       # follow the mainline only when picking a snapshot's commit
    'start': '',                # first day considered; default the first commit
    'weekly_weeks': 52,         # weekly snapshots for this many weeks back from the latest week_day
    'week_day': 'sunday',       # end-of-week day each weekly snapshot is taken on
    'sections': {
        # How a path maps to a section, the unit the page splits by:
        #   project  the nearest folder holding a .csproj/.vbproj/.fsproj (named by that folder), else the top folder
        #   top      the top-level folder
        #   depth2   the first two folder levels (src/Foo)
        'mode': 'project',
        'rules': [],            # [{name, pattern}] regexes on the path, first match wins, tried before `mode`
        'strip': '',            # regex removed from section names on the page (a common prefix such as '^Contoso\\.')
        'fold_tests': True,     # Foo.Tests / Foo.UnitTests count toward section Foo (kind 'test')
    },
    'classify': {               # regexes on the path; first list that matches decides the kind
        'exclude': [r'(^|/)(bin|obj|node_modules|packages|bower_components|\.vs|\.git|\.idea)/',
                    r'(^|/)wwwroot/lib/', r'\.min\.(js|css)$', r'\.map$',
                    r'(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|packages\.lock\.json)$'],
        'generated': [r'(^|/)Migrations/', r'\.Designer\.cs$', r'\.g\.(i\.)?cs$', r'(^|/)Generated/',
                      r'(^|/)Service References/', r'(^|/)Connected Services/', r'(^|/)Reference\.cs$', r'\.edmx$'],
        'test': [r'(^|/)(tests?|specs?)/', r'[.](Unit|Integration|Functional|Acceptance|E2E)?Tests?/', r'\.Specs/',
                 r'(Tests?|Spec)\.(cs|vb|fs|js|ts|tsx)$', r'\.(test|spec)\.(js|ts|tsx|jsx)$'],
        'docs': [r'\.(md|markdown|rst|adoc|txt)$', r'(^|/)docs?/'],
        'code_ext': ['.cs', '.vb', '.fs', '.cshtml', '.vbhtml', '.razor', '.aspx', '.ascx', '.master', '.asax', '.ashx', '.asmx',
                     '.js', '.jsx', '.ts', '.tsx', '.mjs', '.vue', '.css', '.scss', '.less', '.sql', '.ps1', '.psm1', '.py',
                     '.sh', '.cmd', '.bat', '.xaml', '.java', '.go', '.rb', '.php', '.html', '.htm', '.cpp', '.c', '.h'],
    },
    'tokens': {
        'enabled': True,        # needs ANTHROPIC_API_KEY; without it the run continues and token columns stay incomplete
        'model': 'claude-opus-5-5',   # tokenizer; the same model the Humans series uses
        'max_bytes': 1_000_000, # bigger files are not counted (recorded as skipped)
        'workers': 8,
        'kinds': ['code', 'test', 'docs', 'other'],   # kinds that get exact counts ('generated' is skipped by default)
    },
    'roslyn': {
        'enabled': True,
        'reforge_version': '0.34.0',  # refuse to score with another version unless --any-reforge
        'solution': '',         # solution path in the repo; default: the root .slnx/.sln (largest), else the shallowest one
        'by_assembly': True,    # reforge snapshot --by-assembly (per-project size, complexity, surface counts)
        'score': False,         # with by_assembly: run reforge's default surface-score engine too (about 2x slower)
        'health': True,         # reforge health: top classes, methods, risk
        'tests': False,         # dotnet build + dotnet test under dotnet-coverage, coverage attributed per project
        'test_filter': '',
        'stop_after_failures': 3,   # walking back in time, give up after this many failed snapshots in a row
        'timeout_minutes': 60,
    },
}

def _merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict): _merge(base[k], v)
        else: base[k] = v
    return base

def load(path=None):
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        with open(path, 'rb') as f: _merge(cfg, tomllib.load(f))
    cfg['start'] = str(cfg['start'] or '')
    return cfg

def find(out_dir, explicit):
    """--config wins; else <out>/config.toml if present; else defaults."""
    if explicit: return explicit
    p = os.path.join(out_dir, 'config.toml')
    return p if os.path.exists(p) else None
