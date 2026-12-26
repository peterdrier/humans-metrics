# humans-metrics

Codebase timeline for [nobodies-collective/Humans](https://github.com/nobodies-collective/Humans): one record per day of
solution-wide and per-assembly stats, reforge structure metrics, and surface-score readings, rendered as a
static page. Built to watch growth, slop and cleanup over an agent-driven project's life.
Work moved there from the peterdrier/Humans fork on 2026-12-19. Every earlier fork commit is in its history,
so git-based days are unchanged; PRs and Actions runs before the move come from the fork.

GitHub Pages serves [the dashboard](docs/index.html) from `docs/` on `main`. Open it over HTTP so it can load the JSON files.

A separate one-page side project on T3 Code's releases lives at [`docs/t3code/`](docs/t3code/index.html); its scripts and notes are in [`t3code/`](t3code/README.md).

## Reading the dashboard

The overview loads a single summary. Switch between 7 and 28 days, then open a section for its score, coverage and size history. **Files** links directly to the first uncovered changed line at the measured commit. The historical charts load by topic. **Data sources** lists the last observation for each producer and explains missing measurements.

- **Changes** count added and replacement lines still present at the newer commit. A line enters the coverage denominator only if the unit suite measured it. Unmatched files, comments and other unmeasured lines stay out. Razor and C# are shown separately. A miss can also mean that a view is exercised only by browser or integration tests.
- **Code survival** follows a week's net production additions, including replacements, and counts how many lines are unchanged 7 or 28 days later. The two windows follow different weeks of additions. Check the dates above the table before interpreting the percentages. Detected file renames preserve unchanged lines. Reformatting and moving a block between files can register as rework, and edits restored by the final snapshot count as surviving. Use the section breakdown to investigate rewrites.
- **Hidden coupling** finds sections edited together in at least three non-merge commits without a direct project reference or Reforge service edge in either direction at the end of the window. It counts production edits, folds contracts into their sections and ignores Base, Web, Analyzers and commits spanning more than five eligible sections. Pairs rank by the share of commits touching either section that changed both. Follow the sample commits to see whether a feature explains the overlap. The collector reads literal project references without evaluating MSBuild conditions or imports.
- **Score per 1,000 lines** divides total Reforge score by Reforge production lines. Compare it with the raw score and its surface and implementation components. The overview uses the continuous run with matching Reforge version, configuration hash and token source inside the selected window. A shorter run is labelled with its actual dates. The section change tables apply the same check over at most 30 days.
- **Section dependencies** compare directed service edges at those two snapshots. Base is excluded and target renames are folded first. A two-way connection is a pair with both directions present. Counts on edges are static call sites.
- **CI** shows startup failures, failures, cancellations and skipped runs separately. The denominator is all completed runs. The job summary includes days with no observed completions. Older records lack workflow attribution for startup failures. New duration percentiles are nearest-rank statistics for individual days, computed on runs with valid start and update times.
- **Delivery** counts actual merged PRs by lane. Median and nearest-rank p90 run from open to merge, including draft time. The overview excludes the last, potentially incomplete day of the PR cursor. It counts each PR once for a review submitted by another user at or before merge. This excludes bot reviews, issue comments and self-reviews. Git activity charts separately count non-merge commits.
- **Unit coverage** groups the raw report by path. Reforge filters that report when matching assemblies, so the two denominators can differ. The dashboard hides coverage when a report is absent, belongs to another snapshot or comes from an unsuccessful suite.

## Layout

| Path | What |
|---|---|
| `data/stats/YYYY-MM-DD.json` | One file per day with a commit on Humans `main`: `commit`, `collector_version`, the solution row, a row per assembly (src and tests), ProjectReference edges. Git and cloc only. |
| `data/git/<date>.json` | `collect/gitstats.py` records non-merge commits, files, lines, routines, models, daily author counts and commit hours. Lanes come from `collect/lanes.yml`. |
| `data/churn/<date>.json` | `collect/churnstats.py`: per kind (prod = `src/` code, test = `tests/` code; migrations, generated and vendored files out) lines added and deleted by the non-merge commits that reached main that day, and raw lines in the tree. The page's Times written is cumulative added / lines now. Git only; kinds can be overridden by a target's `churn` block. |
| `data/prs/<date>.json` | `collect/prstats.py` records PR counts, size, merge time, comments and reviews. Raw facts are cached in `data/prs/raw.jsonl` with the cursor in `cursor.json`; after a repo move (the target's `moved` key) the new repo gets its own `raw-<owner>-<repo>.jsonl` pair, and PRs opened from the old repo are not counted twice. |
| `data/actions/<date>.json` | `collect/actionstats.py` records workflow outcomes, elapsed durations, daily p50/p90 and re-runs. It revisits the latest saved day to pick up late completions. |
| `data/coverage/YYYY-MM-DD.json` | `collect/coverage.py` via the reforge driver: unit-test bitmaps per source file, reused for the same commit and compatible suite on a successful run (`--retest` recomputes). |
| `data/changes/<date>.json` | `collect/change_coverage.py` compares a coverage commit to snapshots 7 and 28 days earlier. It needs a local Git clone and cached coverage only. |
| `data/evolution/<date>.json` | `collect/evolution.py` uses Git and Reforge snapshots for production line survival by section and the ten highest-ranked pairs that change together. |
| `data/reforge/YYYY-MM-DD.json` | `collect/reforgehist.py`: build, unit tests with coverage, `reforge snapshot --by-assembly` rows (default config, exact tokens when a key is present) a slim `surface-score` (totals, by rule, edges), the solution-wide `reforge snapshot` row (reach, core, cycles, fan-out, class sizes) and the top ten classes and methods from `reforge health`. `token-cache.txt` beside them is the shared exact-token cache. |
| `data/surface/<date>-<sha>-reforge<ver>.json` | Three archived manual surface-score readings on older reforge versions. Kept as records; the page no longer draws them, since `data/reforge/` carries the same figures per day on one version. |
| `data/runtime/files/<date>.json` | `collect/filestats.py`: runtime data, not code. Uploads on the production server per UTC day, total and by folder (count, bytes), from Humans' public `/api/stats/files?asOfDate=`. Asks only for missing days through yesterday; a day counts files present at its end by write time, so later deletions are missing. |
| `data/seed/reforge-history.csv` | The daily `reforge snapshot` rows carried over from the Humans repo, used for days through 2026-10-29; later days carry their own `snapshot` in `data/reforge/`. No reforge version was recorded for the seed, and the installed reforge reproduces its 2026-10-29 row exactly. |
| `targets/humans.yml` | What is measured: repo, paths, patterns, lanes file, timeline marks. See Other targets. |
| `collect/collect.py` | The collector. File-based metrics need only git and cloc; `--reforge` adds the snapshot and needs a building tree. |
| `site/{index.html,style.css,overview.js,app.js}` + `site/build.py` and `site/insights.py` | The page source, and the builder that copies it to `docs/` and writes `docs/data/<key>.json`. |
| `.github/workflows/weekly.yml` | Monday job: collect missing days, rebuild, commit, deploy. |

## Snapshot provenance

Code snapshots carry a commit and collector version. API records use their own observation dates. This lets you rerun one producer without editing the others.

For a [monthly backfill in Claude Cloud](BACKFILL.md#monthly-backfill-in-claude-cloud), say **“Backfill with 4 workers.”** Choose any positive worker count. Each worker handles one calendar month at a time using cached coverage, Reforge snapshots and Git. The coordinator verifies the combined results, rebuilds the site and pushes once to `main`. Run `python3 collect/backfill.py --plan` to see the months without writing data. [Reforge rescoring](BACKFILL.md#reforge-history) is a separate operation.

## Running it

Rendering existing data needs Python 3.11+ and PyYAML. The test suite also needs Git. The weekly workflow and manual dispatch use the same collectors.

```bash
# full history, file-based metrics only (minutes)
python3 collect/collect.py --repo ../Humans --out data --from 2026-02-04

# one week of reforge snapshots only (each day builds the tree)
python3 collect/collect.py --repo ../Humans --out data --from 2026-10-20 --to 2026-10-26 --reforge-only

# changed-line coverage, latest day on first run, then newer snapshots only
python3 collect/change_coverage.py --repo ../Humans --out data

# code survival and hidden coupling, same date selection using Reforge snapshots
python3 collect/evolution.py --repo ../Humans --out data

# validate, render and open locally
python3 -m unittest discover -s tests
python3 site/build.py
python3 -m http.server -d docs
```

Code snapshots use the committer date of the last commit on `origin/main` for each UTC day. `cloc` gives the C# code
versus comment split per assembly; without it those columns are absent.

## Other targets

Humans is the default target, `targets/humans.yml`: repo, start day, file types, section and coverage
patterns, test filter, lanes file and the page's timeline marks. Assemblies are the directories holding a
`.csproj`. A renamed section goes in the target's `renames` (old name: new name); data stays as
collected and `site/build.py` folds the old series into the new name. Another repo gets its own target file, lanes file and data, kept in its own (private) repo,
and passes them to every script:

```bash
T=../burn-camp-metrics
python3 collect/collect.py     --target $T/target.yml --repo ../Burn.Camp --out $T/data
python3 collect/gitstats.py    --target $T/target.yml --repo ../Burn.Camp --out $T/data
python3 collect/prstats.py     --target $T/target.yml --repo ../Burn.Camp --out $T/data
python3 collect/actionstats.py --target $T/target.yml --out $T/data
python3 collect/reforgehist.py --target $T/target.yml --repo ../Burn.Camp --out $T/data
python3 collect/change_coverage.py --target $T/target.yml --repo ../Burn.Camp --out $T/data
python3 collect/evolution.py    --target $T/target.yml --repo ../Burn.Camp --out $T/data
python3 site/build.py          --target $T/target.yml --data $T/data --docs $T/docs
python3 -m http.server -d $T/docs   # then open http://localhost:8000
```

## Known gaps

- A Git diff can include formatting and moves that rename detection misses. A change-coverage window measures surviving additions between two commits. It cannot attribute a gap to a particular PR.
- Workflow summaries that predate per-workflow conclusions cannot identify the workflow responsible for a startup failure.
- `entities` reads 0 after the August section split (the `Entities/` directories moved); `dbsets` counts
  `DbSet<` declarations instead and is the better table count.
- Pre-split "assemblies" are the four or five layer projects. That is the point: the page shows the
  layered era as it was.
- The top-ten lists come from `reforge health`, which reports one most-complex method per class, so two
  heavy methods in the same class show as one row.
