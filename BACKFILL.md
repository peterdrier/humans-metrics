# Backfilling the reforge history

One session per date range, newest first, any number in parallel. Each session:

```bash
ls ../Humans || git clone https://github.com/peterdrier/Humans ../Humans   # the Humans Stats project checks it out; full history, not shallow
dotnet tool install --global dotnet-coverage
export PATH="$PATH:$HOME/.dotnet/tools"                            # for dotnet-coverage; appended so PATH reforge wins
ANTHROPIC_API_KEY="$REFORGE_ANTHROPIC_API_KEY" \
  python3 collect/reforgehist.py --repo ../Humans --out data --from 2026-09-01 --to 2026-09-30
```

Use the `reforge` on PATH: the cloud environment installs the latest release
at `/usr/local/bin/reforge`, so there is no install step. A release exists
because something should be measured differently, and every record names the
version it was scored with (`reforge --version` shows it up front), so the
page shows which days still need a rescore.

The cloud runner strips `ANTHROPIC_API_KEY` from sessions; the environment
carries it as `REFORGE_ANTHROPIC_API_KEY`, mapped only for the reforge command
as above. Never print it.

The driver walks the range newest first, skips days that already have a record,
and per day: builds (installed SDK, NuGet audit and analyzers off, recorded),
runs the unit tests under dotnet-coverage, stores coverage as
`data/coverage/<date>.json`, then `reforge snapshot --by-assembly` with exact
token counts and `reforge surface-score` for edges and byRule. Each day writes
`data/reforge/<date>.json` and appends to `data/reforge/token-cache.txt`.

Commit and push after every few days, not at the end:

```bash
git pull --rebase && git add data && git commit -m "reforge: 2026-09-21..2026-09-30" && git push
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
# Whole series, when ready
python3 collect/change_coverage.py --repo ../Humans --out data --from 2026-02-04 --redo
python3 collect/evolution.py --repo ../Humans --out data --from 2026-02-04 --redo
python3 site/build.py
```

For a bounded rerun, add `--to YYYY-MM-DD`. Without dates each collector
starts with its latest snapshot on the first run, then visits newer dates.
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
