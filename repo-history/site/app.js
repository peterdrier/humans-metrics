// Repo history page. Reads data/{meta,series,sections,top}.json written by rh/site.py.
const get = n => fetch(`data/${n}.json`).then(r => r.json());
const [meta, series, sections, top] = await Promise.all(['meta', 'series', 'sections', 'top'].map(get));
const css = n => getComputedStyle(document.body).getPropertyValue(n).trim();
const S = [1, 2, 3, 4, 5, 6, 7, 8].map(i => css(`--s${i}`));
const OTHER = css('--muted');
const fmt = n => n == null ? '–' : Math.abs(n) >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : Math.abs(n) >= 1e4 ? Math.round(n / 1e3) + 'k' : Math.round(n).toLocaleString();
const pct = x => x == null ? '–' : (100 * x).toFixed(1) + '%';
const ts = d => Date.parse(d + 'T00:00:00Z');
const day = v => new Date(v).toISOString().slice(0, 10);
const $ = id => document.getElementById(id);
let measure = series.at(-1).tokensMissing === 0 && series.some(r => r.kinds.code.tokens) ? 'tokens' : 'lines';

Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.color = css('--text-secondary');
Chart.defaults.borderColor = css('--grid');
Chart.defaults.animation = false;

const charts = {};
function chart(id, type, datasets, opts = {}) {
  charts[id]?.destroy();
  const stacked = !!opts.stacked;
  charts[id] = new Chart($(id), {
    type,
    data: { datasets },
    options: {
      maintainAspectRatio: false, parsing: false, normalized: true,
      interaction: { mode: 'nearest', axis: 'x', intersect: false },
      plugins: {
        legend: { display: datasets.length > 1, position: 'bottom', labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true, pointStyle: 'rectRounded' } },
        tooltip: { mode: 'index', axis: 'x', intersect: false, itemSort: (a, b) => b.datasetIndex - a.datasetIndex,
          callbacks: { title: it => day(it[0].parsed.x), label: c => `${c.dataset.label}: ${opts.pct ? pct(c.parsed.y) : fmt(c.parsed.y)}`,
            footer: opts.footer } },
      },
      scales: {
        x: { type: 'linear', min: ts(series[0].date) - 4e8, max: ts(series.at(-1).date) + 4e8, grid: { display: false },
             ticks: { maxTicksLimit: 10, callback: v => day(v).slice(0, 7) } },
        y: { stacked, beginAtZero: true, ticks: { maxTicksLimit: 6, callback: v => opts.pct ? (100 * v).toFixed(0) + '%' : fmt(v) } },
      },
      elements: { point: { radius: 0, hitRadius: 8, hoverRadius: 4 }, line: { borderWidth: 2, tension: 0 } },
    },
  });
}
const line = (label, color, pts, fill) => ({ label, data: pts, borderColor: color, backgroundColor: color + (fill ? 'cc' : ''), fill: fill ? (fill === true ? 'stack' : fill) : false, borderWidth: fill ? 1 : 2, stepped: false });
const bar = (label, color, pts) => ({ label, data: pts, backgroundColor: color, borderRadius: 2, barPercentage: 0.9, categoryPercentage: 1, maxBarThickness: 14 });

// ---------- header
document.title = `${meta.name} history`;
$('title').textContent = meta.name;
$('eyebrow').textContent = `Repo history · ${meta.from} to ${meta.to} · ${meta.snapshots} snapshots`;
$('lede').textContent = `Weekly snapshots for the last year, monthly before that; each is the last commit on or before the date (UTC). Latest commit ${meta.commit}.`;
const L = series.at(-1), K = L.kinds;
const tiles = measure === 'tokens' ? [
  [fmt(K.code.tokens + K.test.tokens + K.docs.tokens + K.other.tokens), 'tokens, all counted kinds'],
  [fmt(K.code.tokens), 'production code tokens'],
  [K.code.tokens ? (K.test.tokens / K.code.tokens).toFixed(2) : '–', 'test to code, tokens'],
] : [
  [fmt(K.code.lines + K.test.lines + K.docs.lines + K.other.lines), 'lines, all non-generated text'],
  [fmt(K.code.lines), 'production code lines'],
  [K.code.lines ? (K.test.lines / K.code.lines).toFixed(2) : '–', 'test to code, lines'],
];
tiles.push([pct(K.code.comment / ((K.code.comment + K.code.code) || 1)), 'comment share of code'],
  [`${L.projects}`, `projects · ${Object.entries(L.families).map(([k, v]) => `${k} ${v}`).join(', ') || 'none'}`]);
$('tiles').innerHTML = tiles.map(([b, s]) => `<div class="tile"><b>${b}</b><span>${s}</span></div>`).join('');
const R = meta.roslyn;
$('roslynNote').innerHTML = !meta.roslynTried ? 'Roslyn metrics were not collected for this repo.'
  : !R ? 'Roslyn could not load any snapshot that was tried.'
  : `Roslyn metrics run from <b>${R.from}</b> to ${R.to} (${R.snapshots} snapshots).` + (R.stoppedAt
    ? ` The ${R.stoppedAt} snapshot failed: ${esc(R.stopReason).slice(0, 220)}. At that point the repo had ${R.stopDotnet.projects} projects, ${R.stopDotnet.legacy} of them pre-SDK style.`
    : R.untriedBefore ? ' Older snapshots have not been scored yet (the run used --from).' : '');
function esc(s) { return String(s ?? '').replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]); }
const hint = [];
if (meta.tokensMissing) hint.push(`${fmt(meta.tokensMissing)} files at the latest snapshot have no token count yet (no API key on the run); token totals leave them out`);
if (meta.tokensTooBig) hint.push(`${fmt(meta.tokensTooBig)} files over the size limit are not token-counted`);
$('measureHint').textContent = hint.join('. ') + (hint.length ? '. Token figures are never estimated.' : '');

// ---------- size by kind and sections, redrawn when the measure changes
const KINDS = [['code', 'Production code', S[0]], ['test', 'Tests', S[1]], ['docs', 'Docs', S[2]], ['other', 'Config, data, markup', S[3]], ['generated', 'Generated', OTHER]];
function drawSize() {
  const m = measure, kinds = m === 'tokens' ? KINDS.slice(0, 4) : KINDS;
  chart('cKinds', 'line', kinds.map(([k, label, c]) => line(label, c, series.map(r => ({ x: ts(r.date), y: r.kinds[k][m] })), true)), { stacked: true });
  const idx = m === 'tokens' ? [0, 1] : [2, 3];
  const val = (s, d) => { const v = sections[s][d]; return v ? v[idx[0]] + v[idx[1]] : 0; };
  const last = series.at(-1).date;
  const names = Object.keys(sections).sort((a, b) => val(b, last) - val(a, last));
  const topN = names.slice(0, 7), rest = names.slice(7);
  const ds = topN.map((s, i) => line(s, S[i], series.map(r => ({ x: ts(r.date), y: val(s, r.date) })), true));
  if (rest.length) ds.push(line(`Other (${rest.length})`, OTHER, series.map(r => ({ x: ts(r.date), y: rest.reduce((t, s) => t + val(s, r.date), 0) })), true));
  chart('cSections', 'line', ds, { stacked: true });
  document.querySelectorAll('[data-measure]').forEach(b => b.classList.toggle('on', b.dataset.measure === m));
}
document.querySelectorAll('[data-measure]').forEach(b => b.onclick = () => { measure = b.dataset.measure; drawSize(); });
drawSize();

chart('cComment', 'line', [line('Comment share', S[0], series.filter(r => r.cloc).map(r => ({ x: ts(r.date), y: r.kinds.code.comment / ((r.kinds.code.comment + r.kinds.code.code) || 1) })))], { pct: true });

// ---------- frameworks: families ordered oldest first, fixed colours per family
const famOrder = f => f === '.NET Framework' ? 0 : f === '.NET Standard' ? 1 : f.startsWith('.NET Core') ? 2 + parseFloat(f.slice(10)) / 10 : f.startsWith('.NET ') ? 10 + parseInt(f.slice(5)) : 99;
const fams = [...new Set(series.flatMap(r => Object.keys(r.families)))].sort((a, b) => famOrder(a) - famOrder(b));
const shown = fams.length > 8 ? [...fams.slice(0, 7)] : fams;
const famDs = shown.map((f, i) => bar(f, S[i], series.map(r => ({ x: ts(r.date), y: r.families[f] || 0 }))));
if (fams.length > 8) famDs.push(bar('Other', OTHER, series.map(r => ({ x: ts(r.date), y: fams.slice(7).reduce((t, f) => t + (r.families[f] || 0), 0) }))));
chart('cFrameworks', 'bar', famDs, { stacked: true, footer: it => { const r = series.find(s => ts(s.date) === it[0].parsed.x); return r ? `${r.sdkStyle} SDK-style, ${r.legacy} pre-SDK` : ''; } });

// ---------- churn, normalised to a week
const wk = (r, k) => r.churn && r.churn.days ? r.churn[k] * 7 / r.churn.days : null;
const ch = series.filter(r => r.churn && r.churn.days);
chart('cChurn', 'line', [line('Added', S[5], ch.map(r => ({ x: ts(r.date), y: wk(r, 'added') }))), line('Deleted', S[7], ch.map(r => ({ x: ts(r.date), y: wk(r, 'deleted') })))]);
chart('cCommits', 'bar', [bar('Commits per week', S[0], ch.map(r => ({ x: ts(r.date), y: wk(r, 'commits') })))]);
chart('cAuthors', 'bar', [bar('Authors', S[2], ch.map(r => ({ x: ts(r.date), y: r.churn.authors })))], { footer: it => { const r = ch.find(s => ts(s.date) === it[0].parsed.x); return r ? `over ${r.churn.days} days` : ''; } });

// ---------- Roslyn
const rs = series.filter(r => r.roslyn);
if (!rs.length) { $('roslynSec').hidden = true; }
else {
  const stat = { ok: [css('--good'), 'ok'], partial: [css('--warning'), 'partial'], failed: [css('--critical'), 'failed'], 'no-solution': [css('--critical'), 'no solution'] };
  chart('cSeen', 'bar', Object.entries(stat).filter(([k]) => rs.some(r => r.roslyn.status === k)).map(([k, [c, label]]) =>
    bar(label, c, rs.filter(r => r.roslyn.status === k).map(r => ({ x: ts(r.date), y: k === 'ok' || k === 'partial' ? Math.min(r.roslyn.seen ?? 1, 1.2) : 0.02 })))),
    { pct: true, stacked: true });
  const ok = rs.filter(r => r.roslyn.status === 'ok' || r.roslyn.status === 'partial');
  const M = [
    ['Reach per file (files it transitively depends on)', [['avgReach', 'Average'], ['p95Reach', '95th percentile']]],
    ['Largest reach', [['maxReach', 'Max reach']]],
    ['File dependency cycles', [['cycleCount', 'Cycles']]],
    ['Cyclomatic complexity per method', [['avgCyclomatic', 'Average'], ['p95Cyclomatic', '95th percentile']]],
    ['Class size, lines', [['avgClassLoc', 'Average'], ['p95ClassLoc', '95th percentile']]],
    ['Core: files in the largest cycle, share', [['coreSizePct', 'Core size']], true],
    ['Classes and interfaces', [['classes', 'Classes'], ['interfaces', 'Interfaces']]],
    ['Test coverage (lines)', [['coverage', 'Covered']], true],
  ].filter(([, ks]) => ok.some(r => r.roslyn[ks[0][0]] != null));
  $('roslynGrid').innerHTML = M.map((m, i) => `<div><h3>${m[0]}</h3><div class="chart"><canvas id="rg${i}"></canvas></div></div>`).join('');
  M.forEach(([, ks, isPct], i) => chart(`rg${i}`, 'line', ks.map(([k, label], j) => line(label, S[j], ok.map(r => ({ x: ts(r.date), y: r.roslyn[k] })))), { pct: isPct }));
}

// ---------- tables
function table(el, cols, rows) {
  let sortBy = null, dir = -1;
  const draw = () => {
    const rs = sortBy == null ? rows : [...rows].sort((a, b) => dir * ((a[sortBy] ?? -1) > (b[sortBy] ?? -1) ? 1 : -1));
    el.innerHTML = `<thead><tr>${cols.map((c, i) => `<th data-i="${i}">${c[0]}</th>`).join('')}</tr></thead><tbody>` +
      rs.map(r => `<tr>${cols.map((c, i) => `<td title="${esc(r[i])}">${c[1] ? c[1](r[i]) : esc(r[i])}</td>`).join('')}</tr>`).join('') + '</tbody>';
    el.querySelectorAll('th').forEach(th => th.onclick = () => { const i = +th.dataset.i; dir = sortBy === i ? -dir : -1; sortBy = i; draw(); });
  };
  draw();
}
const lastD = series.at(-1).date;
const recent = series.slice(-13).map(r => r.date);   // last ~12 weeks of churn
const secRows = Object.entries(sections).filter(([, v]) => v[lastD]).map(([s, v]) => {
  const x = v[lastD];
  const churn = recent.reduce((t, d) => t + ((v[d] || [])[6] || 0), 0), commits = recent.reduce((t, d) => t + ((v[d] || [])[7] || 0), 0);
  return [s, x[0], x[1], x[2], x[3], x[4] + x[5] ? x[4] / (x[4] + x[5]) : null, churn, commits];
}).sort((a, b) => (b[1] + b[2]) - (a[1] + a[2]) || (b[3] + b[4]) - (a[3] + a[4]));
table($('tSections'), [['Section'], ['Code tokens', fmt], ['Test tokens', fmt], ['Code lines', fmt], ['Test lines', fmt], ['Comment share', pct], ['Lines churned, 12 snapshots', fmt], ['Commits, 12 snapshots', fmt]], secRows);

if (!top) { $('topSec').hidden = true; $('asmSec').hidden = true; }
else {
  $('topSub').textContent = `Snapshot ${top.date}, reforge ${top.reforge}. Generated code left out.`;
  const t3 = [['Largest classes', top.classes, r => [r.name, r.section, r.lines], ['Class', 'Section', 'Lines']],
              ['Most complex methods', top.methods, r => [r.name, r.section, r.cyclomatic], ['Method', 'Section', 'Cyclomatic']],
              ['Riskiest classes', top.risk, r => [r.name, r.section, Math.round(r.risk)], ['Class', 'Section', 'Risk']]];
  $('tTop').innerHTML = t3.filter(t => t[1]).map((t, i) => `<div><h3>${t[0]}</h3><table id="t3${i}"></table></div>`).join('');
  t3.filter(t => t[1]).forEach((t, i) => table($(`t3${i}`), t[3].map((h, j) => [h, j === 2 ? fmt : null]), t[1].map(t[2])));
  if (top.assemblies?.length) table($('tAsm'), [['Project'], ['Prod lines', fmt], ['Test lines', fmt], ['Classes', fmt], ['Interfaces', fmt], ['Methods', fmt], ['Cognitive avg', v => v == null ? '–' : v.toFixed(1)], ['Largest class', fmt], ['Exported types', fmt], ['Coverage', v => v == null ? '–' : v.toFixed(0) + '%']],
    top.assemblies.map(a => [a.section, a.locProd, a.locTest, a.classes, a.interfaces, a.methods, a.cognitiveAvg, a.maxClassLoc, a.exportedTypes, a.coveragePercent]));
  else $('asmSec').hidden = true;
}
$('foot').textContent = `Tokens: ${meta.tokensModel || 'not counted'} count_tokens, cached per file version. Lines and comments: cloc. Structure: reforge (Roslyn). Built from ${meta.snapshots} snapshots.`;
