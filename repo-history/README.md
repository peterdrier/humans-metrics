# repo-history

The humans-metrics pipeline, packaged for any git repo: weekly snapshots for the last year, monthly before
that, back to the first commit, rendered as a static page per repo. Built for running locally against
private repos (any git host), one command per repo, many repos in a batch.

What each snapshot measures, and what it needs:

| Producer | Needs | Goes back | What |
|---|---|---|---|
| `files` | git, cloc, `ANTHROPIC_API_KEY` | the first commit | Files, lines, cloc code/comment/blank and exact tokens, per kind (code, test, docs, other, generated) and per section; languages; .NET projects, SDK-style vs pre-SDK, target frameworks; the project-reference graph, NuGet packages, build hygiene, analyzers, a static test-method census, controllers/DbContexts/DbSets/migrations |
| `churn` | git | the first commit | Commits, merges, authors (counted, never named), lines added/deleted by those commits and as a net diff, per section; human/bot/AI-co-authored split and the AI tools seen; PRs; 12-week hotspots; 52-week bus factor per section; code age from git blame |
| `coverage` | .NET 10 SDK, dotnet-coverage | as far as the tree has SDK-style test projects | Line and branch coverage per production project, tests passed/failed/skipped per test project, from a Debug build of the snapshot |
| `roslyn` | .NET 10 SDK, reforge 0.36.0 | as far as Roslyn can load the tree | reforge's solution snapshot (reach, core, cycles, fan-out, cyclomatic, class sizes), per-project rows (with coverage when the coverage step ran), the top classes and methods, health detail, surface-score by rule and service edges, cycle-cut suggestions, projects that failed to load |

Each snapshot is the last commit on or before the date (UTC), following the first-parent line of the branch.
Old .NET Framework trees are expected to fail or load only partly under Roslyn: each Roslyn record says
`ok`, `partial` or `failed` and how much of the C# it saw, walking back from today it stops after three
failures in a row, and the page states the date where Roslyn metrics stop and why. The `files` and `churn`
series carry on to the first commit regardless.

## Prerequisites (Windows)

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e          # 3.11 or later; standard library only, no pip installs
winget install --id AlDanial.Cloc -e               # or: scoop install cloc / choco install cloc
winget install --id Microsoft.DotNet.SDK.10 -e     # reforge runs on .NET 10 and loads net8/net10 trees with it
dotnet tool install --global Reforge --version 0.36.0
dotnet tool install --global dotnet-coverage        # the coverage step
winget install --id Microsoft.NuGet -e              # optional: restores packages.config (pre-SDK) trees
```

Open a new terminal afterwards so PATH picks them up, then check: `git --version`, `py -3 --version`,
`cloc --version`, `reforge --version` (expect 0.36.0). A different reforge version is refused unless you pass
`--any-reforge`, so one series is never scored by two versions; to move on, change
`roslyn.reforge_version` and rerun with `--redo --steps roslyn`.

Exact token counts use Anthropic's free `count_tokens` endpoint. Set the key for the session:

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
```

Every token figure is an exact `count_tokens` result for that file version, minus the request's own
framing (measured once per run as the count of a one-character message, less one: 8 tokens today), so
a file's figure is its content alone. Nothing is estimated: a file the run could not count is left out of
the totals and the page says how many. reforge's cache stores counts with the framing included and takes
it off when it sums, so the two agree per file.

Without it the run still completes and the page measures size in lines; rerun with the key later and only
the token counts are filled in. Never commit the key or put it in a config file.

On macOS/Linux the same commands work with `python3`, `brew install cloc` / `apt install cloc`, and the
.NET 10 SDK from Microsoft's installer.

## Running one repo

```powershell
cd humans-metrics\repo-history
py -3 rh.py plan --repo D:\src\portal                         # the dates and commits it will measure; nothing else
py -3 rh.py run  --repo D:\src\portal --out D:\repo-history\portal
py -3 -m http.server -d D:\repo-history\portal\site          # then open http://localhost:8000
```

`--clone URL` clones into `--repo` when the folder is missing (full history; a shallow clone is unshallowed),
`--fetch` updates it first. The page fetches its data files, so open it through the server, not by
double-clicking `index.html`.

Runs are resumable: stop with Ctrl+C at any point and run the same command again. Each producer writes one
file per snapshot (`files/`, `churn/`, `coverage/`, `roslyn/` under `--out`), written atomically, and a record whose
commit and producer version still match is not redone. Per snapshot the steps run in the order files, churn,
coverage, roslyn, newest snapshot first. Useful flags: `--steps files,churn` (git-only producers), `--from/--to
YYYY-MM-DD` (a window), `--redo` (recompute the window).

Each producer has its own record version (`VERSIONS` in `rh/__init__.py`, written into each record as
`version`). Bumping one recomputes only that producer's records; records from before the split carry
`version: 4`, which every producer started from. Coverage and Roslyn records are also cached by commit: a
snapshot whose commit was already measured (by another date) copies that record (`reused_from`) instead of
rerunning. A Roslyn record made before coverage existed for its commit is redone once, so reforge can attribute
coverage per project.

## Many repos

List them in a TOML file (see `examples/repos.toml`) and run:

```powershell
py -3 rh.py batch --list D:\repo-history\repos.toml --root D:\repo-history
py -3 -m http.server -d D:\repo-history                       # index.html lists every repo, sortable
```

Each repo gets `<root>\<name>\` with its records and its own `site\`; a failing repo is logged and the batch
moves on. `rh.py portfolio --root D:\repo-history` rebuilds only the index page.

## Config

Optional, per repo: `<out>\config.toml` is picked up automatically, or pass `--config`. `example.toml`
lists every key with its default; `examples/humans.toml` is the one used for Humans. The keys that matter
most for a new repo:

- `[sections]`: how paths group on the page. The default, `project`, names a section after the folder that
  holds a `.csproj`/`.vbproj`/`.fsproj`, so each project is a section, tests fold into the project they
  test (`Foo.Tests` → `Foo`), and anything outside a project goes to its top-level folder. `rules` add
  regex overrides for whatever a team calls a feature; `strip` drops a shared prefix such as `Contoso.`.
- `[classify]`: which paths are excluded (build output, vendored libraries, lockfiles), generated
  (migrations, designer files, service references), tests or docs. Generated files are counted in lines but
  not token-counted.
- `[roslyn].solution` when the repo has several solutions at the root and the biggest is not the one to
  measure. The coverage step uses the same solution.
- `[coverage]`: on by default. It runs only where the snapshot's solution has SDK-style test projects, and records
  `skipped` otherwise. Set `every = 4` (every 4th snapshot plus the latest) to cut cost on long histories. Name
  integration suites the default `exclude` misses, and mocks or simulators to leave out of the denominator
  (`assembly_exclude`). Cost on a large solution: about 5 minutes per snapshot.
- `[churn]`: windows for hotspots and bus factor, the blame time budget for code age, and the bot and AI
  patterns.

## The shared cache

`%LOCALAPPDATA%\repo-history` (or `~/.cache/repo-history`; `--cache` to move it) holds per-file-version
facts keyed by git blob id: line counts, cloc counts (one file per cloc version) and token counts (one
file per model). A blob id is a hash of content, so the same file in two repos or two snapshots is counted
once, and the cache holds only ids and numbers, never code. That is why weekly snapshots after the first
are cheap. Keep it local: do not commit it to a shared or public repo.

## Output

```
<out>\run.json            what was run: name, ref, config, toolkit version, snapshot count
<out>\files\<date>.json   one per snapshot, per producer
<out>\churn\<date>.json
<out>\coverage\<date>.json  status ok | partial | failed | skipped, per-project coverage, per-test-project results
<out>\coverage\lines\<commit>.json.gz  merged line bitmaps per assembly and file (what reforge --coverage gets)
<out>\roslyn\<date>.json  status ok | partial | failed | no-solution, seen (share of C# lines loaded), error tail
<out>\site\               the page: index.html, app.js, style.css, data\*.json, summary.json (for the portfolio)
```

## Record fields

Fields added in files v5, churn v5, roslyn v5 and coverage v1. Older fields are described in each producer's
module docstring.

**files** (git-only; every snapshot)

```
tests: {methods, by_attribute: {Fact|Theory|Test|TestMethod|DataTestMethod|TestCase|TestCaseSource|SkippableFact|SkippableTheory: n},
        sections: {section: methods}, frameworks: {xunit|nunit|mstest|tunit|mspec|fixie: test projects}}
dotnet.references: {nodes: {project: {section, test, sdk, fan_in, fan_out}}, edges: [[from, to]], count, density}
dotnet.packages:   {distinct, references, central, packages_config_projects, multi_version,
                    items: {id: {versions: {version: projects}, projects}}}
dotnet.hygiene:    {static: true, projects: {project: {Nullable, TreatWarningsAsErrors, WarningsAsErrors, NoWarn (count),
                    EnableNETAnalyzers, AnalysisLevel, AnalysisMode, EnforceCodeStyleInBuild, ImplicitUsings, LangVersion,
                    CodeAnalysisRuleSet (bool), test}},
                    shares: {nullable, treat_warnings_as_errors, warnings_as_errors, net_analyzers, analysis_level,
                    enforce_code_style, implicit_usings, ruleset, no_warn}}
dotnet.analyzers:  {package id: projects}
dotnet.app:        {controllers, api_controllers, dbcontexts, dbsets, migrations}
```

- `tests.methods` counts methods carrying a test attribute, a regex census over C#/VB/F# sources, so it reaches
  back past where Roslyn or coverage can run. Several attributes on one method (`[Test]` plus `[TestCase]`s) count once.
- Projects are the in-scope ones, keyed by project file name with `sections.strip` applied. A project's
  `section` is the files producer's section, so `Foo.Tests` has section `Foo`.
- Hygiene values are the raw property strings after a **static** read: `Directory.Build.props` (and the parents it
  imports), the project file, its relative imports and `Directory.Build.targets`, with simple conditions
  evaluated for Debug|AnyCPU. There is no MSBuild evaluation, so SDK defaults and target-computed values are
  missing (`null` means nothing set it). The `net_analyzers` share counts the SDK default (on for net5+ SDK-style
  projects) when nothing sets it.
- Packages combine `PackageReference` (with `Update`, `VersionOverride` and Central Package Management's
  `PackageVersion`/`GlobalPackageReference`) and `packages.config`. A version is `?` when none could be resolved.
- `app` counts classes named `*Controller` that derive from a `*Controller` base, `[ApiController]`, classes
  deriving from `*DbContext`/`ObjectContext`, `DbSet<>` properties (code kind), and EF migration files
  (not `.Designer`, `ModelSnapshot` or EF6 `Configuration`).

**churn** (git-only; every snapshot)

```
who:        {human|bot|ai: {commits, added, deleted}, models: {co-author name: commits}, tools: {Claude|Copilot|...: commits}}
prs:        {count, merge_commits, subjects}
hotspots:   {weeks, files: [{path, lines, commits}]}
bus_factor: {weeks, overall: {authors, bus_factor, top_share}, sections: {section: {authors, bus_factor, top_share}}}
age:        {buckets: {lt_3m, m3_12, y1_3, gt_3y}, lines_blamed, lines_total, files_blamed, files_total, sampled, seconds}
```

- `who` covers the interval's non-merge commits. A commit is `ai` when a `Co-Authored-By` trailer, a "Generated
  with ..." line or the author itself is an AI tool (`churn.ai` / `churn.ai_email`; a name alone counts only for a
  noreply address, no address, or a `[bot]` account, so a colleague called Devin stays human). Otherwise it is `bot`
  when name or e-mail matches `churn.bot`, else `human`. `models` holds the trailer names, such as
  "Claude Opus 5.5", and never a person's name.
- `prs.count` is distinct PR numbers seen in the interval in squash subjects `(#N)`, `Merge pull request #N`,
  Azure DevOps `Merged PR N:` and Bitbucket `(pull request #N)`.
- `hotspots.files[].path` is repo-relative, the same form as `roslyn.health.files` keys, so the two join directly.
  Only code and test files present at the snapshot count.
- `bus_factor`: the fewest authors (counted by e-mail, never stored) whose changed lines reach half of the
  section's changed lines over the window, bots left out. `top_share` is the largest single author's share.
- `age`: share of code and test lines by the age of the commit that last touched them, relative to the snapshot's
  commit time. Files are blamed in a seeded random order until `churn.age_seconds` runs out; `sampled` says whether
  every file was reached.

**coverage** (`coverage/<date>.json`)

```
{date, commit, version, status: ok|partial|failed|skipped, reason (skipped), error (failed), solution, configuration,
 tool, sdk, sdk_override, reused_from,
 seconds: {worktree, build, tests, reduce, total},
 build: {exit, error},
 tests: {projects, passed, failed, skipped, total},
 coverage: {lines_covered, lines_valid, line_rate, branches_covered, branches_valid, branch_rate},
 projects: {section: {lines_covered, lines_valid, line_rate, branches_covered, branches_valid, branch_rate, files, assemblies: []}},
 test_projects: [{project, name, assembly, framework, runner: vstest|mtp|vstest-dll,
                  status: ok|tests-failed|crashed|timeout|not-built|excluded|legacy|not-runnable, reason,
                  exit, seconds, passed, failed, skipped, total, results: trx|stdout, error}],
 lines_file}
```

- `projects` is keyed by the files producer's section names, the same keys as `files.sections`. Only code-kind
  files inside the solution's projects count, so test projects, generated code and anything excluded stay out of
  the denominator. Production projects that no test touches are not instrumented and are missing from `projects`,
  so "no tests" is a separate signal.
- Runners: `vstest` is `dotnet test` in VSTest mode with the Microsoft.Testing.Platform bridge switched off. On the
  .NET 10 SDK the bridge refuses VSTest mode, which breaks xunit.v3 and MSTest 3 projects that still ship a VSTest
  adapter. `mtp` runs the built test application directly with `--report-trx`. `vstest-dll` runs
  `dotnet vstest <assembly>` for SDK-style projects with an adapter but no `Microsoft.NET.Test.Sdk`.
- `partial`: the build failed, or some project crashed, timed out or did not build. Red tests alone leave it `ok`.

**roslyn** (additions)

```
load_failures:  [{project, reason}]
build:          {clean, projects_loaded, projects_total, compile_errors, unresolved_refs, causes}   // reforge >= 0.36
coverage_from:  date of the coverage record passed to by-assembly --coverage
top.classes[] / top.risk[]: + {dependencies, dependents, instability, cohesion};  top.methods[]: + file
health:         {types, risk_histogram: [n for risk 0-9, 10-19, ... 90-100],
                 coupling: {avg_dependencies, avg_dependents, avg_instability, max_dependents: {name, file, count}},
                 cohesion: {avg, low_share, types_measured},
                 sections: {section: {types, mean_risk, high_risk, avg_instability, avg_cohesion}},
                 files: {path: [maxCyclomatic, lines, maxRisk]}}             (top 500 files by risk)
surface:        {total, surfaceTotal, implementationShapeTotal, testTotal, typesAnalyzed, byRule: {rule: points},
                 edges: [{from, to, count}], degraded, compilation_errors, unresolved_references,
                 groups: [{name, surfaceTotal, implementationShapeTotal, total}]}
cycles_suggest: {cycleCount, totalFiles, sccs: [{rank, size, pctOfCodebase}], suggestions: [{file, betweenness, fanOutInCore, fanInInCore}]}
seconds:        + {surface, cycles}
```

`load_failures` lists the projects MSBuildWorkspace could not load, taken from reforge's `workspace:` diagnostics.
`build` comes from reforge 0.36+: snapshot, by-assembly and health run with `--allow-degraded`, so a tree with a project that failed to load or compile errors is still scored, and `clean = false` (with reforge's causes) marks it. Rows from unclean trees under-count; the page flags them.
reforge's per-row `loadFailures` is only a count.

## How it compares with the Humans series

Run on Humans with `examples/humans.toml`: where a snapshot and a `data/stats` day share a commit, C#
production code lines agree to within a few dozen lines and the comment share to three decimals; the
Roslyn snapshot row equals the `data/reforge` row for the same commit. Each Roslyn snapshot runs
`dotnet restore` first: scored without it, reach and fan-out came out about 15% lower, because package
references did not resolve. repo-history totals count every text file by kind, while `collect.py` counts
the file types of each assembly, so only the C# figures line up one to one.

## Known limits

- Coverage needs a tree that builds under the installed SDK. Pre-SDK test projects (packages.config, NUnit 2,
  MSTest v1) are recorded as `legacy` and not attempted: they need Visual Studio's MSBuild and vstest.console.
  Old netcoreapp test hosts run with `DOTNET_ROLL_FORWARD=Major`. Tests that need a database, a network or
  Docker fail or time out unless excluded; that is recorded per test project and makes the snapshot `partial`.
- The files producer's MSBuild facts (packages, references, hygiene) come from a static read, not an evaluation:
  properties set by SDK targets, `Directory.Build.rsp` or complex conditions are not seen.

- Roslyn on pre-SDK projects: reforge often loads old `.csproj` files from source but without their
  references (`packages\` HintPaths, GAC assemblies), so reach and size are measured while cross-assembly
  semantics are weaker. `seen` shows how much code loaded; Windows with Visual Studio Build Tools may load
  more than Linux.
- Tokens use one tokenizer for the whole history, so figures compare across time and repos, not with what
  any model in use at the time would have counted.
- `count_tokens` is rate limited per account; a first run on a large repo can take a while, later runs only
  count new file versions.
- Authors are counted by e-mail, so one person with two addresses counts twice.
