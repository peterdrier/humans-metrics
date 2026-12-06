# humans-metrics

Codebase timeline for [peterdrier/Humans](https://github.com/peterdrier/Humans): one record per day of
solution-wide and per-assembly stats, reforge structure metrics, and surface-score readings, rendered as a
static page. Built to watch growth, slop and cleanup over an agent-driven project's life.

Page: `docs/index.html`, with `style.css`, `app.js` and `data/*.json` beside it (GitHub Pages serves `docs/` from `main`; open it over HTTP, since `file://` blocks the data fetch).

## Layout

| Path | What |
|---|---|
| `data/stats/YYYY-MM-DD.json` | One file per day with a commit on Humans `main`: `commit`, `collector_version`, the solution row, a row per assembly (src and tests), ProjectReference edges. Git and cloc only. |
| `data/git/<date>.json` | `collect/gitstats.py` | Per-lane PRs, files, lines; routines; models; author count; commit hour histogram. Lanes from `collect/lanes.yml`. |
| `data/churn/<date>.json` | `collect/churnstats.py`: per kind (prod = `src/` code, test = `tests/` code; migrations, generated and vendored files out) lines added and deleted by the non-merge commits that reached main that day, and raw lines in the tree. The page's Times written is cumulative added / lines now. Git only; kinds can be overridden by a target's `churn` block. |
| `data/prs/<date>.json` | `collect/prstats.py` | PRs opened; per lane merged, closed, lines, time-to-merge; bot vs human comments; gate series (Peter on others' PRs). Raw per-PR facts cached in `data/prs/raw.jsonl`, cursor in `cursor.json`. |
| `data/actions/<date>.json` | `collect/actionstats.py` | Workflow runs by conclusion, event, workflow; wall-clock duration; re-runs. |
| `data/coverage/YYYY-MM-DD.json` | `collect/coverage.py` via the reforge driver: unit-test line coverage per assembly and class as covered/uncovered line ranges, computed once per Humans commit and reused by every rescore (`--retest` recomputes). |
| `data/reforge/YYYY-MM-DD.json` | `collect/reforgehist.py`: build, unit tests with coverage, `reforge snapshot --by-assembly` rows (default config, exact tokens when a key is present) a slim `surface-score` (totals, by rule, edges), the solution-wide `reforge snapshot` row (reach, core, cycles, fan-out, class sizes) and the top ten classes and methods from `reforge health`. `token-cache.txt` beside them is the shared exact-token cache. |
| `data/surface/<date>-<sha>-reforge<ver>.json` | Three archived manual surface-score readings on older reforge versions. Kept as records; the page no longer draws them, since `data/reforge/` carries the same figures per day on one version. |
| `data/runtime/files/<date>.json` | `collect/filestats.py`: runtime data, not code. Uploads on the production server per UTC day, total and by folder (count, bytes), from Humans' public `/api/stats/files?asOfDate=`. Asks only for missing days through yesterday; a day counts files present at its end by write time, so later deletions are missing. |
| `data/seed/reforge-history.csv` | The daily `reforge snapshot` rows carried over from the Humans repo, used for days through 2026-10-29; later days carry their own `snapshot` in `data/reforge/`. No reforge version was recorded for the seed, and the installed reforge reproduces its 2026-10-29 row exactly. |
| `targets/humans.yml` | What is measured: repo, paths, patterns, lanes file, timeline marks. See Other targets. |
| `collect/collect.py` | The collector. File-based metrics need only git and cloc; `--reforge` adds the snapshot and needs a building tree. |
| `site/{index.html,style.css,app.js}` + `site/build.py` | The page source, and the builder that copies it to `docs/` and writes `docs/data/<key>.json`. |
| `.github/workflows/weekly.yml` | Monday job: collect missing days, rebuild, commit, deploy. |

## Every record carries its provenance

One file per producer per day, each naming the commit it measured and the tool version that measured it.
Redo any range with `--from/--to` (`--reforge-only` for just that producer) and only those files change, so
the reforge series can be reworked a week at a time when reforge gains columns (per-assembly stats and
coverage are coming) while the file-based series stands.

## Running it

```bash
# full history, file-based metrics only (minutes)
python3 collect/collect.py --repo ../Humans --out data --from 2026-02-04

# one week of reforge snapshots only (each day builds the tree)
python3 collect/collect.py --repo ../Humans --out data --from 2026-10-20 --to 2026-10-26 --reforge-only

# render
python3 site/build.py
```

Day boundaries use the author date of the last commit on `origin/main` that day. `cloc` gives the C# code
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
python3 site/build.py          --target $T/target.yml --data $T/data --docs $T/docs
python3 -m http.server -d $T/docs   # then open http://localhost:8000
```

## Known gaps

- `entities` reads 0 after the August section split (the `Entities/` directories moved); `dbsets` counts
  `DbSet<` declarations instead and is the better table count.
- Pre-split "assemblies" are the four or five layer projects. That is the point: the page shows the
  layered era as it was.
- The top-ten lists come from `reforge health`, which reports one most-complex method per class, so two
  heavy methods in the same class show as one row.
