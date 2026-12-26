# T3 Code stats

One page about the full releases of [pingdotgg/t3code](https://github.com/pingdotgg/t3code), served at
<https://peterdrier.github.io/humans-metrics/t3code/>. It is separate from the Humans site: `site/build.py` does not touch it.

`./run.sh` clones the repository and all pull request heads, measures them and writes `docs/t3code/data.json` and `more.json`.
The page itself (`index.html`, `page.js`) is edited by hand in `docs/t3code/`. **Its captions quote numbers**, so
check them against the new data after a rerun. For a new release, delete `dup*.jsonl` and `blame.jsonl` in the cache first.

| Script | What it does |
| --- | --- |
| `snap.py` | Full npm releases, their tags and files; decides platform, and production, test, generated or translation |
| `an.js` | One TypeScript syntax pass per file version: lines, comments, hooks, `any`, mocks, long and complex functions |
| `agg.py`, `daily.py`, `em.py` | Totals per release and per day |
| `dup.py` | Duplicated lines per release, with jscpd |
| `commits.py`, `ident.py`, `prs.py` | Commits on main, one identity per person, and the group rule |
| `prs2.py` | Pull requests: author, merge, and opening time inferred from numbering |
| `people.py`, `blame.py` | Weekly activity, and who last changed each line |
| `build.py` | Writes `data.json` |
| `own.js` | Length of each function without the functions nested in it, so a wrapper is not a long function |
| `modules.py` | Which module a file belongs to, and import loops between modules |
| `prmsgs.py` | Commits on each pull request branch: credited AI models, commits by the team |
| `lint.py`, `lint.js` | Today's own lint rules, run over every release and around the day each rule landed |
| `level2.py` | Writes `more.json` |
| `tokens.py` | Exact Claude token counts per file version, run by the "T3 Code token counts" action into `tokens.txt` |

Groups: Theo; the team, which is the repository's own `.github/TRIAGE_EXEMPTIONS.td`; regulars, meaning anyone else
with 100 commits on main; everyone else. Bots are left out.
