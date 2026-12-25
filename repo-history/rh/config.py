"""Run configuration: built-in defaults, overridden by a TOML file (see ../example.toml)."""
import copy, os, tomllib

DEFAULTS = {
    'name': '',                 # display name; default: the repo folder's name
    'ref': '',                  # branch to walk; default origin/HEAD, else origin/main|master|develop, else HEAD
    'ref_until': [],            # [{until = "YYYY-MM-DD", ref = "..."}]: snapshots on or before `until` walk `ref` instead
                                # (first entry that covers the date wins), for a repo whose mainline moved between branches
    'first_parent': True,       # follow the mainline only when picking a snapshot's commit
    'start': '',                # first day considered; default the first commit
    'weekly_weeks': 52,         # weekly snapshots for this many weeks back from the latest week_day
    'step_weeks': 1,            # weeks between those snapshots (4: every 4 weeks)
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
        'scope': 'repo',        # repo: every path; solution: only paths inside projects the snapshot's solution references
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
        'reforge_version': '0.36.0',  # refuse to score with another version unless --any-reforge
        'solution': '',         # solution path in the repo; default: the root .slnx/.sln (largest), else the shallowest one
        'by_assembly': True,    # reforge snapshot --by-assembly (per-project size, complexity, surface counts)
        'score': False,         # with by_assembly: run reforge's default surface-score engine too (about 2x slower)
        'health': True,         # reforge health: top classes, methods, risk, plus coupling/cohesion and a risk histogram
        'surface': True,        # reforge surface-score --allow-degraded: score by rule and service edges (large solution: about +90 s)
        'cycles': True,         # reforge cycles --suggest: highest-leverage files to cut inside the core cycle
        'cycles_top': 10,
        'stop_after_failures': 3,   # walking back in time, give up after this many failed snapshots in a row
        'timeout_minutes': 60,
    },
    'churn': {
        'hotspot_weeks': 12,    # hotspots: files with the most changed lines over this many weeks up to the snapshot
        'hotspots': 20,
        'bus_factor_weeks': 52, # bus factor: authors (by e-mail, counted only) covering half the changed lines
        'age': True,            # share of lines by last-modified age, from git blame (sampled when over the budget)
        'age_seconds': 30,      # blame time budget per snapshot
        'age_workers': 4,
        'bot': r'\[bot\]|(^|[^a-z])bot@|dependabot|renovate|github-actions|greenkeeper|snyk|mergify|imgbot|azure-pipelines|'
               r'codebuild|jenkins|teamcity|semantic-release|whitesource|mend-bolt|pre-commit-ci|allcontributors',
        # AI: a Co-Authored-By trailer (or "Generated with ..." line, or the author) whose e-mail matches ai_email, or whose
        # name matches ai and that is plainly not a person (no e-mail, a noreply address, or a [bot] account)
        'ai': r'^(claude|copilot|github copilot|codex|openai|chatgpt|gpt-?\d|cursor|devin|gemini|aider|windsurf|codeium|amazon q|'
              r'codewhisperer|junie|cline|roo ?code|kiro|opencode|google-labs-jules|sweep|tabnine)\b',
        'ai_email': r'@anthropic\.com|@openai\.com|@cursor\.(com|sh)|cursoragent@|@devin\.ai|copilot@users\.noreply|aider\.chat|'
                    r'codeium\.com|windsurf\.com|google-labs-jules|gemini-code-assist',
    },
    'coverage': {
        'enabled': True,        # runs only where the snapshot's solution has SDK-style test projects; else `skipped`
        'every': 1,             # 1: every snapshot; N: every Nth snapshot (counted from the oldest) plus the latest
        'configuration': 'Debug',   # Debug: a Release config is broken more often (solution configuration maps)
        'include': [],          # regexes on the test project name: always run these (beats exclude)
        'exclude': [r'(^|[._])(Integration|E2E|EndToEnd|Acceptance|Functional|UI|Selenium|Playwright|Automation|'
                    r'Load|Perf|Performance|Smoke|Contract)(Tests?|Specs?)?($|[._])'],
        'exclude_packages': [r'^(DotNet\.)?Testcontainers', r'^Microsoft\.Playwright', r'^Selenium\.', r'^Reqnroll',
                             r'^SpecFlow', r'^Docker\.DotNet', r'^FlaUI', r'^Appium', r'^NBomber', r'^Ductus\.FluentDocker',
                             r'^Aspire\.Hosting\.Testing'],
        'assembly_exclude': [], # regexes on production section/assembly names left out of the denominator (mocks, simulators)
        'filter': '',           # dotnet test --filter for every project (VSTest syntax)
        'build_timeout_minutes': 30,
        'project_timeout_minutes': 15,
        'hang_timeout': '5m',   # --blame-hang-timeout
        'stop_after_failures': 3,   # walking back in time, give up after this many failed snapshots in a row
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
    # roslyn.tests / roslyn.test_filter were retired when coverage became its own producer
    old = {k: cfg['roslyn'].pop(k) for k in ('tests', 'test_filter') if k in cfg['roslyn']}
    if old.get('test_filter') and not cfg['coverage']['filter']: cfg['coverage']['filter'] = old['test_filter']
    if old: cfg['retired'] = sorted(f'roslyn.{k}' for k in old)
    return cfg

def find(out_dir, explicit):
    """--config wins; else <out>/config.toml if present; else defaults."""
    if explicit: return explicit
    p = os.path.join(out_dir, 'config.toml')
    return p if os.path.exists(p) else None
