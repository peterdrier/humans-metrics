# Backfilling Humans metrics

## Monthly backfill in Claude Cloud

Give Claude Cloud a prompt such as **“Backfill with 4 workers.”** Replace
4 with the maximum number of workers to run at once. The coordinator owns
setup, month assignments, retries, verification and one push to `main`.

The default job rebuilds **changed-line coverage, code survival and hidden
coupling**. It reads the full Humans Git history and the committed coverage
and Reforge snapshots. It needs Python 3.11+, PyYAML and Git. No .NET
builds, Humans test runs, Reforge commands, API keys or scheduled jobs are
needed. See [Reforge history](#reforge-history) only for an explicit request
to collect or rescore the underlying snapshots.

### 1. Prepare the cloud checkout

Start a clean work branch from the latest `origin/main` of humans-metrics.
Use that same revision for the whole run. From the repository root, prepare
the sibling Humans clone in the cloud environment and inspect the queue.

```bash
set -e
if [ ! -e ../Humans ]; then
  git clone https://github.com/nobodies-collective/Humans.git ../Humans
else   # main repo since 2026-12-19; an older clone points at the peterdrier/Humans fork
  git -C ../Humans remote set-url origin https://github.com/nobodies-collective/Humans.git
fi
if [ "$(git -C ../Humans rev-parse --is-shallow-repository)" = true ]; then
  git -C ../Humans fetch --unshallow origin main
else
  git -C ../Humans fetch origin main
fi
python3 collect/backfill.py --plan
```

The plan lists each available UTC calendar month once, newest first, with
separate input counts for `data/coverage` and `data/reforge`. It includes
partial months and skips months without snapshots. Keep the entire input
history available to every worker. Even the first day of a month can need
7- and 28-day baselines and an earlier week of additions.

### 2. Process the queue

Choose one dispatch method. For **“Backfill with 4 workers”**, run the
helper once in the cloud checkout, substituting the requested count.

```bash
python3 collect/backfill.py --workers 4
```

The helper runs up to four concurrent workers in this example. Each takes
one month, runs both Git collectors in sequence, verifies the results and
takes the next month. It recomputes existing output dates with `--redo`.
Workers write only their assigned dates under `data/changes` and
`data/evolution`. They share the read-only Humans clone. They never build
the site, stage files, push or open PRs.

For **“Backfill with 4 Claude agents”**, use the plan to assign one unique
month at a time to each agent. Whenever an agent finishes, give it the next
unclaimed month. Each agent runs only the following command, replacing the
example month. Use this same command to retry a failed month.

```bash
python3 collect/backfill.py --month 2026-03
```

In separate checkouts, give each agent
the same metrics revision and a full Humans clone. Bring only that month's
two sets of dated JSON files back to the coordinator branch. In a shared
checkout, workers leave their outputs in place. Keep completed months when
a worker fails. Fix the cause and retry the reported months before publishing.

### 3. Verify and publish once

After all workers finish, run the following from the combined checkout.

```bash
set -e
python3 collect/backfill.py --check
python3 -m unittest discover -s tests
python3 site/build.py
git add -- data/changes data/evolution docs
git diff --cached --check
git diff --cached --stat
```

The check expects a file for every source date, with a matching commit and
both windows. A window with a recorded reason is a valid gap. Missing files,
stale commits and incomplete results fail the check. Report gaps, including
failed test dates and incomplete graphs, without filling them with zeroes.

Review the staged paths. Leave raw inputs, token caches and the weekly
schedule untouched. If `main` gained new inputs during the run, integrate
them, refresh the affected months and repeat verification and the site build.
Commit and push **once, straight to `main`**, with no PR. Return the commit link, months completed, counts, gaps and test results.
If the generated files already match `main`, report that outcome.

## Reforge history

This separate operation rebuilds the underlying measurements. Use it only
when requested. Assign disjoint date ranges to separate cloud checkouts,
newest first. In each checkout run the following for its assigned dates.

```bash
ls ../Humans || git clone https://github.com/nobodies-collective/Humans ../Humans   # the Humans Stats project checks it out; full history, not shallow
dotnet tool install --global dotnet-coverage
export PATH="$PATH:$HOME/.dotnet/tools"                            # for dotnet-coverage; appended so PATH reforge wins
ANTHROPIC_API_KEY="$TOKEN_COUNTER_ANTHROPIC_API_KEY" \
  python3 collect/reforgehist.py --repo ../Humans --out data --from 2026-09-01 --to 2026-09-30
```

Pinned version: **reforge 0.38.0**. The cloud image can lag a release (Dec 12:
`/usr/local/bin/reforge` was 0.37.0 while 0.38.0 was out), so every session
installs the pin beside it and puts it first on PATH, then checks the version
and refuses to score unless it prints 0.38.x:

```bash
dotnet tool install reforge --version 0.38.0 --tool-path /opt/reforge-0.38
export PATH=/opt/reforge-0.38:$PATH:$HOME/.dotnet/tools
reforge --version | grep -q '^0\.38\.' || { echo "wrong reforge"; exit 1; }
apt-get update -qq && apt-get install -y cloc                      # collect.py refuses without cloc
dotnet tool install --global dotnet-coverage
(cd ../Humans && git fetch --unshallow; git worktree prune)       # unshallow errors if already full: ignore
```

Run the collector with `setsid nohup ... < /dev/null & disown` and poll the
log; a plain `&` in a tool call can be killed with the call. A smoke rescore of
one day (Dec 10, `--redo`) on 0.38.0 took about 27 min cold (build 213 s, snapshot
523 s, surface 521 s, structure 377 s; tests reused from cache, so the "tests=0"
log text is the known misprint). Expect 20 to 30 min per day, so a month is long:
keep committing every few days. The parent of the run prints nothing until a day
finishes; a leftover `/tmp/rf-<date>` worktree is removed by the driver, or by
`git -C ../Humans worktree remove --force /tmp/rf-<date>`.

The rest of this section's "use the `reforge` on PATH" text applies after the
steps above. A release exists
because something should be measured differently, and every record names the
version it was scored with (`reforge --version` shows it up front), so the
page shows which days still need a rescore.

To rescore recent days, run the **Weekly collection** workflow with
`rescore_from`; it counts tokens with the repository secret. Since December
2026 the API refuses the key from cloud sessions (403), so check it there first.

The cloud runner strips `ANTHROPIC_API_KEY` from sessions; the environment
carries it as `TOKEN_COUNTER_ANTHROPIC_API_KEY`, mapped only for the reforge command
as above. Never print it.

The driver walks the range newest first, skips days that already have a record,
and per day: builds (installed SDK, NuGet audit and analyzers off, recorded),
runs the unit tests under dotnet-coverage, stores coverage as
`data/coverage/<date>.json`, then `reforge snapshot --by-assembly` with exact
token counts and `reforge surface-score` for edges and byRule. Each day writes
`data/reforge/<date>.json` and appends to `data/reforge/token-cache.txt`.

Checkpoint the assigned data on the worker branch every few days.

```bash
git add -- data/coverage data/reforge
git commit -m "reforge: 2026-09-21..2026-09-30"
git push -u origin HEAD
```

The token cache merges by union (`.gitattributes`), day files never collide, so
parallel sessions do not conflict. Expect about 90 s per day in February and
about 15 min per day in October, mostly build and tests.

## First session on a new reforge version

Before any bulk fill on a version no record has seen, rescore a few days that
already have records with `--redo` (coverage and tokens reused), check that
`surface`, `edges` and `byRule` are still populated, run `python3 site/build.py`,
and push. Rescoring the rest of the history is Peter's call, never a session's:
the page's provenance chart shows which days lag, and a session rescores only
the range it was told to.

## Rescoring a range after a reforge release

Same command with `--redo`. A rescore reuses exact tokens and a successful
coverage report for the exact commit, test filter and assembly prefixes.
Legacy reports without settings are reusable only for the original Humans
suite when their pass, failure and measured line counts can be verified.
Missing or incompatible records cause a fresh test run. `--retest` forces one.
A failed retest leaves the previous good cache in place and records the
failure on that day's Reforge record.

## Changed-line coverage, code survival and hidden coupling

After collecting coverage and Reforge snapshots, regenerate the affected
dates and any later windows that use them. These commands read stored
snapshots and the full Git history without checking out files, building
the application or calling an API.

```bash
# Example for a bounded rerun after replacing source snapshots
python3 collect/change_coverage.py --repo ../Humans --out data --from 2026-02-04 --to 2026-03-31 --redo
python3 collect/evolution.py --repo ../Humans --out data --from 2026-02-04 --to 2026-03-31 --redo
```

For the whole series, follow the [monthly workflow](#monthly-backfill-in-claude-cloud).
Without dates each individual collector starts with its latest snapshot on
the first run, then visits newer dates.
Each baseline uses the last available snapshot at or before its cutoff,
up to seven days earlier. Missing baselines and divergent history produce
an unavailable window. Invalid tests or mismatched commits also exclude
the affected coverage comparisons.

Changed-line coverage uses dates in `data/coverage`. Code survival and
hidden coupling use commits in `data/reforge` and write `data/evolution`.
Coupling needs a complete dependency graph on the reporting date and a
baseline 7 or 28 days earlier. Survival also needs a snapshot a week before
that baseline to identify the added lines. Expect gaps at the beginning
of the series until enough history exists. Rerun these steps after filling
gaps so that older windows pick up the closest eligible snapshots.

## Adding the structure step to older records

`--fill` adds the solution-wide snapshot row and the top lists to records in the
range that lack them. It needs no build, tests or API key, about two minutes a day:

```bash
python3 collect/reforgehist.py --repo ../Humans --out data --from 2026-10-30 --to 2026-11-08 --fill
```

## Adding top files to older records

`--fill-top-files` adds `top_files` (each section's five files of highest reach,
reforge 0.34+) to records that lack it, from a no-score by-assembly pass. The
stored rows are not rescored; `top_files_version` names the reforge that ranked
them. About 90 s a day:

```bash
python3 collect/reforgehist.py --repo ../Humans --out data --from 2026-02-04 --to 2026-11-08 --fill-top-files
```

## A day that does not build

The record is a stub with `build: failed` and the tail of the build output; the
page lists these days. Fix the driver if it is a tooling issue of today's clock
(SDK pin, audit, expiring analyzer), otherwise the day stays unmeasured.

## After the backfill

`python3 site/build.py` regenerates `docs/` (page files plus `docs/data/*.json`); the weekly job does this
on Mondays and scores new days forward. The `data/seed/reforge-history.csv`
series and the three `data/surface/` runs retire once every day has a record.
