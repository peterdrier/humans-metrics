#!/usr/bin/env bash
# Rebuilds docs/t3code/data.json and more.json. Needs git, python3, node and about 6 GB of disk. Caches live in $T3_HOME (default ~/t3).
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd); export T3_HOME=${T3_HOME:-$HOME/t3} PYTHONPATH=$S PYTHONDONTWRITEBYTECODE=1
URL=https://github.com/pingdotgg/t3code
mkdir -p "$T3_HOME/work"; cd "$T3_HOME"
if [ -z "${T3_OFFLINE:-}" ]; then
  if [ -d t3code ]; then git -C t3code pull -q --ff-only --tags; else git clone -q $URL t3code; fi
  [ -d prs ] || git init -q --bare prs
  git -C prs fetch -q --filter=tree:0 $URL '+refs/pull/*/head:refs/pr/*' '+refs/heads/main:refs/heads/main'
  curl -fsS https://registry.npmjs.org/t3 > npm-t3.json
fi
git -C prs for-each-ref --format='%(refname:lstrip=2) %(objectname)' refs/pr > prheads.txt
git -C prs log --all --format='%H|%P|%cI|%aI|%ae|%an' > allcommits.txt
cd work
[ -d node_modules/typescript ] || npm install --silent --no-save --prefix . typescript@5.9 jscpd@5
export NODE_PATH=$PWD/node_modules
python3 "$S/snap.py"; node "$S/an.js"          # file list per release, then one syntax pass per new file version
python3 "$S/daily.py" blobs; node "$S/an.js"   # the same for the last commit of every day
python3 "$S/agg.py" & python3 "$S/daily.py" agg & python3 "$S/em.py" & python3 "$S/commits.py" & wait
[ -s dup.jsonl ] || python3 "$S/dup.py" > dup.jsonl
[ -s dup_nn.jsonl ] || python3 "$S/dup.py" --without-nitro 0.1.14 0.1.15 0.1.16 0.1.17 0.1.18 > dup_nn.jsonl
python3 "$S/prs2.py"
python3 "$S/blame.py"                          # slow, resumes where it stopped; delete blame.jsonl for a new release
python3 "$S/build.py" "$S/../docs/t3code/data.json"
# second level: function lengths without nested functions, modules, lint rules, pull request branches
python3 "$S/snap.py" own; node "$S/own.js"
python3 "$S/modules.py" & python3 "$S/prmsgs.py" & wait
[ -d ../lint/node_modules/oxlint ] || npm install --silent --no-save --prefix ../lint oxlint@1.99 @oxlint/plugins@1.99 effect@4
python3 "$S/lint.py"                           # slow the first time, about a minute per release
python3 "$S/level2.py" "$S/../docs/t3code/more.json"   # stops if a file has no count in tokens.txt: run the token action first
