# repo-history

The humans-metrics pipeline, packaged for any git repo: weekly snapshots for the last year, monthly before
that, back to the first commit, rendered as a static page per repo. Built for running locally against
private repos (any git host), one command per repo, many repos in a batch.

What each snapshot measures, and what it needs:

| Producer | Needs | Goes back | What |
|---|---|---|---|
| `files` | git, cloc, `ANTHROPIC_API_KEY` | the first commit | Files, lines, cloc code/comment/blank and exact tokens, per kind (code, test, docs, other, generated) and per section; languages; .NET projects, SDK-style vs pre-SDK, target frameworks |
| `churn` | git | the first commit | Commits, merges, authors (counted, never named), lines added/deleted by those commits and as a net diff, per section |
| `roslyn` | .NET 10 SDK, reforge 0.34.0 | as far as Roslyn can load the tree | reforge's solution snapshot (reach, core, cycles, fan-out, cyclomatic, class sizes), per-project rows, the top classes and methods; optionally build + tests + coverage |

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
dotnet tool install --global Reforge --version 0.34.0
dotnet tool install --global dotnet-coverage        # only for roslyn.tests = true
winget install --id Microsoft.NuGet -e              # optional: restores packages.config (pre-SDK) trees
```

Open a new terminal afterwards so PATH picks them up, then check: `git --version`, `py -3 --version`,
`cloc --version`, `reforge --version` (expect 0.34.0). A different reforge version is refused unless you pass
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
file per snapshot (`files/`, `churn/`, `roslyn/` under `--out`), written atomically, and a record whose
commit still matches is not redone. Useful flags: `--steps files,churn` (skip Roslyn), `--from/--to
YYYY-MM-DD` (a window), `--redo` (recompute the window).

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
  measure.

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
<out>\roslyn\<date>.json  status ok | partial | failed | no-solution, seen (share of C# lines loaded), error tail
<out>\site\               the page: index.html, app.js, style.css, data\*.json, summary.json (for the portfolio)
```

## How it compares with the Humans series

Run on Humans with `examples/humans.toml`: where a snapshot and a `data/stats` day share a commit, C#
production code lines agree to within a few dozen lines and the comment share to three decimals; the
Roslyn snapshot row equals the `data/reforge` row for the same commit. Each Roslyn snapshot runs
`dotnet restore` first: scored without it, reach and fan-out came out about 15% lower, because package
references did not resolve. repo-history totals count every text file by kind, while `collect.py` counts
the file types of each assembly, so only the C# figures line up one to one.

## Known limits

- Roslyn on pre-SDK projects: reforge often loads old `.csproj` files from source but without their
  references (`packages\` HintPaths, GAC assemblies), so reach and size are measured while cross-assembly
  semantics are weaker. `seen` shows how much code loaded; Windows with Visual Studio Build Tools may load
  more than Linux.
- Tokens use one tokenizer for the whole history, so figures compare across time and repos, not with what
  any model in use at the time would have counted.
- `count_tokens` is rate limited per account; a first run on a large repo can take a while, later runs only
  count new file versions.
- Authors are counted by e-mail, so one person with two addresses counts twice.
