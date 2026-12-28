// Repo history page. Reads data/{meta,series,sections,top,projects,extras}.json written by rh/site.py.
// Missing values render as a dash, never as 0. Every time chart honours the Range control and marks timeline events.
const get = n => fetch(`data/${n}.json`).then(r => r.ok ? r.json() : null).catch(() => null);
const [meta, series, sections, top, P, X0] = await Promise.all(['meta', 'series', 'sections', 'top', 'projects', 'extras'].map(get));
const X = X0 || {};
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const isN = v => typeof v === 'number' && isFinite(v);
const fmt = n => !isN(n) ? '–' : Math.abs(n) >= 1e6 ? (n / 1e6).toFixed(Math.abs(n) >= 1e7 ? 1 : 2) + 'M' : Math.abs(n) >= 1e4 ? (n / 1e3).toFixed(Math.abs(n) >= 1e5 ? 0 : 1) + 'k' : Math.round(n).toLocaleString('en');
const num = n => !isN(n) ? '–' : Number.isInteger(n) || Math.abs(n) >= 100 ? fmt(n) : n.toFixed(Math.abs(n) < 10 ? 2 : 1);
const pct = x => !isN(x) ? '–' : (100 * x).toFixed(Math.abs(x) < 0.1 ? 1 : 0) + '%';
const pct1 = x => !isN(x) ? '–' : (100 * x).toFixed(1) + '%';
const secs = s => !isN(s) ? '–' : s >= 3600 ? (s / 3600).toFixed(1) + ' h' : s >= 120 ? Math.round(s / 60) + ' min' : Math.round(s) + ' s';
const sgn = (n, f = fmt) => !isN(n) ? '–' : (n > 0 ? '+' : n < 0 ? '−' : '±') + f(Math.abs(n));
const ts = d => Date.parse(d + 'T00:00:00Z');
const day = v => new Date(v).toISOString().slice(0, 10);
const DAY = 864e5;
const nice = x => { const e = 10 ** Math.floor(Math.log10(x)), m = x / e; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * e; };
const css = n => getComputedStyle(document.body).getPropertyValue(n).trim();
let S, OTHER, TXT2, GRID, GOOD, WARN, CRIT;
const palette = () => { S = [1, 2, 3, 4, 5, 6, 7, 8].map(i => css(`--s${i}`)); OTHER = css('--muted'); TXT2 = css('--text-secondary'); GRID = css('--grid'); GOOD = css('--good'); WARN = css('--warning'); CRIT = css('--critical'); };
palette();
const L = series.at(-1), lastD = L.date, firstD = series[0].date;
const byDate = Object.fromEntries(series.map(r => [r.date, r]));
const rok = series.filter(r => r.roslyn && (r.roslyn.status === 'ok' || r.roslyn.status === 'partial'));
let measure = L.tokensMissing === 0 && series.some(r => r.kinds.code.tokens) ? 'tokens' : 'lines';
let range = 'all';

// Index of the snapshot n steps back, or the newest one at least `weeks` weeks (less 3 days) back.
function back(dates, i, { n, weeks }) {
  if (n != null) return i - n >= 0 ? i - n : null;
  const cut = ts(dates[i]) - (7 * weeks - 3) * DAY; let j = null;
  dates.forEach((d, k) => { if (ts(d) <= cut) j = k; });
  return j;
}

// ---------- charts
Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.font.size = 11.5;
Chart.defaults.animation = false;
const charts = {};
const evPlugin = {
  id: 'events',
  afterDatasetsDraw(ch) {
    const xs = ch.scales.x, a = ch.chartArea, c = ch.ctx;
    if (!xs || xs.type !== 'linear') return;
    for (const e of meta.events || []) {
      const x = xs.getPixelForValue(ts(e.date));
      if (x < a.left || x > a.right) continue;
      c.save(); c.strokeStyle = TXT2; c.globalAlpha = .55; c.setLineDash([3, 3]); c.lineWidth = 1;
      c.beginPath(); c.moveTo(x, a.top); c.lineTo(x, a.bottom); c.stroke();
      if (a.bottom - a.top > 120) { c.globalAlpha = .8; c.fillStyle = TXT2; c.font = '10px ' + Chart.defaults.font.family; c.fillText(e.kind === 'ref' ? 'ref switch' : e.kind === 'solution' ? 'solution switch' : e.label.slice(0, 22), x + 3, a.top + 9); }
      c.restore();
    }
  },
};
function xmin() {
  const hi = ts(lastD), lo = ts(firstD);
  const r = range === '5y' ? hi - 5 * 365.25 * DAY : range === '1y' ? hi - 365.25 * DAY : range === 'roslyn' && meta.roslyn ? ts(meta.roslyn.from) : lo;
  return Math.max(lo, r);
}
function mk(id, cfg) {
  charts[id]?.destroy();
  const el = $(id); if (!el) return null;
  charts[id] = new Chart(el, cfg);
  return charts[id];
}
// Time chart. ds: datasets with data [{x: ms, y}]; o: {f: value formatter, y: axis title, stacked, foot(date) -> string|[], zero, max, min}
const rStart = (series.find(r => r.roslyn) || {}).date;
function T(id, type, ds, o = {}) {
  const st = o.from || (o.rx && rStart), lo = st ? Math.max(xmin(), ts(st)) : xmin(), hi = ts(lastD), pad = Math.max(3 * DAY, (hi - lo) * 0.012);
  ds = ds.filter(d => d.data.some(p => isN(p.y)));
  ds.forEach(d => d.data = d.data.filter(p => p.x >= lo - DAY));
  const f = o.f || num;
  if (!ds.length) { charts[id]?.destroy(); const c = $(id); if (c) c.parentElement.dataset.note = 'no data in range'; return; }
  // clip: one period that dwarfs the rest (a branch merge) would flatten everything else; cap the axis, hover keeps the real value
  let cmax, cmin;
  const wrap = $(id)?.parentElement; if (wrap) delete wrap.dataset.note;
  if (o.clip) {
    const v = ds.flatMap(d => d.data.map(p => p.y)).filter(isN), a = v.map(Math.abs).sort((x, y) => x - y);
    const q = a[Math.floor(0.95 * (a.length - 1))] || 0;
    if (a.length > 8 && q > 0 && a.at(-1) > 3 * q) {
      const cap = nice(1.8 * q);
      cmax = Math.max(...v) > cap ? cap : undefined; cmin = Math.min(...v) < -cap ? -cap : undefined;
      if (wrap) wrap.dataset.note = `axis capped at ${fmt(cap)}; peak ${fmt(a.at(-1))} runs off the chart`;
    }
  }
  mk(id, {
    type, data: { datasets: ds }, plugins: [evPlugin],
    options: {
      maintainAspectRatio: false, parsing: false, normalized: true, spanGaps: false,
      interaction: { mode: 'index', axis: 'x', intersect: false },
      plugins: {
        legend: { display: ds.length > 1, position: 'bottom', labels: { color: TXT2, boxWidth: 10, boxHeight: 10, usePointStyle: true, pointStyle: 'rectRounded', padding: 10 } },
        tooltip: { mode: 'index', axis: 'x', intersect: false, itemSort: (a, b) => o.stacked ? b.datasetIndex - a.datasetIndex : a.datasetIndex - b.datasetIndex,
          filter: it => isN(it.parsed.y),
          callbacks: { title: it => day(it[0].parsed.x), label: c => `${c.dataset.label}: ${f(c.parsed.y)}`, footer: it => o.foot ? o.foot(day(it[0].parsed.x)) || '' : '' } },
      },
      scales: {
        x: { type: 'linear', stacked: type === 'bar' && !!o.stacked, min: lo - pad, max: hi + pad, grid: { display: false }, border: { color: GRID },
             ticks: { color: TXT2, maxTicksLimit: (hi - lo) < 240 * DAY ? 6 : 8, callback: v => (hi - lo) < 240 * DAY ? day(v).slice(5) : day(v).slice(0, (hi - lo) > 2000 * DAY ? 4 : 7) } },
        y: { stacked: !!o.stacked, beginAtZero: o.zero !== false, min: o.min ?? cmin, max: o.max ?? cmax, grid: { color: GRID }, border: { display: false },
             title: { display: !!o.y, text: o.y, color: TXT2, font: { size: 11 } }, ticks: { color: TXT2, maxTicksLimit: 6, callback: v => (o.tf || f)(v) } },
      },
      elements: { point: { radius: ds.some(d => d.data.length < 3) ? 3 : 0, hitRadius: 8, hoverRadius: 4 }, line: { borderWidth: 2, tension: 0 } },
    },
  });
}
const line = (label, color, data, fill) => ({ label, data, borderColor: color, backgroundColor: fill ? color + 'cc' : color, fill: fill ? (fill === true ? 'stack' : fill) : false, borderWidth: fill ? 1 : 2, pointBackgroundColor: color });
const bar = (label, color, data) => ({ label, data, backgroundColor: color, borderRadius: 2, barPercentage: 0.9, categoryPercentage: 1, maxBarThickness: 16, borderColor: 'transparent' });
const dash = (label, color, data) => ({ ...line(label, color, data), borderDash: [4, 4], borderWidth: 1.5 });
const pts = (rows, f) => rows.map(r => ({ x: ts(r.date), y: (v => isN(v) ? v : null)(f(r)) }));
// Horizontal bars over categories.
function HB(id, labels, ds, o = {}) {
  const w = $(id)?.parentElement; if (!w) return;
  w.style.height = (labels.length * 19 + 70) + 'px';
  const f = o.f || num;
  mk(id, {
    type: 'bar', data: { labels, datasets: ds },
    options: {
      indexAxis: 'y', maintainAspectRatio: false,
      plugins: { legend: { display: ds.length > 1, position: 'bottom', labels: { color: TXT2, boxWidth: 10, boxHeight: 10 } },
        tooltip: { callbacks: { label: c => `${c.dataset.label}: ${f(c.parsed.x)}`, footer: it => o.foot ? o.foot(it[0].dataIndex) || '' : '' } } },
      scales: { x: { stacked: !!o.stacked, grid: { color: GRID }, border: { display: false }, ticks: { color: TXT2, maxTicksLimit: 6, callback: v => f(v) }, title: { display: !!o.x, text: o.x, color: TXT2 } },
                y: { stacked: !!o.stacked, grid: { display: false }, ticks: { color: TXT2, autoSkip: false, font: { size: 11 }, callback(v) { const s = this.getLabelForValue(v), n = this.chart.width < 520 ? 22 : 34; return s.length > n ? '…' + s.slice(1 - n) : s; } } } },
    },
  });
}

// ---------- tables. cols: {h, v(row) -> value, f(value, row) -> html, t(row) -> tooltip, cls, g (column group)}
function tbl(el, cols, rows, o = {}) {
  if (!el) return;
  let by = o.sort ?? null, dir = o.dir ?? -1;
  const cmp = (a, b) => { const x = cols[by].v(a), y = cols[by].v(b); if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1; return dir * (x > y ? 1 : x < y ? -1 : 0); };
  const cell = (c, r) => { const v = c.v(r); return `<td class="${c.cls || ''}${c.g ? ' cg-' + c.g : ''}"${c.t ? ` title="${esc(c.t(r))}"` : ''}>${c.f ? c.f(v, r) : v == null ? '–' : typeof v === 'number' ? num(v) : esc(v)}</td>`; };
  const draw = () => {
    const rs = by == null ? rows : [...rows].sort(cmp);
    let head = '';
    if (o.groups) {   // a header row naming the column groups
      const runs = []; cols.forEach(c => { const g = c.g || ''; if (runs.length && runs.at(-1)[0] === g) runs.at(-1)[1]++; else runs.push([g, 1]); });
      head = `<tr>${runs.map(([g, n]) => `<th class="grp${g ? ' cg-' + g : ''}" colspan="${n}">${esc(o.groups[g] || '')}</th>`).join('')}</tr>`;
    }
    el.innerHTML = `<thead>${head}<tr>${cols.map((c, i) => `<th data-i="${i}" class="${c.cls || ''}${c.g ? ' cg-' + c.g : ''}${by === i ? ' sorted' : ''}"${c.tip ? ` title="${esc(c.tip)}"` : ''}>${c.h}${by === i ? (dir < 0 ? ' ▾' : ' ▴') : ''}</th>`).join('')}</tr></thead>` +
      `<tbody>${rs.length ? rs.map(r => `<tr>${cols.map(c => cell(c, r)).join('')}</tr>`).join('') : `<tr><td colspan="${cols.length}" class="empty">${o.empty || 'Nothing to show.'}</td></tr>`}</tbody>`;
    el.querySelectorAll('th[data-i]').forEach(th => th.onclick = () => { const i = +th.dataset.i; dir = by === i ? -dir : (typeof cols[i].v(rows[0] || {}) === 'string' ? 1 : -1); by = i; draw(); });
  };
  draw();
}
const nameCell = (v, r, tip) => `<span title="${esc(tip ?? v)}">${esc(v ?? '–')}</span>`;
const shortFile = f => { const p = String(f || '').split('/'); return p.length > 2 ? '…/' + p.slice(-2).join('/') : f; };

// ---------- header
document.title = `${meta.name} · repo history`;
$('title').textContent = meta.name;
$('eyebrow').textContent = `Repo history · ${meta.from} to ${meta.to} · ${meta.snapshots} snapshots`;
$('lede').innerHTML = `Weekly snapshots for the last year, monthly before that; each is the last commit on or before the date (UTC). Latest commit <code>${esc(meta.commit)}</code>${meta.commitDate ? ` (${esc(meta.commitDate)})` : ''}` +
  (meta.refs?.length ? `, on <code>${esc(meta.refs.at(-1).ref)}</code>` : '') + (meta.scope === 'solution' && meta.scopeSolution ? `. Counts only projects in <code>${esc(meta.scopeSolution)}</code>.` : '.');

const dates = series.map(r => r.date), rdates = rok.map(r => r.date);
const i4 = back(dates, dates.length - 1, { n: 4 }), i52 = back(dates, dates.length - 1, { weeks: 52 });
const r4 = back(rdates, rdates.length - 1, { n: 4 }), r52 = back(rdates, rdates.length - 1, { weeks: 52 });
function deltas(now, at4, at52, f = fmt, isPct) {
  const one = (then, lbl) => {
    if (!isN(now) || !isN(then)) return `<span class="d">– <i>${lbl}</i></span>`;
    const d = now - then, rel = then ? d / Math.abs(then) : null;
    return `<span class="d">${d > 0 ? '▲' : d < 0 ? '▼' : '·'} ${isPct ? sgn(d * 100, v => v.toFixed(1)) + ' pts' : sgn(d, f)}${!isPct && isN(rel) && d ? ` (${sgn(rel * 100, v => v.toFixed(1))}%)` : ''} <i>${lbl}</i></span>`;
  };
  return one(at4, 'vs 4 snapshots ago') + one(at52, 'vs 1 year ago');
}
const tile = (b, lbl, d = '', tip) => `<div class="tile"${tip ? ` title="${esc(tip)}"` : ''}><b>${b}</b><span class="lbl">${lbl}</span>${d}</div>`;
const sAt = i => i == null ? null : series[i];
const rAt = i => i == null ? null : rok[i].roslyn;
const kv = (r, k, x) => r ? r.kinds[k][x] : null;
const ratio = (r, x) => r && r.kinds.code[x] ? r.kinds.test[x] / r.kinds.code[x] : null;
const cshare = r => r && (r.kinds.code.comment + r.kinds.code.code) ? r.kinds.code.comment / (r.kinds.code.comment + r.kinds.code.code) : null;
const LR = rok.at(-1)?.roslyn;
const tl = [];
if (LR && isN(LR.scoreTotal)) {
  for (const [k, lbl] of [['scoreTotal', 'reforge score, total'], ['scoreImplementation', 'score, implementation'], ['scoreSurface', 'score, surface']])
    tl.push(tile(fmt(LR[k]), `${lbl} · ${rok.at(-1).date}`, deltas(LR[k], rAt(r4)?.[k], rAt(r52)?.[k]), 'Roslyn snapshots only; deltas compare Roslyn snapshots'));
}
const tokOk = series.some(r => r.kinds.code.tokens);
if (tokOk) {
  tl.push(tile(fmt(K('code', 'tokens')), 'production tokens', deltas(K('code', 'tokens'), kv(sAt(i4), 'code', 'tokens'), kv(sAt(i52), 'code', 'tokens'))));
  tl.push(tile(fmt(K('test', 'tokens')), 'test tokens', deltas(K('test', 'tokens'), kv(sAt(i4), 'test', 'tokens'), kv(sAt(i52), 'test', 'tokens'))));
}
function K(k, x) { return L.kinds[k][x]; }
tl.push(tile(fmt(K('code', 'lines')), 'production lines', deltas(K('code', 'lines'), kv(sAt(i4), 'code', 'lines'), kv(sAt(i52), 'code', 'lines'))));
tl.push(tile(fmt(K('test', 'lines')), 'test lines', deltas(K('test', 'lines'), kv(sAt(i4), 'test', 'lines'), kv(sAt(i52), 'test', 'lines'))));
const rm = tokOk ? 'tokens' : 'lines';
tl.push(tile(isN(ratio(L, rm)) ? ratio(L, rm).toFixed(2) : '–', `test to code, ${rm}` + (tokOk ? ` · lines ${isN(ratio(L, 'lines')) ? ratio(L, 'lines').toFixed(2) : '–'}` : ''), deltas(ratio(L, rm), ratio(sAt(i4), rm), ratio(sAt(i52), rm), v => v.toFixed(2))));
tl.push(tile(pct1(cshare(L)), 'comment share of code', deltas(cshare(L), cshare(sAt(i4)), cshare(sAt(i52)), null, true)));
tl.push(tile(fmt(L.projects), `projects · ${L.sdkStyle ?? '–'} SDK-style, ${L.legacy ?? '–'} pre-SDK`, deltas(L.projects, sAt(i4)?.projects, sAt(i52)?.projects)));
const famTxt = r => r ? Object.entries(r.families).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k} ${v}`).join(', ') || 'none' : '–';
tl.push(tile(esc(Object.keys(L.families).length === 1 ? Object.keys(L.families)[0] : `${Object.keys(L.families).length} families`), `frameworks · ${esc(famTxt(L))}`,
  `<span class="d">${esc(famTxt(sAt(i52)))} <i>1 year ago</i></span>`, `Now: ${famTxt(L)}\n4 snapshots ago: ${famTxt(sAt(i4))}\n1 year ago: ${famTxt(sAt(i52))}`));
$('tiles').innerHTML = tl.join('');

// alerts: Roslyn availability, load failures, seen out of band
const al = [];
const RA = meta.roslyn;
al.push(`<div class="alert">${!meta.roslynTried ? 'Roslyn metrics were not collected for this repo.'
  : !RA ? 'Roslyn could not load any snapshot that was tried.'
  : `Roslyn metrics run from <b>${RA.from}</b> to ${RA.to} (${RA.snapshots} snapshots).` + (RA.stoppedAt
    ? ` The ${RA.stoppedAt} snapshot failed: ${esc(RA.stopReason).slice(0, 220)}. At that point the repo had ${RA.stopDotnet?.projects ?? '–'} projects, ${RA.stopDotnet?.legacy ?? '–'} of them pre-SDK style.`
    : RA.untriedBefore ? ' Older snapshots have not been scored yet.' : '')}</div>`);
if (LR && LR.loadFailures > 0) {
  const names = LR.loadFailureNames;
  const n = `<b>${LR.loadFailures} project${LR.loadFailures > 1 ? 's' : ''}</b>`;
  const always = rok.filter(r => r.roslyn.loadFailures > 0).length;
  al.push(`<div class="alert warn"><b class="tag">Load failures</b>${names ? `<span data-tip title="${esc(names.join('\n'))}">${n}</span>` : n} failed to load in Roslyn at the latest snapshot` +
    `${always > 1 ? ` (and in ${always} of ${rok.length} Roslyn snapshots)` : ''}; their code is missing from every Roslyn figure on this page.${names ? '' : ' reforge reports the count only, not the names.'}` +
    (LR.build && LR.build.clean === false ? ` reforge marks the build <b>unclean</b>: ${LR.build.projects_loaded ?? '–'} of ${LR.build.projects_total ?? '–'} projects loaded, ${LR.build.compile_errors ?? '–'} compile errors, ${LR.build.unresolved_refs ?? '–'} unresolved references.` : '') + `</div>`);
}
const offSeen = rok.filter(r => isN(r.roslyn.seen) && (r.roslyn.seen > 1.05 || r.roslyn.seen < 0.8));
if (offSeen.length) {
  const ls = LR?.seen, latestOff = isN(ls) && (ls > 1.05 || ls < 0.8);
  al.push(`<div class="alert note"><b class="tag">Note</b>${latestOff ? `At the latest snapshot reforge loaded <b>${pct(ls)}</b> of the C# lines cloc counts. ` : ''}` +
    `${offSeen.length} of ${rok.length} Roslyn snapshots are outside 80–105% (${offSeen.slice(-3).map(r => `${r.date}: ${pct(r.roslyn.seen)}`).join(', ')}${offSeen.length > 3 ? ', …' : ''}). ` +
    `${latestOff && ls > 1.05 ? 'Above 100% means the two tools count lines differently or reforge sees files cloc does not; ' : ''}compare Roslyn sizes with the files counts with care.</div>`);
}
$('alerts').innerHTML = al.join('');
const hint = [];
if (meta.tokensMissing) hint.push(`${fmt(meta.tokensMissing)} files at the latest snapshot have no token count yet (no API key on the run); token totals leave them out`);
if (meta.tokensTooBig) hint.push(`${fmt(meta.tokensTooBig)} files over the size limit are not token-counted`);
$('measureHint').textContent = hint.join('. ') + (hint.length ? '. Token figures are never estimated.' : '');
if (!meta.roslyn) $('rangeRoslyn').disabled = true;

// Backfill progress: per-snapshot status per step from the last page build, with the "now" line kept live by polling
// data/progress.json, which the run rewrites at every step.
{
  const PG = meta.progress;
  if (PG && PG.dates?.length) {
    $('progress').hidden = false;
    const CODE = { d: 'done', p: 'partial', f: 'failed', s: 'skipped', o: 'outdated, will be redone', '.': 'pending', w: 'working on it now', '-': 'not scheduled', x: 'not tried (step stopped)' };
    const CLS = { d: 'pc-d', p: 'pc-p', f: 'pc-f', s: 'pc-s', o: 'pc-o', '.': 'pc-dot', w: 'pc-w', '-': 'pc-dash', x: 'pc-x' };
    const ORDER = ['d', 'p', 'f', 's', 'w', 'o', '.', 'x', '-'];
    const steps = ['files', 'churn', 'coverage', 'roslyn'].filter(s => PG.cells[s]);
    const N = PG.dates.length;
    const dur = s => { s = Math.round(s); if (s < 90) return `${s} s`; const m = Math.round(s / 60); if (m < 90) return `${m} min`; const h = s / 3600; return h < 48 ? `${h.toFixed(1)} h` : `${(h / 24).toFixed(1)} days`; };
    const ago = iso => iso ? dur((Date.now() - Date.parse(iso)) / 1000) + ' ago' : '';
    const local = iso => iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '';
    const bars = [];
    for (const s of steps) {
      const c = PG.cells[s], n = {}; for (const ch of c) n[ch] = (n[ch] || 0) + 1;
      const due = N - (n['-'] || 0), done = (n.d || 0) + (n.p || 0) + (n.f || 0) + (n.s || 0);
      const segs = ORDER.filter(k => n[k] && k !== '-').map(k => `<span class="${CLS[k]}" style="width:${100 * n[k] / due}%" title="${CODE[k]}: ${n[k]}"></span>`).join('');
      const extra = [n.f && `${n.f} failed`, n.o && `${n.o} to redo`, n.x && `${n.x} not tried`].filter(Boolean).join(', ');
      bars.push(`<b>${s}</b><div class="progbar">${segs}</div><span class="pn">${done} of ${due} done${extra ? ` · ${extra}` : ''}${n['-'] ? ` · ${n['-']} not scheduled` : ''}</span>`);
    }
    $('progBars').innerHTML = bars.join('');
    const tick = i => i === 0 || i === N - 1 || PG.dates[i].slice(0, 4) !== PG.dates[i - 1].slice(0, 4);
    const axis = PG.dates.map((d, i) => tick(i) ? `<span>${i === N - 1 ? d : d.slice(0, 4)}</span>` : '').filter(Boolean);
    const row = s => `<b>${s}</b><div class="progrow" data-step="${s}">${[...PG.cells[s]].map((ch, i) => `<i class="${CLS[ch]}" data-i="${i}" title="${PG.dates[i]} · ${s}: ${CODE[ch]}"></i>`).join('')}</div>`;
    $('progStrip').innerHTML = steps.map(row).join('') + `<span></span><div class="progaxis">${axis.join('')}</div>`;
    $('progLegend').innerHTML = `<span class="progkey">${ORDER.filter(k => k !== '-' || PG.every > 1).map(k => `<i class="${CLS[k]}"></i>${CODE[k]}`).join('')}</span>` +
      `<br>Oldest snapshot on the left, newest on the right; the run works right to left (newest first). Roslyn records from another reforge version than <code>${esc(PG.reforge || '?')}</code>, or an older record format, count as outdated and are redone.`;
    const now = live => {
      const P2 = live || PG, cur = P2.current, upd = P2.updated, state = P2.state;
      const stale = state === 'running' && upd && Date.now() - Date.parse(upd) > 45 * 60e3;
      const left = PG.secondsLeft ? ` About ${dur(PG.secondsLeft)} of work left at the recent pace (Roslyn ${dur(PG.secondsPerSnapshot.roslyn || 0)}, coverage ${dur(PG.secondsPerSnapshot.coverage || 0)} per snapshot).` : '';
      let html;
      if (state === 'running' && cur) html = `<div class="alert${stale ? ' warn' : ' note'}"><b class="tag">${stale ? 'Stalled?' : 'Running'}</b><b>${esc(cur.step)}</b> on the ${esc(cur.date)} snapshot (${cur.n} of ${N}), since ${local(cur.since)}. Last update ${ago(upd)}${stale ? ' — nothing for over 45 minutes; the run may have died (pid ' + esc(String(P2.pid)) + ').' : '.'}${left}</div>`;
      else if (state === 'done') html = `<div class="alert note"><b class="tag">Done</b>The last run finished ${ago(upd)} (${local(upd)}).${left ? ' Some snapshots are still missing or outdated; run again to fill them.' : ''}</div>`;
      else if (state) html = `<div class="alert warn"><b class="tag">${esc(state)}</b>The last run ${esc(state)} ${ago(upd)}${P2.error ? `: <code>${esc(P2.error)}</code>` : '.'}${left}</div>`;
      else html = `<div class="alert"><b class="tag">No run info</b>This output has no progress file yet (written by runs from this version on). Bars below are from the saved records.${left}</div>`;
      $('progNow').innerHTML = html;
      $('progSub').textContent = `${N} planned snapshots, ${PG.dates[0]} to ${PG.dates[N - 1]}. Page data built ${ago(meta.built)}; reload to refresh the bars.` + (P2.started ? ` Run started ${local(P2.started)}.` : '');
      // move the pulsing cell to whatever the run is on now
      document.querySelectorAll('#progStrip i.pc-w').forEach(e => { e.className = CLS['.']; });
      if (state === 'running' && cur) {
        const i = PG.dates.indexOf(cur.date), e = document.querySelector(`#progStrip .progrow[data-step="${cur.step}"] i[data-i="${i}"]`);
        if (e && !e.classList.contains('pc-d')) { e.className = CLS.w; e.title = `${cur.date} · ${cur.step}: ${CODE.w}`; }
      }
    };
    now();
    const poll = async () => { try { const r = await fetch('data/progress.json', { cache: 'no-store' }); if (r.ok) now(await r.json()); } catch { } };
    poll(); setInterval(poll, 60e3);
  }
}

// ---------- size, languages, net growth, ratio, comment, sections
const KINDS = () => [['code', 'Production code', S[0]], ['test', 'Tests', S[1]], ['docs', 'Docs', S[2]], ['other', 'Config, data, markup', S[3]], ['generated', 'Generated', OTHER]];
const munit = () => measure === 'tokens' ? 'tokens' : 'lines';
function drawSize() {
  const m = measure, kinds = m === 'tokens' ? KINDS().slice(0, 4) : KINDS();
  T('cKinds', 'line', kinds.map(([k, label, c]) => line(label, c, pts(series, r => r.kinds[k][m]), true)), { stacked: true, y: munit(), f: fmt,
    foot: d => { const r = byDate[d]; return r ? `files: ${fmt(r.kinds.code.files)} code, ${fmt(r.kinds.test.files)} test · ${r.ref ? 'ref ' + r.ref : ''}` : ''; } });
  // languages: code + test, in the measure
  const lv = (r, lg) => { const v = r.langs?.[lg]; return v ? (m === 'tokens' ? v[2] + v[3] : v[0] + v[1]) : 0; };
  const langs = Object.keys(L.langs || {}).sort((a, b) => lv(L, b) - lv(L, a));
  const allL = [...new Set(series.flatMap(r => Object.keys(r.langs || {})))];
  const topL = langs.slice(0, 7), restL = allL.filter(x => !topL.includes(x));
  const lds = topL.map((lg, i) => line(lg, S[i], pts(series, r => r.langs ? lv(r, lg) : null), true));
  if (restL.length) lds.push(line(`Other (${restL.length})`, OTHER, pts(series, r => r.langs ? restL.reduce((t, lg) => t + lv(r, lg), 0) : null), true));
  T('cLangs', 'line', lds, { stacked: true, y: m === 'tokens' ? 'tokens' : 'code lines (cloc)', f: fmt,
    foot: d => { const r = byDate[d], v = r?.langs?.['C#']; return v ? `C#: ${fmt(v[0])} code + ${fmt(v[1])} test lines` : ''; } });
  T('cRatio', 'line', [line(`All languages, ${m}`, S[0], pts(series, r => ratio(r, m))),
    line('Reforge C# lines', S[1], pts(series, r => r.roslyn && (r.roslyn.status === 'ok' || r.roslyn.status === 'partial') && r.roslyn.locProd ? r.roslyn.locTest / r.roslyn.locProd : null))],
    { f: v => isN(v) ? v.toFixed(2) : '–', y: 'test ÷ production' });
  // sections
  const idx = m === 'tokens' ? [0, 1] : [2, 3];
  const val = (s, d) => { const v = sections[s][d]; return v ? v[idx[0]] + v[idx[1]] : 0; };
  const names = Object.keys(sections).sort((a, b) => val(b, lastD) - val(a, lastD));
  const topN = names.slice(0, 7), rest = names.slice(7);
  const ds = topN.map((s, i) => line(s, S[i], pts(series, r => val(s, r.date)), true));
  if (rest.length) ds.push(line(`Other (${rest.length})`, OTHER, pts(series, r => rest.reduce((t, s) => t + val(s, r.date), 0)), true));
  T('cSections', 'line', ds, { stacked: true, y: m === 'tokens' ? 'code + test tokens' : 'code + test lines', f: fmt });
  document.querySelectorAll('[data-measure]').forEach(b => b.classList.toggle('on', b.dataset.measure === m));
}
function drawGrowth() {
  T('cComment', 'line', [line('Comment share', S[0], pts(series.filter(r => r.cloc), cshare))], { f: pct1, y: 'share of code lines' });
  const ch = series.filter(r => r.churn && r.churn.days);
  const per = (r, k) => isN(r.churn[k]) ? r.churn[k] * 7 / r.churn.days : null;
  const netDs = bar('Net lines per week', S[0], pts(ch, r => isN(r.churn.net_added) ? per(r, 'net_added') - per(r, 'net_deleted') : null));
  netDs.backgroundColor = c => (c.raw?.y ?? 0) >= 0 ? S[5] : S[7];
  T('cNet', 'bar', [netDs], { y: 'lines per week', f: fmt, clip: true,
    foot: d => { const r = byDate[d]; return r?.churn ? [`period: ${r.churn.days} days`, `diff: +${fmt(r.churn.net_added)} −${fmt(r.churn.net_deleted)} lines`, `generated: +${fmt(r.churn.generated_added)} −${fmt(r.churn.generated_deleted)}`] : ''; } });
  // frameworks
  const famOrder = f => f === '.NET Framework' ? 0 : f === '.NET Standard' ? 1 : f.startsWith('.NET Core') ? 2 + parseFloat(f.slice(10)) / 10 : f.startsWith('.NET ') ? 10 + parseInt(f.slice(5)) : 99;
  const fams = [...new Set(series.flatMap(r => Object.keys(r.families)))].sort((a, b) => famOrder(a) - famOrder(b));
  const shown = fams.length > 8 ? fams.slice(-7) : fams, folded = fams.filter(f => !shown.includes(f));
  const famDs = shown.map((f, i) => ({ ...line(f, S[i], pts(series, r => r.families[f] || 0), true), stepped: 'before' }));
  if (folded.length) famDs.unshift({ ...line(`Older (${folded.length})`, OTHER, pts(series, r => folded.reduce((t, f) => t + (r.families[f] || 0), 0)), true), stepped: 'before' });
  T('cFrameworks', 'line', famDs, { stacked: true, y: 'projects', f: fmt,
    foot: d => { const r = byDate[d]; return r ? [`${r.sdkStyle ?? '–'} SDK-style, ${r.legacy ?? '–'} pre-SDK`, Object.entries(r.frameworks || {}).map(([k, v]) => `${k} ${v}`).join(', ')] : ''; } });
  // churn
  T('cChurn', 'line', [line('Added', S[5], pts(ch, r => per(r, 'added'))), line('Deleted', S[7], pts(ch, r => per(r, 'deleted')))], { y: 'lines per week', f: fmt, clip: true,
    foot: d => { const r = byDate[d]; return r?.churn ? `${fmt(r.churn.files)} file changes over ${r.churn.days} days` : ''; } });
  T('cCommits', 'bar', [bar('Commits per week', S[0], pts(ch, r => per(r, 'commits')))], { y: 'commits per week', clip: true,
    foot: d => { const r = byDate[d]; return r?.churn ? `${fmt(r.churn.commits)} commits, ${fmt(r.churn.merges)} merges over ${r.churn.days} days` : ''; } });
  T('cAuthors', 'bar', [bar('Authors', S[2], pts(ch, r => r.churn.authors))], { y: 'authors', f: fmt, foot: d => { const r = byDate[d]; return r?.churn ? `over ${r.churn.days} days` : ''; } });
}

// sections table (once)
{
  const recent = series.slice(-13).map(r => r.date);
  const rows = Object.entries(sections).filter(([, v]) => v[lastD] && (v[lastD][2] + v[lastD][3] > 0)).map(([s, v]) => {
    const x = v[lastD], x12 = v[series.at(-13)?.date];
    return { s, ct: x[0], tt: x[1], cl: x[2], tl: x[3], cs: x[4] + x[5] ? x[4] / (x[4] + x[5]) : null, ratio: x[2] ? x[3] / x[2] : null,
      ch: recent.reduce((t, d) => t + ((v[d] || [])[6] || 0), 0), cm: recent.reduce((t, d) => t + ((v[d] || [])[7] || 0), 0),
      grow: x12 ? (x[2] + x[3]) - (x12[2] + x12[3]) : null };
  });
  tbl($('tSections'), [{ h: 'Section', v: r => r.s, cls: 'l name' }, { h: 'Code tokens', v: r => tokOk ? r.ct : null, f: fmt }, { h: 'Test tokens', v: r => tokOk ? r.tt : null, f: fmt },
    { h: 'Code lines', v: r => r.cl, f: fmt }, { h: 'Test lines', v: r => r.tl, f: fmt }, { h: 'Test : code lines', v: r => r.ratio, f: v => isN(v) ? v.toFixed(2) : '–' },
    { h: 'Comment share', v: r => r.cs, f: pct }, { h: 'Growth, 12 snapshots', v: r => r.grow, f: v => sgn(v), tip: 'code + test lines now minus 12 snapshots ago' },
    { h: 'Lines churned, 12 snapshots', v: r => r.ch, f: fmt }, { h: 'Commits, 12 snapshots', v: r => r.cm, f: fmt }], rows, { sort: tokOk ? 1 : 3 });
}

// ---------- Roslyn solution level
const rget = (r, k) => r.roslyn?.[k];
const RGRID = [
  ['Reforge score', 'score points', [['scoreTotal', 'Total'], ['scoreImplementation', 'Implementation'], ['scoreSurface', 'Surface']]],
  ['Score charges', 'score points', [['sectionSizeCharge', 'Section size charge'], ['classSizeCharge', 'Class size charge']]],
  ['Production vs test lines (reforge)', 'lines', [['locProd', 'Production'], ['locTest', 'Test']], r => `${fmt(r.filesProd)} production files, ${fmt(r.filesTest)} test files`],
  ['Reach per file: average and p95', 'files reached', [['avgReach', 'Average'], ['p95Reach', '95th percentile']]],
  ['Max reach', 'files reached', [['maxReach', 'Max'], ['maxReachNoWiring', 'Max, wiring dropped']], r => [`max: ${r.maxReachFile || '–'}`, r.maxReachNoWiringFile ? `wiring dropped: ${r.maxReachNoWiringFile}` : null].filter(Boolean)],
  ['Fan-out per file: average', 'files used directly', [['avgFanOut', 'Average']]],
  ['Max fan-out', 'files used directly', [['maxFanOut', 'Max']], r => r.maxFanOutFile ? `file: ${r.maxFanOutFile}` : ''],
  ['Cyclomatic complexity per method: average and p95', 'cyclomatic', [['avgCyclomatic', 'Average'], ['p95Cyclomatic', '95th percentile']]],
  ['Max cyclomatic complexity', 'cyclomatic', [['maxCyclomatic', 'Max']], r => r.maxCyclomaticMethod ? `method: ${r.maxCyclomaticMethod}` : ''],
  ['Cognitive complexity per method', 'cognitive', [['cognitiveAvg', 'Average'], ['cognitiveP95', '95th percentile']], r => isN(r.cognitiveMax) ? `max: ${r.cognitiveMax}` : ''],
  ['Class size: average and p95', 'lines per class', [['avgClassLoc', 'Average'], ['p95ClassLoc', '95th percentile']]],
  ['Largest class', 'lines', [['maxClassLoc', 'Max']], r => r.maxClassLocName ? `class: ${r.maxClassLocName}` : ''],
  ['File dependency cycles', 'cycles', [['cycleCount', 'Cycles']]],
  ['Core: files in the largest cycle', 'files', [['coreFileCount', 'Core files']], r => isN(r.coreSizePct) ? `${pct1(r.coreSizePct)} of files` : ''],
  ['Classes and interfaces', 'types', [['classes', 'Classes'], ['interfaces', 'Interfaces']]],
  ['Methods and test methods', 'methods', [['methods', 'Methods'], ['testMethods', 'Test methods']]],
  ['Exported types and unused surface', 'count', [['exportedTypes', 'Exported types'], ['exportedTypesUnusedExternally', 'Types unused outside their project'], ['exportedMethodsUnusedExternally', 'Methods unused outside their project']]],
  ['Load failures', 'projects', [['loadFailures', 'Projects that failed to load']], r => r.loadFailureNames ? r.loadFailureNames.join(', ') : ''],
  ['Test coverage (lines, tests step)', 'covered', [['coverage', 'Covered']], null, pct],
];
function drawRoslyn() {
  if (!series.some(r => r.roslyn)) { $('structure').hidden = true; return; }
  const rs = series.filter(r => r.roslyn);
  $('structSub').textContent = `Solution-wide figures from reforge (Roslyn), ${rok.length} loadable snapshots${rok.length ? `, ${rok[0].date} to ${rok.at(-1).date}` : ''}. Hover a point for the file, method or class behind a maximum.`;
  const stat = { ok: [GOOD, 'ok'], partial: [WARN, 'partial'], failed: [CRIT, 'failed'], 'no-solution': [CRIT, 'no solution'] };
  const seenDs = Object.entries(stat).filter(([k]) => rs.some(r => r.roslyn.status === k)).map(([k, [c, label]]) =>
    bar(label, c, pts(rs.filter(r => r.roslyn.status === k), r => k === 'ok' || k === 'partial' ? Math.min(r.roslyn.seen ?? 0, 1.5) : 0.02)));
  const span = rs.map(r => ({ x: ts(r.date) }));
  seenDs.push(dash('80%', TXT2, span.map(p => ({ ...p, y: 0.8 }))), dash('105%', TXT2, span.map(p => ({ ...p, y: 1.05 }))));
  seenDs.forEach(d => { if (d.borderDash) { d.type = 'line'; d.pointRadius = 0; } });
  T('cSeen', 'bar', seenDs, { rx: true, f: pct, stacked: false, y: 'reforge ÷ cloc C# lines',
    foot: d => { const r = byDate[d]?.roslyn; return r ? [`status ${r.status}, seen ${pct(r.seen)}`, r.loadFailures ? `${r.loadFailures} projects failed to load` : null, r.error ? r.error.slice(0, 120) : null].filter(Boolean) : ''; } });
  const M = RGRID.filter(([, , ks]) => rok.some(r => isN(r.roslyn[ks[0][0]])));
  if (!$('rg0')) $('roslynGrid').innerHTML = M.map((m, i) => `<div><h3>${m[0]}</h3><div class="chart"><canvas id="rg${i}"></canvas></div></div>`).join('');
  M.forEach(([, y, ks, foot, f], i) => T(`rg${i}`, 'line', ks.map(([k, label], j) => line(label, S[j], pts(rok, r => rget(r, k)))),
    { y, f, rx: true, foot: foot ? d => { const r = byDate[d]?.roslyn; return r ? foot(r) : ''; } : null }));
}

// ---------- per-project series
const PI = P ? Object.fromEntries(P.cols.map((c, i) => [c, i])) : {};
const pN = P?.dates.length || 0;
const pv = (p, i, c) => { const row = P?.data[p]?.[i]; const v = row ? row[PI[c]] : null; return v ?? null; };
const projNames = P ? Object.keys(P.data) : [];
const pLatest = p => pN ? pv(p, pN - 1, 'scoreTotal') ?? pv(p, pN - 1, 'locProd') : null;
const pdts = P ? P.dates.map(ts) : [];
const pPts = (p, c) => pdts.map((x, i) => ({ x, y: (v => isN(v) ? v : null)(pv(p, i, c)) }));
const covOf = (p, i) => { const c = pv(p, i, 'coveragePercent'); if (isN(c)) return c / 100; const cr = P?.coverage?.[p]?.[P.dates[i]]; return cr?.line ?? null; };
let proj = projNames.filter(p => pv(p, pN - 1, 'scoreTotal') != null).sort((a, b) => (pLatest(b) ?? -1) - (pLatest(a) ?? -1))[0] || projNames[0];
const PGRID = [
  ['Reforge score', 'score points', [['scoreTotal', 'Total'], ['scoreImplementation', 'Implementation'], ['scoreSurface', 'Surface'], ['sectionSizeCharge', 'Section size charge'], ['classSizeCharge', 'Class size charge']]],
  ['Production vs test lines (reforge)', 'lines', [['locProd', 'Production'], ['testLoc', 'Test']], (p, i) => `${fmt(pv(p, i, 'files'))} files, ${fmt(pv(p, i, 'testFiles'))} test files`],
  ['Cyclomatic complexity per method', 'cyclomatic', [['cyclomaticAvg', 'Average'], ['cyclomaticP95', '95th percentile'], ['cyclomaticMax', 'Max']]],
  ['Cognitive complexity per method', 'cognitive', [['cognitiveAvg', 'Average'], ['cognitiveP95', '95th percentile'], ['cognitiveMax', 'Max']]],
  ['Largest class', 'lines', [['maxClassLoc', 'Largest class']], (p, i) => pv(p, i, 'maxClassLocName') ? `class: ${pv(p, i, 'maxClassLocName')}` : ''],
  ['Types', 'types', [['classes', 'Classes'], ['interfaces', 'Interfaces'], ['exportedTypes', 'Exported types'], ['internalTypes', 'Internal types']]],
  ['Exported vs internal methods', 'methods', [['exportedReadMethods', 'Exported read'], ['exportedWriteMethods', 'Exported write'], ['internalReadMethods', 'Internal read'], ['internalWriteMethods', 'Internal write']], (p, i) => `${fmt(pv(p, i, 'methods'))} methods in all`],
  ['Unused outside the project', 'count', [['exportedTypesUnusedExternally', 'Exported types'], ['exportedMethodsUnusedExternally', 'Exported methods'], ['exportedWriteMethodsUnusedExternally', 'Exported write methods']]],
  ['Test methods', 'test methods', [['testMethods', 'Test methods']], (p, i) => isN(pv(p, i, 'testMethodsPerClass')) ? `${num(pv(p, i, 'testMethodsPerClass'))} per class` : ''],
  ['Test token ratio (reforge estimate)', 'test ÷ production', [['testTokenRatio', 'Test token ratio']]],
];
function projOptions(filter = '') {
  const q = filter.trim().toLowerCase();
  const list = projNames.filter(p => !q || p.toLowerCase().includes(q)).sort((a, b) => (pLatest(b) ?? -1) - (pLatest(a) ?? -1) || a.localeCompare(b));
  if (list.length && !list.includes(proj) && q) proj = list[0];
  $('projSel').innerHTML = list.map(p => `<option value="${esc(p)}"${p === proj ? ' selected' : ''}>${esc(p)} · ${fmt(pLatest(p))}${pv(p, pN - 1, 'scoreTotal') == null && pv(p, pN - 1, 'locProd') == null ? ' (gone)' : ''}</option>`).join('');
}
function drawProject() {
  if (!P || !pN) { $('projects').hidden = true; return; }
  const p = proj, li = pN - 1;
  $('projInfo').textContent = `${projNames.length} projects · ${pN} Roslyn snapshots, ${P.dates[0]} to ${P.dates[li]}`;
  const sec = sections[p];
  const ti = [['scoreTotal', 'score'], ['locProd', 'production lines'], ['testLoc', 'test lines'], ['methods', 'methods'], ['cyclomaticP95', 'cyclomatic p95'], ['testMethods', 'test methods']];
  const pr4 = back(P.dates, li, { n: 4 });
  $('projTiles').innerHTML = ti.map(([c, lbl]) => { const v = pv(p, li, c), o = pr4 == null ? null : pv(p, pr4, c);
    return tile(num(v), lbl, `<span class="d">${isN(v) && isN(o) ? sgn(v - o, num) : '–'} <i>vs 4 snapshots ago</i></span>`); }).join('') +
    tile(isN(covOf(p, li)) ? pct(covOf(p, li)) : '–', 'line coverage') +
    tile(sec?.[lastD] && tokOk ? fmt(sec[lastD][0]) : '–', 'production tokens (exact)');
  const G = [...PGRID.map(g => ({ rx: true, t: g[0], y: g[1], ds: g[2].map(([c, label], j) => line(label, S[j], pPts(p, c))), foot: g[3] ? d => { const i = P.dates.indexOf(d); return i >= 0 ? g[3](p, i) : ''; } : null }))];
  if (sec) G.push({ t: tokOk ? 'Exact tokens (files producer), full history' : 'Lines (files producer), full history', y: tokOk ? 'tokens' : 'lines',
    ds: [line('Production', S[0], pts(series, r => sec[r.date] ? sec[r.date][tokOk ? 0 : 2] : null)), line('Test', S[1], pts(series, r => sec[r.date] ? sec[r.date][tokOk ? 1 : 3] : null))], f: fmt });
  if (pdts.some((_, i) => isN(covOf(p, i)))) G.push({ rx: true, t: 'Line coverage', y: 'covered', f: pct, ds: [line('Line coverage', S[0], pdts.map((x, i) => ({ x, y: covOf(p, i) })))].concat(
    P.coverage?.[p] ? [line('Branch coverage', S[1], P.dates.map(d => ({ x: ts(d), y: P.coverage[p][d]?.branch ?? null })))] : []) });
  $('projGrid').innerHTML = G.map((g, i) => `<div><h3>${esc(g.t)}</h3><div class="chart"><canvas id="pg${i}"></canvas></div></div>`).join('');
  G.forEach((g, i) => T(`pg${i}`, 'line', g.ds, { y: g.y, f: g.f, foot: g.foot, rx: g.rx }));
  const tf = P.latest[p]?.topFiles || [];
  tbl($('tProjFiles'), [{ h: 'File', v: r => r.file, f: v => nameCell(v.replace(/^[^/]+\//, ''), null, v), cls: 'l name' }, { h: 'Reach', v: r => r.reach }, { h: 'Fan-out', v: r => r.fanOut },
    { h: 'Wiring?', v: r => WIRING.test(r.file) || (r.fanOut ?? 0) <= 1 ? 'yes' : '', cls: 'l', tip: 'composition root or DI wiring; left out of "most entangled"' }], tf, { sort: 1, empty: 'No top files in the latest record.' });
}
const WIRING = /(^|\/)(Program|Startup|Global\.asax|AssemblyInfo)\.cs$|Bootstrapper|ServiceCollectionExtensions|DependencyInjection|ServiceRegistration|Registrations?\.cs$|Module\.cs$|CompositionRoot/i;
if (P && pN) {
  projOptions();
  $('projSel').onchange = e => { proj = e.target.value; drawProject(); };
  $('projFilter').oninput = e => { projOptions(e.target.value); drawProject(); };
}

// ---------- where to look now
function drawLook() {
  if (!P || pN < 2) { $('movers').innerHTML = '<p class="empty">Needs at least two Roslyn snapshots with per-project rows.</p>'; }
  else {
    const li = pN - 1;
    const win = [['last 4 snapshots', back(P.dates, li, { n: 4 })], ['52 weeks', back(P.dates, li, { weeks: 52 })]];
    let html = '', specs = [];
    for (const [lbl, j] of win) {
      if (j == null) { html += `<div><h3>Score movers, ${lbl}</h3><p class="empty">Roslyn per-project history starts ${P.dates[0]} (${pN} snapshots), too short for this window.</p></div>`; continue; }
      const rows = projNames.map(p => {
        const a = pv(p, j, 'scoreTotal'), b = pv(p, li, 'scoreTotal');
        if (a == null && b == null) return null;
        const d = (b ?? 0) - (a ?? 0);
        return { p, now: b, then: a, d, rel: isN(a) && a && isN(b) ? d / a : null, state: a == null ? 'new' : b == null ? 'gone' : '',
          dl: isN(pv(p, li, 'locProd')) && isN(pv(p, j, 'locProd')) ? pv(p, li, 'locProd') - pv(p, j, 'locProd') : null,
          dm: isN(pv(p, li, 'methods')) && isN(pv(p, j, 'methods')) ? pv(p, li, 'methods') - pv(p, j, 'methods') : null };
      }).filter(r => r && r.d);
      const rise = rows.filter(r => r.d > 0).sort((a, b) => b.d - a.d).slice(0, 10), fall = rows.filter(r => r.d < 0).sort((a, b) => a.d - b.d).slice(0, 10);
      const k = specs.length;
      html += `<div><h3>Score rising most, ${lbl} <span class="muted">(since ${P.dates[j]})</span></h3><div class="tablewrap"><table id="mv${k}"></table></div></div>` +
              `<div><h3>Score falling most, ${lbl} <span class="muted">(since ${P.dates[j]})</span></h3><div class="tablewrap"><table id="mv${k + 1}"></table></div></div>`;
      specs.push(rise, fall);
    }
    $('movers').innerHTML = html;
    const cols = [{ h: 'Project', v: r => r.p, f: (v, r) => nameCell(v) + (r.state ? ` <span class="muted">${r.state}</span>` : ''), cls: 'l name' }, { h: 'Score', v: r => r.now, f: fmt },
      { h: 'Δ', v: r => r.d, f: v => sgn(v) }, { h: 'Δ %', v: r => r.rel, f: v => isN(v) ? sgn(v * 100, x => x.toFixed(1)) + '%' : '–' },
      { h: 'Δ lines', v: r => r.dl, f: v => sgn(v) }, { h: 'Δ meth.', v: r => r.dm, f: v => sgn(v) }];
    specs.forEach((rows, k) => tbl($(`mv${k}`), cols, rows, { empty: k % 2 ? 'No project fell.' : 'No project rose.' }));
    $('lookSub').textContent = `Per-project reforge score change, latest Roslyn snapshot ${P.dates[li]} against 4 snapshots and 52 weeks earlier. A higher score means more to untangle. "new": the project was not in the earlier snapshot. Δ lines: production lines (reforge); Δ meth.: methods.`;
    // most entangled per project
    const ent = Object.entries(P.latest).map(([p, v]) => { const f = (v.topFiles || []).filter(t => !WIRING.test(t.file) && (t.fanOut ?? 0) > 1).sort((a, b) => (b.reach ?? 0) - (a.reach ?? 0))[0]; return f ? { p, ...f } : null; }).filter(Boolean);
    tbl($('tEntangled'), [{ h: 'Project', v: r => r.p, cls: 'l name' }, { h: 'File', v: r => r.file, f: v => nameCell(v.replace(/^[^/]+\//, ''), null, v), cls: 'l name' },
      { h: 'Reach', v: r => r.reach, tip: 'files this file depends on, directly or transitively' }, { h: 'Fan-out', v: r => r.fanOut, tip: 'files it uses directly' }], ent, { sort: 2 });
  }
  if (!top) { $('topBlock').hidden = true; return; }
  $('topSub').textContent = `Snapshot ${top.date}, reforge ${top.reforge}. Generated code left out. Hover a name for its file.`;
  const T3 = [['Largest classes', top.classes, [{ h: 'Class', v: r => r.name, f: (v, r) => nameCell(v, r, r.file), cls: 'l name' }, { h: 'Project', v: r => r.section, cls: 'l name' }, { h: 'Lines', v: r => r.lines }, { h: 'Methods', v: r => r.methods }], 2],
              ['Most complex methods', top.methods, [{ h: 'Method', v: r => r.name, f: (v, r) => nameCell(v, r, r.file || v), cls: 'l name' }, { h: 'Project', v: r => r.section, cls: 'l name' }, { h: 'Cyclomatic', v: r => r.cyclomatic }, { h: 'Class lines', v: r => r.classLines }], 2],
              ['Riskiest classes', top.risk, [{ h: 'Class', v: r => r.name, f: (v, r) => nameCell(v, r, r.file), cls: 'l name' }, { h: 'Project', v: r => r.section, cls: 'l name' }, { h: 'Risk', v: r => isN(r.risk) ? Math.round(r.risk) : null, tip: 'reforge health score' }, { h: 'Lines', v: r => r.lines }], 2]].filter(t => t[1]?.length);
  $('tTop').innerHTML = T3.map((t, i) => `<div><h3>${t[0]}</h3><div class="tablewrap"><table id="t3${i}"></table></div></div>`).join('');
  T3.forEach((t, i) => tbl($(`t3${i}`), t[2], t[1], { sort: t[3] }));
}

// ---------- projects table
const COLSETS = { score: 'Score', size: 'Size', tests: 'Tests', cx: 'Complexity', surf: 'Surface' };
function drawTable() {
  if (!P || !pN) { $('table').hidden = true; return; }
  const li = pN - 1, j4 = back(P.dates, li, { n: 4 });
  const rows = projNames.filter(p => P.data[p][li]).map(p => ({ p, r: P.data[p][li], o: j4 == null ? null : P.data[p][j4] }));
  const c = (k, h, g, f, tip) => ({ h, v: x => x.r[PI[k]] ?? null, g, f, tip });
  const covC = x => { const i = li; return covOf(x.p, i); };
  const cols = [
    { h: 'Project', v: x => x.p, cls: 'l name' },
    c('scoreTotal', 'Score', 'score', fmt), c('scoreImplementation', 'Impl.', 'score', fmt, 'implementation score'), c('scoreSurface', 'Surface', 'score', fmt, 'surface score'),
    c('sectionSizeCharge', 'Section charge', 'score', fmt), c('classSizeCharge', 'Class charge', 'score', fmt),
    { h: 'Δ score, 4 snap.', v: x => x.o && isN(x.o[PI.scoreTotal]) && isN(x.r[PI.scoreTotal]) ? x.r[PI.scoreTotal] - x.o[PI.scoreTotal] : null, f: v => sgn(v), g: 'score', tip: j4 != null ? `since ${P.dates[j4]}` : 'needs 5 Roslyn snapshots' },
    c('locProd', 'Lines', 'size', fmt), c('files', 'Files', 'size', fmt), c('classes', 'Classes', 'size', fmt), c('interfaces', 'Interfaces', 'size', fmt), c('methods', 'Methods', 'size', fmt),
    { h: 'Largest class', v: x => x.r[PI.maxClassLoc] ?? null, f: (v, x) => `${fmt(v)}<span class="nm">${esc(x.r[PI.maxClassLocName] || '')}</span>`, t: x => x.r[PI.maxClassLocName] || '', g: 'size', cls: 'l' },
    c('testLoc', 'Test lines', 'tests', fmt), c('testFiles', 'Test files', 'tests', fmt), c('testMethods', 'Test methods', 'tests', fmt), c('testMethodsPerClass', 'Per class', 'tests', num, 'test methods per production class'),
    c('testTokenRatio', 'Token ratio', 'tests', v => isN(v) ? v.toFixed(2) : '–', 'reforge test ÷ production tokens (estimate)'),
    { h: 'Coverage', v: covC, f: pct, g: 'tests' },
    c('cyclomaticAvg', 'Cyclo. avg', 'cx', num), c('cyclomaticP95', 'p95', 'cx', num), c('cyclomaticMax', 'max', 'cx', num),
    c('cognitiveAvg', 'Cogn. avg', 'cx', num), c('cognitiveP95', 'p95', 'cx', num), c('cognitiveMax', 'max', 'cx', num),
    c('exportedTypes', 'Exp. types', 'surf', fmt), c('internalTypes', 'Int. types', 'surf', fmt), c('exportedReadMethods', 'Exp. read', 'surf', fmt), c('exportedWriteMethods', 'Exp. write', 'surf', fmt),
    c('internalReadMethods', 'Int. read', 'surf', fmt), c('internalWriteMethods', 'Int. write', 'surf', fmt),
    c('exportedTypesUnusedExternally', 'Unused types', 'surf', fmt, 'exported types no other project uses'), c('exportedMethodsUnusedExternally', 'Unused methods', 'surf', fmt, 'exported methods no other project uses'),
    c('exportedWriteMethodsUnusedExternally', 'Unused write', 'surf', fmt),
  ];
  const on = new Set(['score', 'size', 'tests']);
  const el = $('tAsm');
  const apply = () => { Object.keys(COLSETS).forEach(g => el.classList.toggle('hide-' + g, !on.has(g))); $('colsets').querySelectorAll('button').forEach(b => b.classList.toggle('on', on.has(b.dataset.g))); };
  $('colsets').innerHTML = '<span>Columns</span>' + Object.entries(COLSETS).map(([g, l]) => `<button data-g="${g}">${l}</button>`).join('') + '<button data-g="*">All</button>';
  $('colsets').querySelectorAll('button').forEach(b => b.onclick = () => { const g = b.dataset.g; if (g === '*') Object.keys(COLSETS).forEach(k => on.add(k)); else on.has(g) ? on.delete(g) : on.add(g); apply(); });
  let style = document.getElementById('cgStyle'); if (!style) { style = document.createElement('style'); style.id = 'cgStyle'; document.head.appendChild(style); }
  style.textContent = Object.keys(COLSETS).map(g => `#tAsm.hide-${g} .cg-${g}{display:none}`).join('');
  tbl(el, cols, rows, { sort: 1, groups: { '': '', ...COLSETS } });
  apply();
  $('tableSub').textContent = `${rows.length} projects at the latest Roslyn snapshot (${P.dates[li]}). Click a header to sort; toggle column sets above. Hover a largest-class figure for the class name.`;
  // bars
  const bySc = rows.filter(x => isN(x.r[PI.scoreTotal])).sort((a, b) => b.r[PI.scoreTotal] - a.r[PI.scoreTotal]).slice(0, 25);
  if (bySc.length) HB('cScoreBars', bySc.map(x => x.p), [bar('Implementation', S[0], bySc.map(x => x.r[PI.scoreImplementation])), bar('Surface', S[1], bySc.map(x => x.r[PI.scoreSurface]))], { stacked: true, f: fmt, x: 'score points',
    foot: i => `total ${fmt(bySc[i].r[PI.scoreTotal])}` });
  else $('wScoreBars').parentElement.hidden = true;
  const byR = rows.filter(x => isN(x.r[PI.testTokenRatio]) && x.r[PI.testTokenRatio] > 0).sort((a, b) => b.r[PI.testTokenRatio] - a.r[PI.testTokenRatio]).slice(0, 30);
  if (byR.length) HB('cRatioBars', byR.map(x => x.p), [bar('Test token ratio', S[2], byR.map(x => x.r[PI.testTokenRatio]))], { f: v => isN(v) ? v.toFixed(2) : '–', x: 'test ÷ production tokens',
    foot: i => `${fmt(byR[i].r[PI.testMethods])} test methods, ${fmt(byR[i].r[PI.testLoc])} test lines` });
  else $('wRatioBars').parentElement.hidden = true;
  const noTest = rows.filter(x => !(x.r[PI.testLoc] > 0)).length;
  $('tableSub').textContent += ` ${noTest} of ${rows.length} projects have no test lines.`;
}

// ---------- newer producer sections (rendered only when extras has the key)
const xs = (k) => X[k] && X[k].series ? Object.entries(X[k].series).sort(([a], [b]) => a < b ? -1 : 1).map(([date, v]) => ({ date, v })) : [];
function block(host, html) { const d = document.createElement('div'); d.innerHTML = html; $(host).appendChild(d); return d; }
let xid = 0;
const newCanvas = () => `x${xid++}`;
const genericRows = (rows) => { const keys = [...new Set(rows.flatMap(r => Object.keys(r)))].slice(0, 9); return keys.map((k, i) => ({ h: esc(k), v: r => r[k] ?? null, cls: i === 0 || typeof rows.find(r => r[k] != null)?.[k] === 'string' ? 'l name' : '', f: (v) => v == null ? '–' : typeof v === 'number' ? num(v) : nameCell(String(v).length > 60 ? shortFile(v) : v, null, v) })); };
const stackedMap = (rowsByDate, label, y, f = fmt, topN = 7, keep) => {
  const keys = [...new Set(rowsByDate.flatMap(r => Object.keys(r.v || {})))];
  const lastV = rowsByDate.at(-1)?.v || {};
  if (!keep) keys.sort((a, b) => (lastV[b] ?? 0) - (lastV[a] ?? 0));
  const topK = keys.slice(0, topN), rest = keys.slice(topN);
  const ds = topK.map((k, i) => line(k, S[i], pts(rowsByDate, r => r.v ? r.v[k] ?? 0 : null), true));
  if (rest.length) ds.push(line(`Other (${rest.length})`, OTHER, pts(rowsByDate, r => r.v ? rest.reduce((t, k) => t + (r.v[k] || 0), 0) : null), true));
  return ds;
};
const xCharts = [];   // [id, draw()] redrawn on range change
function xChart(host, title, sub, draw) { const id = newCanvas(); block(host, `<h3>${title}</h3>${sub ? `<p class="sub">${sub}</p>` : ''}<div class="chart"><canvas id="${id}"></canvas></div>`); xCharts.push(() => draw(id)); }
function xTable(host, title, sub, cols, rows, o) { const id = newCanvas(); block(host, `<h3>${title}</h3>${sub ? `<p class="sub">${sub}</p>` : ''}<div class="tablewrap tall"><table id="${id}"></table></div>`); tbl($(id), cols, rows, o); }

function renderExtras() {
  // .NET shape: references, packages, hygiene, test census
  if (X.references) {
    const s = xs('references');
    xChart('xDotnet', 'Project reference graph', 'Projects and ProjectReference edges at each snapshot (from csproj files, git only).', id =>
      T(id, 'line', [line('Projects in the graph', S[0], pts(s, r => r.v[0])), line('Reference edges', S[1], pts(s, r => r.v[1]))], { y: 'count', f: fmt,
        foot: d => { const r = s.find(x => x.date === d); return r && r.v[0] ? `density ${(r.v[1] / (r.v[0] * (r.v[0] - 1) || 1)).toFixed(3)}` : ''; } }));
    const deg = {}; for (const [a, b] of X.references.edges) { (deg[a] ??= { out: 0, in: 0 }).out++; (deg[b] ??= { out: 0, in: 0 }).in++; }
    xTable('xDotnet', `Who references whom, ${X.references.date}`, 'Fan-in: projects that reference this one. Fan-out: projects it references.',
      [{ h: 'Project', v: r => r.p, cls: 'l name' }, { h: 'Fan-in', v: r => r.in }, { h: 'Fan-out', v: r => r.out }],
      Object.entries(deg).map(([p, d]) => ({ p, ...d })), { sort: 1 });
  }
  if (X.packages) {
    const s = xs('packages');
    xChart('xDotnet', 'NuGet packages', 'Distinct package ids referenced, and ids referenced at more than one version.', id =>
      T(id, 'line', [line('Distinct packages', S[0], pts(s, r => r.v[0])), line('With several versions', S[7], pts(s, r => r.v[1]))], { y: 'packages', f: fmt,
        foot: d => { const r = s.find(x => x.date === d); return r && isN(r.v[2]) ? `${fmt(r.v[2])} package references` : ''; } }));
    const rows = Object.entries(X.packages.latest).map(([id, v]) => ({ id, nv: v.versions.length, versions: v.versions.join(', '), projects: v.projects }));
    xTable('xDotnet', `Packages at ${X.packages.date}`, 'Sorted by number of versions in use; several versions of one package is drift.',
      [{ h: 'Package', v: r => r.id, cls: 'l name' }, { h: 'Versions', v: r => r.nv }, { h: 'Projects', v: r => r.projects }, { h: 'Versions in use', v: r => r.versions, cls: 'l name' }], rows, { sort: 1 });
  }
  if (X.hygiene) {
    const s = xs('hygiene'), keys = X.hygiene.keys;
    const hk = (X.hygiene.boolKeys || keys).slice(0, 8);
    if (hk.length) xChart('xDotnet', 'Build hygiene', X.hygiene.shares
      ? 'Share of projects with each setting on, read statically from the project files and Directory.Build.props (no MSBuild evaluation). .NET analyzers count as on by default for SDK-style net5+ projects.'
      : 'Share of projects with each setting on (Nullable, TreatWarningsAsErrors, analyzers…).', id =>
      T(id, 'line', hk.map((k, i) => line(k.replace(/_/g, ' '), S[i], pts(s, r => r.v[k] && r.v[k][1] ? r.v[k][0] / r.v[k][1] : null))), { f: pct, y: 'share of projects', max: 1 }));
    const rows = Object.entries(X.hygiene.latest).map(([p, v]) => ({ p, ...v }));
    xTable('xDotnet', `Settings per project, ${X.hygiene.date}`, null, [{ h: 'Project', v: r => r.p, cls: 'l name' }, ...keys.map(k => ({ h: esc(k), v: r => r[k] ?? null, cls: 'l', f: v => v == null ? '–' : esc(String(v)) }))], rows, { sort: 0, dir: 1 });
  }
  if (X.testMethods) {
    const s = xs('testMethods');
    xChart('xDotnet', 'Test methods (static census)', 'Test attributes ([Fact], [Theory], [Test], [TestMethod]…) counted in the source, every snapshot.', id =>
      T(id, 'line', [line('Test methods', S[1], pts(s, r => r.v.value ?? (r.v.by ? Object.values(r.v.by).reduce((t, x) => t + (x || 0), 0) : null)))], { y: 'test methods', f: fmt }));
    const lb = s.at(-1)?.v.by;
    if (lb) xTable('xDotnet', 'Test methods per section, latest', null, [{ h: 'Section', v: r => r[0], cls: 'l name' }, { h: 'Test methods', v: r => r[1] }], Object.entries(lb), { sort: 1 });
  }
  if (X.testFrameworks) xChart('xDotnet', 'Test frameworks', 'Test projects per framework.', id => T(id, 'bar', stackedMap(xs('testFrameworks')).map(d => ({ ...bar(d.label, d.borderColor, d.data) })), { stacked: true, y: 'projects', f: fmt }));
  if (X.testAttributes) xChart('xDotnet', 'Test methods by attribute', 'The attribute that marks each test method ([Fact], [Theory], [Test], [TestMethod]…), counted in the source.', id =>
    T(id, 'line', stackedMap(xs('testAttributes')), { stacked: true, y: 'test methods', f: fmt }));
  if (X.app) {
    const s = xs('app'), L = { controllers: 'Controllers', api_controllers: 'API controllers', dbcontexts: 'DbContexts', dbsets: 'DbSets', migrations: 'EF migrations' };
    const keys = Object.keys(L).filter(k => s.some(r => r.v[k]));
    if (keys.length) xChart('xDotnet', 'Application shape', 'Controllers, DbContexts and DbSets counted by pattern in production code; EF migration files by path.', id =>
      T(id, 'line', keys.map((k, i) => line(L[k], S[i], pts(s, r => r.v[k] ?? null))), { y: 'count', f: fmt }));
  }
  if (X.analyzers) {
    const a = X.analyzers, rows = Object.entries(a.latest);
    xTable('xDotnet', `Analyzer packages, ${a.date}`, 'Roslyn analyzer packages referenced, and how many projects reference each.', [{ h: 'Package', v: r => r[0], cls: 'l name' }, { h: 'Projects', v: r => r[1] }], rows, { sort: 1 });
  }
  // activity: who, prs, bus factor, age, hotspots
  if (X.who) {
    const s = xs('who');
    xChart('xActivity', 'Who makes the commits', 'Share of commits per period by human, bot and AI-co-authored commits (author patterns and Co-Authored-By trailers).', id => {
      const keys = [...new Set(s.flatMap(r => Object.keys(r.v)))];
      T(id, 'line', keys.map((k, i) => line(k, S[i], pts(s, r => { const t = Object.values(r.v).reduce((a, b) => a + b, 0); return t ? (r.v[k] || 0) / t : null; }), true)), { stacked: true, f: pct, y: 'share of commits', max: 1,
        foot: d => { const r = s.find(x => x.date === d); return r ? Object.entries(r.v).map(([k, v]) => `${k}: ${num(v)}`).join(', ') : ''; } });
    });
  }
  if (X.prs) {
    const s = xs('prs'), k0 = ['merged', 'count', 'prs', 'opened'].find(k => s.some(r => isN(r.v[k]))) || Object.keys(s[0].v)[0];
    xChart('xActivity', 'Pull requests per week', `PRs (${esc(k0)}) per period, from merge commits and squash subjects with (#N), per week.`, id =>
      T(id, 'bar', [bar('PRs per week', S[0], pts(s, r => { const c = byDate[r.date]?.churn; return isN(r.v[k0]) && c?.days ? r.v[k0] * 7 / c.days : null; }))], { y: 'PRs per week',
        foot: d => { const r = s.find(x => x.date === d); return r ? Object.entries(r.v).map(([k, v]) => `${k}: ${num(v)}`).join(', ') : ''; } }));
  }
  if (X.busFactor) {
    const s = xs('busFactor');
    const wk = s.at(-1)?.v.weeks;
    if (s.some(r => isN(r.v.value))) xChart('xActivity', 'Bus factor', `Fewest authors who wrote half the changed lines over the trailing ${wk ? wk + ' weeks' : 'window'} (bots left out).`, id => T(id, 'line', [line('Bus factor', S[0], pts(s, r => r.v.value))], { y: 'authors', f: num,
      foot: d => { const v = s.find(x => x.date === d)?.v; return v && isN(v.authors) ? `${v.authors} authors; top author ${isN(v.topShare) ? pct(v.topShare) : '–'} of lines` : ''; } }));
    const lb = s.at(-1)?.v.by;
    if (lb) xTable('xActivity', `Bus factor per section, ${s.at(-1).date}`, 'Lowest first: knowledge concentrated in the fewest people.', [{ h: 'Section', v: r => r[0], cls: 'l name' }, { h: 'Bus factor', v: r => r[1] }], Object.entries(lb), { sort: 1, dir: 1 });
  }
  if (X.age) {
    const AL = { lt_3m: 'under 3 months', m3_12: '3–12 months', y1_3: '1–3 years', gt_3y: 'over 3 years' };
    const s = xs('age').map(r => ({ date: r.date, v: Object.fromEntries(Object.entries(r.v).filter(([k]) => !/^(lines|files)_|^sampled$|^seconds$/.test(k)).map(([k, v]) => [AL[k] || k, v])) }));
    xChart('xActivity', 'Code age', 'Production and test lines by when git blame says they last changed (files sampled within a time budget).', id => T(id, 'line', stackedMap(s, '', '', fmt, 12, true), { stacked: true, y: 'lines', f: fmt }));
  }
  if (X.hotspots) xTable('xActivity', `Hotspots, ${X.hotspots.date}`, `Files changed most${X.hotspots.weeks ? ` over the trailing ${X.hotspots.weeks} weeks` : ''} (lines added plus deleted, and commits): the first place to read in an unfamiliar app.`, genericRows(X.hotspots.rows), X.hotspots.rows, {});
  // structure: surface by rule, health, cycle suggestions
  if (X.surface) {
    const s = xs('surface').map(r => ({ date: r.date, v: r.v.byRule }));
    if (s.some(r => r.v)) {
      xChart('xStructure', 'Surface score by rule', 'reforge surface-score split by the rule that charged it; the largest seven, the rest fold into Other.', id => T(id, 'line', stackedMap(s.filter(r => r.v)), { stacked: true, rx: true, y: 'score points', f: fmt }));
      const ds = xs('surface'), lastV = ds.at(-1).v.byRule || {}, j = back(ds.map(r => r.date), ds.length - 1, { n: 4 }), old = j == null ? null : ds[j].v.byRule || {};
      const lv = ds.at(-1).v, deg = lv.degraded ? ` Degraded build: ${fmt(lv.compilationErrors)} compilation errors, ${fmt(lv.unresolved)} unresolved references, so some rules may undercount.` : '';
      xTable('xStructure', `Rules at ${ds.at(-1).date}`, (j == null ? '' : `Change since ${ds[j].date}.`) + deg || null, [{ h: 'Rule', v: r => r[0], cls: 'l name' }, { h: 'Score', v: r => r[1], f: fmt }, { h: 'Δ 4 snapshots', v: r => old ? r[1] - (old[r[0]] ?? 0) : null, f: v => sgn(v) }],
        Object.entries(lastV), { sort: 1 });
    }
  }
  if (X.health) {
    const h = X.health, s = xs('health');
    const sk = [...new Set(s.flatMap(r => Object.keys(r.v)))];
    // group scalars by unit: counts of types, per-type dependency averages, 0..1 ratios; anything else charts alone
    const grp = [['Types analysed', 'types', sk.filter(k => k === 'types'), fmt], ['Coupling', 'per type, average', sk.filter(k => /depend/.test(k)), v => isN(v) ? v.toFixed(1) : '–'],
      ['Instability and cohesion', '0 to 1', sk.filter(k => /instab|cohes|share/.test(k)), v => isN(v) ? v.toFixed(2) : '–']];
    const used = new Set(grp.flatMap(g => g[2]));
    for (const k of sk.filter(k => !used.has(k)).slice(0, 6)) grp.push([k, k, [k], num]);
    for (const [t, y, ks, f] of grp) if (ks.length) xChart('xStructure', `Health: ${esc(t)}`, null, id => T(id, 'line', ks.map((k, i) => line(k, S[i], pts(s, r => r.v[k]))), { y, f, rx: true }));
    for (const [k, m] of Object.entries(h.latest.maps || {})) {
      const id = newCanvas(), keys = Object.keys(m);
      block('xStructure', `<h3>Health: ${esc(k)}, ${h.date}</h3><div class="chart auto"><canvas id="${id}"></canvas></div>`);
      HB(id, keys, [bar(k, S[0], keys.map(x => m[x]))], { x: /^types/.test(k) ? 'types' : 'count' });
    }
    for (const [k, rows] of Object.entries(h.latest.tables || {})) xTable('xStructure', `Health: ${esc(k)}, ${h.date}`, null, genericRows(rows), rows, {});
  }
  if (X.cycleSccs) xTable('xStructure', `Largest dependency cycles, ${X.cycleSccs.date}`, 'Strongly connected file groups from reforge cycles: size in files and share of the codebase.', genericRows(X.cycleSccs.rows), X.cycleSccs.rows, {});
  if (X.cycles_suggest) xTable('xStructure', `Where to cut cycles, ${X.cycles_suggest.date}`, 'reforge cycles --suggest: the edges whose removal breaks the most file cycles.', genericRows(X.cycles_suggest.rows), X.cycles_suggest.rows, {});
  // coverage
  if (X.coverage) {
    $('coverage').hidden = false;
    const s = xs('coverage');
    const lc = s.at(-1).v, tp = lc.testProjects ? Object.entries(lc.testProjects).map(([k, n]) => `${n} ${k}`).join(', ') : '';
    $('covSub').textContent = `From coverage records (dotnet test under dotnet-coverage), ${s.length} snapshots, ${s[0].date} to ${s.at(-1).date}. Latest: ${lc.status || '–'}` +
      (tp ? `; test projects ${tp}` : '') + (lc.reason ? `; ${lc.reason}` : '') + '.';
    xChart('covGrid', 'Solution coverage', null, id => T(id, 'line', [line('Line', S[0], pts(s, r => r.v.solution?.line)), line('Branch', S[1], pts(s, r => r.v.solution?.branch))], { f: pct, y: 'covered', max: 1, from: s[0].date,
      foot: d => { const c = s.find(x => x.date === d)?.v.solution; return c ? `${fmt(c.linesCovered)} of ${fmt(c.linesTotal)} lines` : ''; } }));
    if (s.some(r => r.v.tests)) xChart('covGrid', 'Test results', null, id => T(id, 'bar', [bar('Passed', S[5], pts(s, r => r.v.tests?.passed)), bar('Failed', S[7], pts(s, r => r.v.tests?.failed)), bar('Skipped', OTHER, pts(s, r => r.v.tests?.skipped))], { stacked: true, y: 'tests', f: fmt, from: s[0].date,
      foot: d => { const t = s.find(x => x.date === d)?.v.tests; return t?.seconds ? `${secs(t.seconds)} test run` : ''; } }));
    const pc = P?.coverage || {}, lastC = X.coverage.date;
    const rows = Object.entries(pc).map(([p, byd]) => ({ p, c: byd[lastC] })).filter(r => r.c);
    if (rows.length) {
      rows.sort((a, b) => (b.c.line ?? -1) - (a.c.line ?? -1));
      const id = newCanvas(); block('covGrid', `<h3>Line coverage by project, ${lastC}</h3><div class="chart auto"><canvas id="${id}"></canvas></div>`);
      HB(id, rows.map(r => r.p), [bar('Line coverage', S[0], rows.map(r => r.c.line))], { f: pct, x: 'covered', foot: i => `${fmt(rows[i].c.linesCovered)} of ${fmt(rows[i].c.linesTotal)} lines` });
    }
  } else if (rok.some(r => isN(r.roslyn.coverage))) {
    $('coverage').hidden = false;
    $('covSub').textContent = 'From the Roslyn producer\'s optional tests step.';
    xChart('covGrid', 'Line coverage', null, id => T(id, 'line', [line('Covered', S[0], pts(rok, r => r.roslyn.coverage))], { f: pct, y: 'covered', max: 1, rx: true }));
    xChart('covGrid', 'Test results', null, id => T(id, 'bar', [bar('Passed', S[5], pts(rok, r => r.roslyn.tests?.passed)), bar('Failed', S[7], pts(rok, r => r.roslyn.tests?.failed)), bar('Skipped', OTHER, pts(rok, r => r.roslyn.tests?.skipped))], { stacked: true, y: 'tests', f: fmt, rx: true }));
  }
}

// ---------- diagnostics
function drawCost() {
  const rs = series.filter(r => r.roslyn && Object.keys(r.roslyn.seconds || {}).length);
  if (!rs.length) { $('cCost').parentElement.parentElement.hidden = true; return; }
  const steps = [...new Set(rs.flatMap(r => Object.keys(r.roslyn.seconds)))];
  const order = ['restore', 'nuget_restore', 'build', 'tests', 'snapshot', 'assembly', 'health'];
  steps.sort((a, b) => ((order.indexOf(a) + 1) || 99) - ((order.indexOf(b) + 1) || 99));
  T('cCost', 'bar', steps.map((k, i) => bar(k, S[i % 8], pts(rs, r => r.roslyn.seconds[k] ?? null))), { stacked: true, rx: true, f: v => isN(v) ? Math.round(v) + ' s' : '–', y: 'seconds',
    foot: d => { const r = byDate[d]?.roslyn; return r ? `total ${secs(Object.values(r.seconds || {}).reduce((a, b) => a + b, 0))}${r.reusedFrom ? ', reused from ' + r.reusedFrom : ''}` : ''; } });
}
{
  const rows = (meta.refs || []).map(r => ({ k: 'ref', what: r.ref, from: r.from, to: r.to, n: r.snapshots }))
    .concat((meta.events || []).filter(e => e.kind !== 'ref').map(e => ({ k: e.kind, what: e.label, from: e.date, to: null, n: null })));
  tbl($('tRefs'), [{ h: 'Kind', v: r => r.k, cls: 'l' }, { h: 'Ref or event', v: r => r.what, cls: 'l name' }, { h: 'From', v: r => r.from, cls: 'l' }, { h: 'To', v: r => r.to, cls: 'l' }, { h: 'Snapshots', v: r => r.n }], rows, { sort: 2, dir: 1 });
  const snaps = [...series].reverse();
  tbl($('tSnaps'), [{ h: 'Date', v: r => r.date, cls: 'l' }, { h: 'Commit', v: r => r.commit, f: v => `<code>${esc(v)}</code>`, cls: 'l' }, { h: 'Ref', v: r => r.ref, cls: 'l name' },
    { h: 'Projects', v: r => r.projects }, { h: 'Code lines', v: r => r.kinds.code.lines, f: fmt }, { h: 'Test lines', v: r => r.kinds.test.lines, f: fmt },
    { h: 'Tokens missing', v: r => r.tokensMissing || null, f: fmt },
    { h: 'Roslyn', v: r => r.roslyn?.status ?? null, cls: 'l', t: r => r.roslyn?.error || r.roslyn?.assemblyError || '' }, { h: 'Solution', v: r => r.roslyn?.solution ?? null, cls: 'l name' },
    { h: 'Seen', v: r => r.roslyn?.seen ?? null, f: pct }, { h: 'Load failures', v: r => r.roslyn?.loadFailures ?? null }, { h: 'Restored', v: r => r.roslyn ? (r.roslyn.restored == null ? null : r.roslyn.restored ? 'yes' : 'no') : null, cls: 'l' },
    { h: 'reforge', v: r => r.roslyn?.reforge ?? null, cls: 'l' }, { h: 'Run time', v: r => r.roslyn ? Object.values(r.roslyn.seconds || {}).reduce((a, b) => a + b, 0) || null : null, f: secs }], snaps, {});
}

// ---------- TOC, controls, draw
$('toc').innerHTML = [...document.querySelectorAll('main > section')].filter(s => !s.hidden).map(s => `<a href="#${s.id}">${esc(s.querySelector('h2').textContent.replace(/\s*\(.*\)$/, ''))}</a>`).join('');
function drawAll() {
  palette();
  Chart.defaults.color = TXT2; Chart.defaults.borderColor = GRID;
  drawSize(); drawGrowth(); drawRoslyn(); drawProject(); drawCost();
  xCharts.forEach(f => f());
  document.querySelectorAll('[data-range]').forEach(b => b.classList.toggle('on', b.dataset.range === range));
}
document.querySelectorAll('[data-measure]').forEach(b => b.onclick = () => { measure = b.dataset.measure; drawSize(); });
document.querySelectorAll('[data-range]').forEach(b => b.onclick = () => { range = b.dataset.range; drawAll(); });
drawLook(); drawTable(); renderExtras();
$('toc').innerHTML = [...document.querySelectorAll('main > section')].filter(s => !s.hidden).map(s => `<a href="#${s.id}">${esc(s.querySelector('h2').textContent.replace(/\s*\(.*\)$/, ''))}</a>`).join('');
drawAll();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { drawAll(); drawTable(); });
$('foot').textContent = `Tokens: ${meta.tokensModel || 'not counted'} count_tokens, exact, cached per file version. Lines and comments: cloc. Structure: reforge (Roslyn)${top?.reforge ? ' ' + top.reforge : ''}. Built from ${meta.snapshots} snapshots.`;
