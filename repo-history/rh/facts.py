"""Per-blob facts, cached by git blob id, so each file version is read, cloc'd and token-counted once.

A blob id is a hash of the file's content only, so the caches are safe to share across repos: they hold
ids and counts, never content. Three append-only TSV files in the cache folder:
  text.tsv              blob  binary(0/1)  lines  bytes
  cloc-<version>.tsv     blob  ext  language  blank  comment  code      (language '' = cloc does not know it)
  tokens-<model>.tsv    blob  tokens                                   (-1 = too big, not counted)
"""
import concurrent.futures as cf, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
from . import gitx

def decode(raw):
    """bytes -> str or None (binary). UTF-16 files with a BOM (common in old Visual Studio repos) are text."""
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try: return raw.decode('utf-16')
        except UnicodeDecodeError: return None
    if b'\0' in raw[:8000]: return None
    return raw.decode('utf-8', 'replace').removeprefix('﻿')

class Table:
    """An append-only TSV keyed by its first column (or first two)."""
    def __init__(self, path, key_cols=1):
        self.path, self.k, self.lock, self.d = path, key_cols, threading.Lock(), {}
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                for line in f:
                    p = line.rstrip('\n').split('\t')
                    if len(p) > key_cols: self.d[tuple(p[:key_cols]) if key_cols > 1 else p[0]] = p[key_cols:]
        self.f = open(path, 'a', encoding='utf-8')
    def get(self, key): return self.d.get(key)
    def put(self, key, vals):
        vals = [str(v) for v in vals]
        with self.lock:
            self.d[key] = vals
            self.f.write('\t'.join(list(key if isinstance(key, tuple) else (key,)) + vals) + '\n')
    def flush(self): self.f.flush()

class Facts:
    def __init__(self, cache_dir, model):
        os.makedirs(cache_dir, exist_ok=True)
        self.text = Table(os.path.join(cache_dir, 'text.tsv'))
        self.cloc_bin = shutil.which('cloc')
        self.cloc_version = cloc_version(self.cloc_bin)
        self.cloc = Table(os.path.join(cache_dir, f'cloc-{self.cloc_version}.tsv'), key_cols=2)   # versions count a little differently
        self.model = model
        self.tok = Table(os.path.join(cache_dir, f'tokens-{model}.tsv'))

    # ------------------------------------------------------------ text facts + cloc
    def ensure(self, repo, items):
        """items: [(path, blob, size)]. Reads every blob not yet in text.tsv (or lacking a cloc row for its
        extension) and fills both tables. Returns {blob: str} for blobs read now (for token counting)."""
        need_text = {b for _, b, _ in items if self.text.get(b) is None}
        need_cloc = {} if not self.cloc_bin else {(b, ext(p)): p for p, b, _ in items
                     if ext(p) and self.cloc.get((b, ext(p))) is None and (self.text.get(b) or ['0'])[0] != '1'}
        want = sorted(need_text | {b for b, _ in need_cloc})
        texts = {}
        for i in range(0, len(want), 2000):
            for b, raw in gitx.read_blobs(repo, want[i:i + 2000]).items():
                t = decode(raw)
                if b in need_text: self.text.put(b, [1 if t is None else 0, 0 if t is None else t.count('\n') + (0 if t.endswith('\n') or not t else 1), len(raw)])
                if t is not None: texts[b] = t
        self.text.flush()
        todo = [(b, e) for (b, e) in need_cloc if b in texts]
        if todo: self._run_cloc(todo, texts)
        return texts

    def _run_cloc(self, todo, texts):
        with tempfile.TemporaryDirectory(prefix='rhc') as d:
            for b, e in todo:
                with open(os.path.join(d, f'{b}{e}'), 'w', encoding='utf-8', newline='') as f: f.write(texts[b])
            p = subprocess.run([self.cloc_bin, '--by-file', '--json', '--quiet', '--skip-uniqueness', d],
                               capture_output=True, encoding='utf-8', errors='replace')
            try: j = json.loads(p.stdout or '{}')
            except json.JSONDecodeError: j = {}
            seen = {}
            for fn, v in j.items():
                if fn in ('header', 'SUM') or not isinstance(v, dict): continue
                seen[os.path.basename(fn.replace('\\', '/'))] = v
            for b, e in todo:
                v = seen.get(f'{b}{e}')
                self.cloc.put((b, e), [v['language'], v['blank'], v['comment'], v['code']] if v else ['', 0, 0, 0])
        self.cloc.flush()

    def text_of(self, b):
        t = self.text.get(b); return (t[0] == '1', int(t[1]), int(t[2])) if t else (None, 0, 0)

    def cloc_of(self, b, e):
        c = self.cloc.get((b, e)); return (c[0], int(c[1]), int(c[2]), int(c[3])) if c else None

    # ------------------------------------------------------------ tokens
    def tokens_of(self, b):
        t = self.tok.get(b); return int(t[0]) if t else None

    def count(self, repo, blobs, max_bytes, workers, log):
        """Exact counts for blobs the cache lacks, via Anthropic's count_tokens. Returns how many are still missing."""
        key = os.environ.get('ANTHROPIC_API_KEY')
        todo = [b for b in dict.fromkeys(blobs) if self.tok.get(b) is None]
        if not todo: return 0
        if not key: return len(todo)
        big = [b for b in todo if self.text_of(b)[2] > max_bytes]
        for b in big: self.tok.put(b, [-1])
        todo = [b for b in todo if b not in set(big)]
        done, failed, t0 = 0, 0, time.time()
        over = self._api(key, 'x') - 1   # the request's own framing, taken off every count
        def one(b, text):
            if not text.strip(): return b, 0
            n = 0
            for i in range(0, len(text), 600_000): n += self._api(key, text[i:i + 600_000]) - over
            return b, max(n, 0)
        for i in range(0, len(todo), 500):
            chunk = todo[i:i + 500]
            texts = {b: decode(raw) for b, raw in gitx.read_blobs(repo, chunk).items()}
            with cf.ThreadPoolExecutor(workers) as ex:
                futs = [ex.submit(one, b, t) for b, t in texts.items() if t is not None]
                for f in cf.as_completed(futs):
                    try: b, n = f.result(); self.tok.put(b, [n]); done += 1
                    except Exception as e:
                        failed += 1
                        if failed <= 3: log(f'  count_tokens failed: {e}')
            self.tok.flush()
            log(f'  tokens: {done}/{len(todo)} new blobs counted ({time.time() - t0:.0f}s)')
        return failed

    def _api(self, key, text):
        body = json.dumps({'model': self.model, 'messages': [{'role': 'user', 'content': text}]}).encode()
        for attempt in range(8):
            req = urllib.request.Request('https://api.anthropic.com/v1/messages/count_tokens', data=body, method='POST', headers={
                'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=120) as r: return json.loads(r.read())['input_tokens']
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 529):
                    time.sleep(float(e.headers.get('retry-after') or 0) or min(60, 2 ** attempt)); continue
                raise RuntimeError(f'HTTP {e.code}: {e.read()[:200]!r}')
            except (urllib.error.URLError, TimeoutError):
                time.sleep(min(60, 2 ** attempt))
        raise RuntimeError('count_tokens kept failing')

def cloc_version(exe):
    if not exe: return 'none'
    try: return subprocess.run([exe, '--version'], capture_output=True, encoding='utf-8').stdout.strip() or 'unknown'
    except OSError: return 'none'

def ext(path):
    e = os.path.splitext(path)[1].lower()
    return e if 1 < len(e) <= 10 else ''
