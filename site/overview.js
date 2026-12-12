// The overview uses just one small JSON file. Load Chart.js and the historical data on demand.
const byId = id => document.getElementById(id);
const esc = value => String(value).replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
const num = (n, digits=0) => n == null ? '—' : n.toLocaleString('en-US', {maximumFractionDigits:digits});
const signed = (n, digits=0) => (n > 0 ? '+' : '') + num(n, digits);
const rate = (n, d) => d ? (100*n/d).toFixed(1)+'%' : '—';
const change = (a, b) => b ? signed(100*(a/b-1), 1)+'%' : '—';
const day = d => d ? new Date(d+'T00:00:00Z').toLocaleDateString('en-US', {month:'short', day:'numeric', timeZone:'UTC'}) : '—';
const dates = (a,b) => day(a)+' – '+day(b);
const hours = h => h == null ? '—' : h < 1 ? num(h*60)+' min' : num(h,1)+' h';
const misses = row => row.measured - row.covered;
const density = point => 1000 * point.score / point.loc;
const labels = {peter:'Peter', automation:'Automation', other:'Others'};
const link = name => `<a href="#assembly=${encodeURIComponent(name)}">${esc(name)}</a>`;
const placeholder = text => `<p class="empty">${esc(text)}</p>`;
let data, period = '7', grouping = 'sections', expanded = false;

function card(label, value, note, end, href) {
  return `<a class="reading" href="#${href}">
    <span>${label}</span><strong>${value}</strong><span>${note}</span>
    <small>${end ? 'Through '+day(end) : 'No sample'}</small></a>`;
}

function heading(title, subtitle, more='') {
  return `<div class="box-title"><div><h3>${title}</h3><div class="caption">${subtitle}</div></div>${more}</div>`;
}

function chart(points) {
  const values = points.map(density);
  const lo = Math.floor(Math.min(...values)), hi = Math.max(lo+1, Math.ceil(Math.max(...values)));
  const start = Date.parse(points[0].date), span = Date.parse(points.at(-1).date) - start;
  const x = p => 36 + (Date.parse(p.date)-start)/span*348;
  const y = v => 99 - 85*(v-lo)/(hi-lo);
  const path = points.map((p,i) => `${x(p)},${y(values[i])}`).join(' ');
  return `<svg class="density" viewBox="0 0 395 126" role="img" aria-label="Score per thousand lines from ${num(values[0],1)} to ${num(values.at(-1),1)}">
    ${[hi, (hi+lo)/2, lo].map(v=>`<path class="gridline" d="M36 ${y(v)} H384"/><text y="${y(v)+4}">${num(v,1)}</text>`).join('')}
    <polygon points="36,99 ${path} 384,99" fill="currentColor" opacity=".09"/>
    <polyline points="${path}" stroke="currentColor" fill="none" stroke-width="2.4" stroke-linejoin="round"/>
    ${points.map((p,i)=>`<circle cx="${x(p)}" cy="${y(values[i])}" r="${i===0||i===points.length-1 ? 4 : 2.4}"><title>${p.date} · ${num(values[i],1)} per 1,000 lines</title></circle>`).join('')}
    <text x="36" y="121">${day(points[0].date)}</text>
    <text x="384" y="121" text-anchor="end">${day(points.at(-1).date)}</text></svg>`;
}

function scoreBox({points, moves, rules}) {
  const first = points[0], last = points.at(-1);
  const title = heading('Score per 1,000 production lines', `Reforge ${esc(data.version || '—')} · ${esc(data.config || '—')} · ${esc(data.tokens || 'unknown')} tokens`);
  if (points.length < 2) return title + placeholder('Waiting for two comparable scores in this window.');
  const drivers = moves;
  const split = [['Surface','surf'],['Implementation','impl']].filter(([,k])=>first[k]!=null && last[k]!=null);
  return title + chart(points) +
    `<p class="explain">Total score <b>${change(last.score, first.score)}</b> · Production lines <b>${change(last.loc, first.loc)}</b></p>
    <div class="score-split">${split.map(([label,key])=>`<span>${label} <b>${signed(last[key]-first[key])}</b></span>`).join('')}</div>
    ${drivers.length ? `<p class="caption">Largest section changes in points</p>
    <div class="drivers">${drivers.map(m=>`<span>${link(m.section)} <b>${signed(m.delta)}</b></span>`).join('')}</div>` : ''}
    ${rules.length ? `<details><summary>Leading rule changes</summary>${rules.map(r=>`<div class="pair"><span>${esc(r.name.replace(/([A-Z])/g,' $1').toLowerCase())}</span><b>${signed(r.delta)}</b></div>`).join('')}</details>` : ''}`;
}

function fileLink(row) {
  const name = esc(row.path.split('/').pop());
  const path = row.path.split('/').map(encodeURIComponent).join('/');
  if (!data.repo) return name;
  return `<a target="_blank" rel="noopener" title="${esc(row.path)}" href="https://github.com/${esc(data.repo)}/blob/${data.changes.commit}/${path}#L${row.line}">${name} · L${row.line} ↗</a>`;
}

function changeBox(row) {
  if (!row || row.reason) return heading('Where tests miss changes', 'Changed C# and Razor lines') +
    placeholder(row?.reason || 'No change report for the latest verified coverage snapshot.');
  const controls = `<div class="seg" role="group" aria-label="Group changes">
    ${[['sections','Sections'],['top','Files']].map(([key,title])=>`<button data-group="${key}" aria-pressed="${key===grouping}">${title}</button>`).join('')}</div>`;
  const title = heading('Where tests miss changes', `${dates(row.baseDate,data.changes.date)} · ${num(misses(row))} missed lines`, controls);
  const rows = [...row[grouping]].sort((a,b)=>misses(b)-misses(a) || b.measured-a.measured);
  const peak = Math.max(...rows.map(misses),1);
  const shown = expanded ? rows : rows.slice(0,5);
  const kinds = Object.entries(row.byKind || {});
  return title + `<div class="kind-split">${kinds.map(([key,v])=>`<span>${esc(key)} <b>${rate(v.covered,v.measured)}</b> covered</span>`).join('')}</div>
    ${rows.length ? `<table class="ranking"><thead><tr><th>${grouping==='sections'?'Section':'Top 10 files'}</th><th>Missed</th><th>Measured</th><th>Covered</th></tr></thead>
    <tbody>${shown.map(r=>`<tr><td>${grouping==='sections'? link(r.section) : fileLink(r)+`<small>${esc(r.section)}</small>`}</td>
    <td><span class="rank-bar"><i style="width:${100*misses(r)/peak}%"></i></span>${r.measured?num(misses(r)):'—'}</td>
    <td>${num(r.measured)}</td><td>${rate(r.covered,r.measured)}</td></tr>`).join('')}</tbody></table>` : placeholder('No measured misses for this selection.')}
    ${rows.length>5 ? `<button type="button" class="plain" id="more-rows">${expanded?'Show top five':'Show all '+rows.length}</button>` : ''}
    <div class="caption">Unit tests hit ${num(row.covered)} of ${num(row.measured)} measured additions and replacements. ${num(row.added-row.measured)} lines were outside the denominator, including changes in ${num(row.unmatchedFiles)} files without a matching report.${grouping==='top'?' Links open the first missed line.':''}</div>`;
}

const outcomes = [
  ['success','Passed','var(--teal)'], ['failure','Failed','var(--bad)'],
  ['startup_failure','Startup failure','var(--rust)'], ['cancelled','Cancelled','var(--s7)'],
  ['skipped','Skipped','var(--quiet)'], ['other','Other','var(--fg-2)']
];

function ciBox(ci) {
  if (!ci) return heading('CI outcomes','GitHub Actions') + placeholder('No completed run data available.');
  const counts = {...ci.counts};
  counts.other = ci.runs - outcomes.slice(0,-1).reduce((sum,[key])=>sum+(counts[key]||0),0);
  const items = outcomes.filter(([key])=>counts[key] || key!=='other');
  const end = `${dates(ci.start,ci.end)} · ${num(ci.runs)} completed runs${ci.days<Number(period)?' · '+ci.days+' recorded days':''}`;
  return heading('CI outcomes',end, '<a href="#ci">History →</a>') +
    `<div class="distribution" aria-hidden="true">${items.map(([k,,color])=>`<i style="flex:${counts[k]||0};background:${color}"></i>`).join('')}</div>
    ${items.map(([k,label,color])=>`<div class="pair"><span><i class="swatch" style="background:${color}"></i>${label}</span><b>${num(counts[k]||0)} <small>${rate(counts[k]||0,ci.runs)}</small></b></div>`).join('')}
    <div class="job-list">${ci.jobs.map(job=>`<div class="pair"><span>${esc(job.name)}</span><span>${job.runs? num(job.failed)+' failed of '+num(job.runs) : 'No runs'} · ${job.passed?'last pass '+day(job.passed):'no recorded pass'}</span></div>`).join('')}</div>
    ${counts.startup_failure ? `<details><summary>Startup failures by workflow</summary>
    ${ci.startupByWorkflow.map(([name,n])=>`<div class="pair"><span>${esc(name)}</span><b>${num(n)}</b></div>`).join('')}
    ${ci.unattributed ? `<div class="caption">Older records have no workflow attribution for ${num(ci.unattributed)} startup failures.</div>` : ''}</details>` : ''}`;
}

function flowBox(prs) {
  if (!prs) return heading('Pull request flow', 'GitHub merges') + placeholder('No cached PR review history.');
  return heading('Pull request flow',`${dates(prs.start,prs.end)} · complete UTC days`,'<a href="#flow">History →</a>') +
    `<table class="ranking"><thead><tr><th>Lane</th><th>Merged</th><th>Median</th><th>p90</th></tr></thead><tbody>
    ${[...Object.entries(prs.lanes),['All',prs]].map(([k,row])=>`<tr><td>${esc(labels[k]||k)}</td><td>${num(row.merged)}</td><td>${hours(row.median)}</td><td>${hours(row.p90)}</td></tr>`).join('')}</tbody></table>
    <p class="explain"><b>${num(prs.reviewed)} of ${num(prs.merged)}</b> merged PRs had a review submitted by another person before merge. <b>${num(prs.approved)}</b> had an approval.</p>
    <p class="caption">Opened to merged, including draft time. Reviews exclude authors, bots and ordinary comments. The latest partial day is omitted.</p>`;
}

function survivalBox(window) {
  const row = window.survival;
  const title = heading('Code survival', row?.fromDate
    ? `Lines added ${dates(row.fromDate,window.baseDate)} · checked ${window.ageDays} days later on ${day(data.evolution.date)}`
    : 'Follow one week of production changes', '<a href="#c-survival">History →</a>');
  if (!row?.added) return title + placeholder(window.reason || row?.reason || 'No production lines added in this period.');
  return title + `<div class="pair"><b>${rate(row.survived,row.added)} unchanged</b><span>${num(row.survived)} of ${num(row.added)} lines</span></div>
    <div class="track"><i style="width:${100*row.survived/row.added}%"></i></div>
    <table class="ranking"><thead><tr><th>Section</th><th>Added</th><th>Reworked</th><th>Kept</th></tr></thead>
    <tbody>${row.sections.map(r=>`<tr><td>${link(r.section)}</td><td>${num(r.added)}</td><td>${num(r.added-r.survived)}</td><td>${rate(r.survived,r.added)}</td></tr>`).join('')}</tbody></table>
    <p class="caption">Sections with the most changed or removed lines. Reformatting and moving code between files can count as rework. Each window follows a different week of additions.</p>`;
}

function couplingBox(window) {
  const row = window.coupling;
  const title = heading('Hidden coupling', window.baseDate
    ? `${dates(window.baseDate,data.evolution.date)} · ${num(row?.commits)} qualifying commits`
    : 'Sections edited in the same commit', '<a href="#d-pairs">History →</a>');
  if (!row || row.reason) return title + placeholder(window.reason || row.reason);
  const examples = shas => !data.repo ? '' : `<small>${shas.map(sha=>
    `<a target="_blank" rel="noopener" href="https://github.com/${esc(data.repo)}/commit/${esc(sha)}">${esc(sha.slice(0,7))}</a>`).join(' · ')}</small>`;
  const other = data.evolution.windows['28']?.coupling?.pairCount;
  const table = row.pairCount ? `<table class="ranking"><thead><tr><th>Pair and sample commits</th><th>Both</th><th>Either</th><th>Overlap</th></tr></thead><tbody>
    ${row.pairs.map(p=>{
      const union=p.touchesA+p.touchesB-p.together;
      return `<tr><td>${link(p.a)} + ${link(p.b)}${examples(p.examples)}</td><td>${p.together}</td><td>${union}</td><td>${rate(p.together,union)}</td></tr>`;
    }).join('')}</tbody></table>` : `<p class="explain">No pairs qualified in this window.</p>
    ${period==='7' && other ? `<button type="button" class="plain" data-widen>See ${other} in the 28-day view →</button>` : ''}`;
  return title + `<p class="explain">Sections edited together in at least three commits, with no direct project reference or Reforge service edge in either direction at the end of the window.</p>
    ${table}<p class="caption">${row.pairCount>row.pairs.length ? 'Top 10 of '+num(row.pairCount)+' pairs. ' : ''}Overlap is the share of commits touching either section that changed both. Excluded ${num(row.broad)} commits touching more than five sections. Shared work can explain a pair.</p>`;
}

function boundaryBox(edges) {
  if (!edges) return '';
  const list = (rows, prefix) => rows.map(([n,from,to])=>
    `<div class="pair"><span>${link(from)} → ${link(to)}</span><b>${prefix}${num(n)}</b></div>`).join('') || placeholder('None in this period.');
  const pairs = rows => rows.map(([a,b])=>`${link(a)} ↔ ${link(b)}`).join(', ') || 'None';
  return `<section class="review-box breakdown">
    ${heading('Section dependencies',`${dates(edges.start,edges.end)} · ${edges.before} → ${edges.after} connections · ${edges.added} added · ${edges.removed} removed`,'<a href="#deps">Architecture →</a>')}
    <div class="group-bars">
      <div><h4>New connections by call sites</h4>${list(edges.newEdges,'')}</div>
      <div><h4>Largest increases on existing links</h4>${list(edges.growth,'+')}</div>
      <div><h4>${edges.mutual} two-way connections</h4>
        <div class="pair"><span>New</span><span>${pairs(edges.gained)}</span></div>
        <div class="pair"><span>Ended</span><span>${pairs(edges.lost)}</span></div></div>
    </div><div class="caption">Arrows point from the caller to the service owner. Counts are static call sites. Base is excluded.</div></section>`;
}

function coverageBox() {
  const {groups,date} = data.coverage;
  if (!groups.length) return '';
  const total = groups.reduce((s,g)=>s+misses(g),0);
  return `<section class="review-box breakdown">
    ${heading('Unit coverage across the codebase',`All measured lines from the ${day(date)} test report · ${num(total)} missed`)}
    <div class="group-bars">${groups.map(g=>`<div><div class="pair"><span>${esc(g.name)}</span><b>${rate(g.covered,g.measured)}</b></div>
    <div class="track"><i style="width:${100*g.covered/g.measured}%"></i></div>
    <div class="caption">${num(misses(g))} missed of ${num(g.measured)} measured</div></div>`).join('')}</div>
    <div class="caption">Grouped by source path. Reforge filters the report further when calculating assembly coverage.</div></section>`;
}

function showReview() {
  const {ci,score,prs,edges} = data.windows[period];
  const row = data.changes?.windows[period];
  const evolution = data.evolution?.windows[period];
  const first = score.points[0], last = score.points.at(-1);
  const bad = ci?.counts.startup_failure || 0;
  const valid = row && !row.reason;
  byId('review').innerHTML = `<div class="readings">
    ${card('Changed lines covered', valid?rate(row.covered,row.measured):'—',valid?num(misses(row))+' measured misses':'No valid window',data.changes?.date,'misses')}
    ${card('Score / 1k lines',last?num(density(last),1):'—',score.points.length>1?change(density(last),density(first))+' since '+day(first.date):'No comparable baseline',last?.date,'score')}
    ${card('CI startup failures',ci?num(bad):'—',ci?.runs?rate(bad,ci.runs)+' of completed runs':'No completed runs',ci?.end,'ci')}
    ${card('Merged PRs',num(prs?.merged),prs?.merged?'p90 to merge · '+hours(prs.p90):'No merge times',prs?.end,'flow')}
    </div>
    <div class="review-grid">
      <section id="misses" class="review-box">${changeBox(row)}</section>
      <section id="score" class="review-box">${scoreBox(score)}</section>
      ${evolution ? `<section id="survival" class="review-box">${survivalBox(evolution)}</section>
        <section id="coupling" class="review-box">${couplingBox(evolution)}</section>` : ''}
      <section class="review-box">${ciBox(ci)}</section>
      <section class="review-box">${flowBox(prs)}</section>
    </div>${boundaryBox(edges)}${coverageBox()}`;
  document.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed', b.dataset.period===period));
}

function showSources() {
  const names = {stats:'Size & modules',git:'Git activity',churn:'Churn',secDays:'Reforge',coverage:'Verified unit coverage',
    changes:'Changed lines',evolution:'Code survival & coupling',actions:'GitHub Actions',prs:'Pull requests',files:'Storage'};
  const issues = [...data.coverage.issues, ...data.failed.map(date=>({date,reason:'No Reforge score'}))];
  byId('source-table').innerHTML = `<div class="status-columns"><div>${Object.entries(names).map(([k,v])=>
    `<div class="pair"><span>${v}</span><b>${data.sources[k]||'No records'}</b></div>`).join('')}</div>
    <div><h3>${issues.length ? num(issues.length)+' excluded measurements' : 'No rejected snapshots'}</h3>
    ${issues.sort((a,b)=>b.date.localeCompare(a.date)).map(i=>`<div class="pair"><b>${i.date}</b><span>${esc(i.reason)}</span></div>`).join('')}</div></div>
    <p class="caption">Dates are the last available observation for each source. Score comparisons stop when Reforge version, configuration or token source changes. Missing or failed reports are excluded from coverage.</p>`;
  byId('health-link').textContent = 'Data sources' + (issues.length ? ' · '+issues.length+' gaps' : '');
}

const chapters = {
  growth:['growth','slop','c-survival'], cleanup:['cleanup','modules','deps','d-pairs'], assembly:['focus','assembly','surface'],
  flow:['lanes','flow'], ci:['ci'], files:['files']
};
let charts, turn=0;
function loadCharts() {
  if (globalThis.Chart) return Promise.resolve();
  if (!charts) charts = new Promise((resolve,reject)=>{
    const script = document.createElement('script');
    script.src = 'https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js';
    script.onload = resolve;
    script.onerror = ()=>{ charts=null; reject(new Error('Chart.js is unreachable. The overview is still available.')); };
    document.head.appendChild(script);
  });
  return charts;
}

async function route() {
  const request = ++turn;
  const hash = location.hash.slice(1).split('=')[0];
  const chapter = Object.keys(chapters).find(k=>chapters[k].includes(hash));
  const loader = byId('loading');
  byId('overview').hidden = !!chapter;
  byId('explorer').hidden = true;
  loader.hidden = !chapter;
  document.querySelectorAll('.chapters a').forEach(a=>{
    if (a.hash==='#'+(chapter||'overview')) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  if (chapter) {
    loader.textContent = 'Loading historical charts…';
    try {
      await loadCharts();
      const explorer = await import('./app.js');
      await explorer.loadChapter(chapter);
      if (request!==turn) return;
      document.querySelectorAll('#explorer section.block').forEach(s=>s.hidden=!chapters[chapter].includes(s.id));
      for (const id of ['events','tiles','raw-table']) byId(id).hidden=chapter!=='growth';
      byId('explorer').hidden=false;
      loader.hidden=true;
      const assembly = new URLSearchParams(location.hash.slice(1)).get('assembly');
      explorer.showChapter(chapter,assembly,data);
      if (assembly || hash!==chapter) {
        const panel = byId(hash).closest('.panel');
        if (panel && !panel.hidden) panel.scrollIntoView({block:'center'});
        else byId(hash).scrollIntoView();
        return;
      }
    } catch (error) {
      if (request!==turn) return;
      byId('explorer').hidden=true;
      loader.hidden=false;
      loader.textContent='Historical charts could not load. '+error.message;
    }
  } else if (['sources','misses','score','survival','coupling'].includes(hash) && byId(hash)) {
    if (hash==='sources') byId(hash).open=true;
    byId(hash).scrollIntoView();
    return;
  }
  window.scrollTo(0,0);
}

async function start() {
  const response = await fetch('data/overview.json',{cache:'no-cache'});
  if (!response.ok) throw new Error('Overview data could not be loaded.');
  data=await response.json();
  byId('overview').addEventListener('click',event=>{
    const button=event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-widen')) period='28';
    else if (button.dataset.period) period=button.dataset.period;
    else if (button.dataset.group) grouping=button.dataset.group;
    else if (button.id!=='more-rows') return;
    expanded=button.id==='more-rows' ? !expanded : false;
    showReview();
    if (button.hasAttribute('data-widen')) byId('coupling').scrollIntoView({block:'center'});
    if (button.dataset.group) document.querySelector(`[data-group="${grouping}"]`).focus({preventScroll:true});
    if (button.id==='more-rows') byId('more-rows')?.focus({preventScroll:true});
  });
  if (!data.sources.files) document.querySelector('.chapters a[href="#files"]').hidden=true;
  showReview();
  showSources();
  window.addEventListener('hashchange', route);
  await route();
}
start().catch(e=>{byId('loading').textContent='Dashboard unavailable. '+e.message+' Open the site over HTTP and try again.';});
