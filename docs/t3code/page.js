const NS='http://www.w3.org/2000/svg',$=s=>document.querySelector(s),PR='https://github.com/pingdotgg/t3code/pull/';
const MON='Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
const T=d=>Date.parse(d.length>10?d:d+'T00:00Z'),day=t=>{const x=new Date(t);return x.getUTCDate()+' '+MON[x.getUTCMonth()]};
const f0=n=>Math.round(n).toLocaleString('en-US'),f1=n=>n.toFixed(1),f2=n=>n.toFixed(2),k=n=>n>=1000?f0(n/1000)+'k':f0(n);
const G=[['theo','Theo'],['team','Team'],['regular','Regulars'],['other','Everyone else']],col=g=>`var(--${g})`;
function el(p,n,a={},t){const e=document.createElementNS(NS,n);for(const q in a)if(a[q]!=null)e.setAttribute(q,a[q]);if(t!=null)e.textContent=t;p.append(e);return e}
// draw(svg,width) is called again whenever the box changes width
function chart(box,h,draw,label){if(typeof box==='string')box=$(box);const tip=document.createElement('div');tip.className='tip';box.append(tip);let last=0;
  const go=()=>{const w=box.clientWidth;if(!w||w===last)return;last=w;box.querySelector('svg')?.remove();const H=typeof h==='function'?h(w):h;
    const s=el(box,'svg',{height:H,viewBox:`0 0 ${w} ${H}`,role:'img','aria-label':label});draw(s,w,H,(x,y,html)=>{if(html==null){tip.style.opacity=0;return}tip.innerHTML=html;tip.style.opacity=1;const tw=tip.offsetWidth,th=tip.offsetHeight;tip.style.transform=`translate(${Math.max(0,Math.min(w-tw,x+14+tw>w?x-tw-14:x+14))}px,${Math.max(-th,y-th/2)}px)`})};
  new ResizeObserver(go).observe(box);go()}
const nice=m=>{const p=10**Math.floor(Math.log10(m));for(const q of[1,1.5,2,2.5,3,4,5,6,8,10])if(q*p>=m*1.0001)return q*p};
function months(s,x,x0,x1,y,w,step=1){const a=new Date(x0);let m=Date.UTC(a.getUTCFullYear(),a.getUTCMonth()+1,1),i=0;while(m<x1){const X=x(m),d=new Date(m);if(i%step===0&&X<w-22)el(s,'text',{x:X,y,'text-anchor':X<14?'start':'middle'},MON[d.getUTCMonth()]);m=Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,1);i++}}
function hover(s,w,H,xs,X,show,hide){const l=el(s,'line',{y1:0,y2:H,stroke:'currentColor','stroke-width':1,opacity:0});const r=el(s,'rect',{x:0,y:0,width:w,height:H,fill:'transparent'});
  r.addEventListener('pointermove',e=>{const b=s.getBoundingClientRect(),px=e.clientX-b.left;let j=0,bd=1e9;xs.forEach((v,i)=>{const d=Math.abs(X(v)-px);if(d<bd){bd=d;j=i}});l.setAttribute('x1',X(xs[j]));l.setAttribute('x2',X(xs[j]));l.setAttribute('opacity',.45);show(j,X(xs[j]))});
  r.addEventListener('pointerleave',()=>{l.setAttribute('opacity',0);hide()})}
const START='2026-03-07';
// one metric over time; series: [{v:[[t,value]],color,name}], marks: [day]
function line(box,{series,fmt,max,marks=[],h=170,label}){chart(box,h,(s,w,H,tip)=>{
  const all=series.flatMap(q=>q.v),xs=series[0].v.map(p=>p[0]),x0=xs[0],x1=xs[xs.length-1],top=max||nice(Math.max(...all.map(p=>p[1]))),pb=22,pt=16,pr=6;
  const X=t=>(t-x0)/(x1-x0)*(w-pr),Y=v=>pt+(1-v/top)*(H-pt-pb);
  for(const v of[0,top/2,top]){el(s,'line',{x1:0,x2:w,y1:Y(v),y2:Y(v),stroke:'var(--grid)'})}
  for(const m of marks){const q=X(T(m));el(s,'line',{x1:q,x2:q,y1:pt-12,y2:H-pb,stroke:'var(--ink)','stroke-width':1});}
  months(s,X,x0,x1,H-5,w,w<360?2:1);
  for(const q of[...series].reverse()){el(s,'path',{d:'M'+q.v.map(p=>X(p[0]).toFixed(1)+','+Y(p[1]).toFixed(1)).join('L'),fill:'none',stroke:q.color||'var(--line)','stroke-width':2,'stroke-linejoin':'round'});const e=q.v[q.v.length-1];el(s,'circle',{cx:X(e[0]),cy:Y(e[1]),r:4,fill:q.color||'var(--line)',stroke:'var(--bg)','stroke-width':2})}
  for(const v of[top/2,top])el(s,'text',{x:0,y:Y(v)-4,class:'halo'},fmt(v));
  if(marks.length){const a=X(T(marks[0]));el(s,'text',{x:a-6,y:pt-3,'text-anchor':'end',class:'ink'},day(T(marks[0])));if(marks[1]&&X(T(marks[1]))-a>40)el(s,'text',{x:X(T(marks[1]))+ (w-X(T(marks[1]))>50?6:-6),y:pt-3,'text-anchor':w-X(T(marks[1]))>50?'start':'end',class:'ink'},day(T(marks[1])))}
  hover(s,w,H-pb,xs,X,(j,px)=>tip(px,H/2-20,`<b>${series[0].lab?series[0].lab[j]:day(xs[j])}</b>`+series.map(q=>(q.name?`<i style="background:${q.color||'var(--line)'}"></i>${q.name}: `:'')+fmt(q.v[j][1],1)).join('<br>')),()=>tip())},label)}
// weekly stacks; share=true draws each week as 100%
function stack(box,wk,key,{share,h,label}){chart(box,h,(s,w,H,tip)=>{const pt=18,pb=22,ml=share?44:0,n=wk.length,step=(w-ml)/n,bw=Math.max(2,Math.min(24,step-2)),tot=wk.map(a=>G.reduce((q,[g])=>q+(a[key][g]||0),0)),top=share?1:nice(Math.max(...tot)),Y=v=>pt+(1-v/top)*(H-pt-pb),X=i=>ml+i*step+step/2;
  for(const v of[0,.5,1]){el(s,'line',{x1:0,x2:w,y1:Y(v*top),y2:Y(v*top),stroke:'var(--grid)'})}
  wk.forEach((a,i)=>{let c=0;const d=share?tot[i]||1:1;G.forEach(([g],gi)=>{const v=(a[key][g]||0)/d;if(!v)return;const y=Y(c+v),hh=Y(c)-y;c+=v;const last=G.slice(gi+1).every(([q])=>!a[key][q]);const gap=c-v>0?Math.min(2,hh/3):0,r=last&&!share?Math.min(4,bw/2,hh):0;
    el(s,'path',{d:`M${X(i)-bw/2},${y+hh-gap}V${y+r}q0,${-r} ${r},${-r}H${X(i)+bw/2-r}q${r},0 ${r},${r}V${y+hh-gap}Z`,fill:col(g)})})});
  for(const v of[.5,1])el(s,'text',{x:0,y:Y(v*top)+(share?5:-4)},share?v*100+'%':f0(v*top));
  let pm=-1,li=-9;wk.forEach((a,i)=>{const m=new Date(T(a.w)).getUTCMonth();if(m!==pm){if(pm>=0&&(i-li)*step>34&&X(i)<w-14){el(s,'text',{x:X(i),y:H-5,'text-anchor':'middle'},MON[m]);li=i}pm=m}});
  if(!share){const i=tot.indexOf(Math.max(...tot));el(s,'text',{x:X(i),y:Y(tot[i])-6,'text-anchor':w-X(i)<40?'end':'middle',class:'ink'},f0(tot[i]))}
  hover(s,w,H-pb,wk.map((_,i)=>i),X,(j,px)=>tip(px,H/2,`<b>Week of ${day(T(wk[j].w))}</b>`+[...G].reverse().map(([g,n])=>`<i style="background:${col(g)}"></i>${n}: ${f0(wk[j][key][g]||0)}${share&&tot[j]?` (${Math.round(100*(wk[j][key][g]||0)/tot[j])}%)`:''}`).join('<br>')+(j===n-1?'<br>Week still open':'')),()=>tip())},label)}
fetch('data.json').then(r=>r.json()).then(D=>{
  const ci=n=>D.cols.indexOf(n),days=D.daily.filter(r=>r[0]>=START),ser=n=>days.map(r=>[T(r[0]),typeof n==='function'?n(r):r[ci(n)]]);
  document.querySelectorAll('.k4').forEach(e=>e.innerHTML=G.map(([g,n])=>`<span><i style="background:${col(g)}"></i>${n}</span>`).join(''));
  chart('#hero',w=>w<560?260:340,(s,w,H,tip)=>{const v=ser('tst'),x0=v[0][0],x1=v[v.length-1][0],pt=44,pb=26,top=25000,X=t=>(t-x0)/(x1-x0)*(w-4),Y=q=>pt+(1-q/top)*(H-pt-pb),W='#fff';
    for(const q of[0,10000,20000]){el(s,'line',{x1:0,x2:w,y1:Y(q),y2:Y(q),stroke:'rgba(255,255,255,.28)'});if(q)el(s,'text',{x:0,y:Y(q)-5,style:'fill:#fff'},f0(q))}
    const p='M'+v.map(a=>X(a[0]).toFixed(1)+','+Y(a[1]).toFixed(1)).join('L');el(s,'path',{d:p+`L${X(x1)},${Y(0)}L0,${Y(0)}Z`,fill:'rgba(255,255,255,.16)'});el(s,'path',{d:p,fill:'none',stroke:W,'stroke-width':3,'stroke-linejoin':'round'});
    const fs=w<560?15:20,lab=(d,a,b,y)=>{const q=X(T(d)),yy=y??Y(a);el(s,'circle',{cx:q,cy:Y(a),r:5,fill:W,stroke:'var(--red)','stroke-width':2});const st=`fill:#fff;font-weight:800;font-size:${fs}px`;el(s,'text',{x:q-10,y:yy-8,'text-anchor':'end',style:st},`${f0(a)} to ${f0(b)}`);el(s,'text',{x:q-10,y:yy+10,'text-anchor':'end',style:'fill:#fff;font-size:14px'},'in one day, '+day(T(d)))};
    lab('2026-10-20',21137,10730);const q=X(T('2026-12-04')),yp=Y(24184);el(s,'circle',{cx:q,cy:yp,r:5,fill:W,stroke:'var(--red)','stroke-width':2});el(s,'text',{x:q-10,y:16,'text-anchor':'end',style:`fill:#fff;font-weight:800;font-size:${fs}px`},'24,184 to 11,989');el(s,'text',{x:q-10,y:33,'text-anchor':'end',style:'fill:#fff;font-size:14px'},'in one day, 5 Dec');
    if(w>=560)el(s,'text',{x:w-2,y:Y(v[v.length-1][1])-10,'text-anchor':'end',style:'fill:#fff;font-weight:700;font-size:14px'},f0(v[v.length-1][1]));
    const xs=v.map(a=>a[0]);s.style.color='#fff';hover(s,w,H-pb,xs,X,(j,px)=>tip(px,H/2,`<b>${day(xs[j])}</b>${f0(v[j][1])} test cases`),()=>tip());
    const g=el(s,'g');months(g,X,x0,x1,H-7,w,w<560?2:1);g.querySelectorAll('text').forEach(t=>t.style.fill='#fff')},'Test cases per day. Two purges cut the count in half on 20 October and 5 December.');
  const L=(id,n,fmt,o={})=>line('#'+id,{series:[{v:ser(n)}],fmt,label:document.querySelector('#'+id).parentNode.querySelector('h4').textContent,...o}),p1=v=>f1(v)+'%';
  L('memo','memo',f2,{marks:['2026-10-16']});L('eff','eff',f2,{marks:['2026-10-25']});L('ratio',r=>r[ci('test')]/r[ci('prod')],f2,{marks:['2026-10-20','2026-12-05'],max:1});
  L('cm','cm',p1,{marks:['2026-10-16'],max:8});L('em','em',f0,{marks:['2026-10-22'],max:80});L('mock','mock',f1,{marks:['2026-12-11'],max:10});
  L('f100','f100',f2,{max:2.5});L('cx30','cx30',f2,{max:.6});L('big','big',p1,{max:50});L('any','any',f2,{h:200});
  const R=D.rel.filter(r=>r.prod);
  line('#dup',{h:200,fmt:v=>f2(v)+'%',max:2,label:'Duplicated lines per release',series:[{name:'All code',lab:R.map(r=>'v'+r.v+', '+day(T(r.d))),v:R.map(r=>[T(r.d),r.dup])},{name:'Without second app',color:'var(--soft)',v:R.map(r=>[T(r.d),r.dupn])}]});
  const base=n=>n.split('/').pop();
  $('#files').innerHTML='<tr><th>The five longest files</th><th>Lines</th><th>Longest function</th></tr>'+D.top.map(t=>`<tr><td><b>${base(t[1])}</b><br><span style="color:var(--mut)">${t[1].slice(0,-base(t[1]).length)}</span></td><td>${f0(t[0])}</td><td>${f0(t[2])}</td></tr>`).join('');
  const pw=D.weeks.filter(w=>w.w>='2026-03-02'),full=pw.slice(0,-1),mid=w=>T(w.w);
  stack('#op',pw,'op',{h:300,label:'Pull requests opened each week by group'});
  line('#m48',{h:220,fmt:v=>f0(v)+'%',max:50,marks:['2026-11-11'],label:'Share of outside pull requests merged within 48 hours',series:[{lab:full.filter(w=>w.w>='2026-07-27').map(w=>'Week of '+day(mid(w))),v:full.filter(w=>w.w>='2026-07-27').map(w=>[mid(w),100*(w.m48.other||0)/(w.el.other||1)])}]});
  const tw=full.filter(w=>w.w>='2026-07-27'),sh=(w,q)=>100*(w.ty[q]||0)/Object.values(w.ty).reduce((a,b)=>a+b,0);
  line('#ty',{h:220,fmt:v=>f0(v)+'%',max:100,label:'Fix and feature share of commits',series:[{name:'Fixes',lab:tw.map(w=>'Week of '+day(mid(w))),v:tw.map(w=>[mid(w),sh(w,'fix')])},{name:'Features',color:'var(--soft)',v:tw.map(w=>[mid(w),sh(w,'feat')])}]});
  $('#ty').insertAdjacentHTML('beforebegin','<div class="key"><span><i style="background:var(--line)"></i>Fixes</span><span><i style="background:var(--soft)"></i>Features</span></div>');
  stack('#sh',D.weeks,'c',{h:280,share:true,label:'Share of weekly commits by group'});
  chart('#heat',w=>D.people.length*26+48,(s,w,H,tip)=>{const lw=w<560?112:150,rw=48,W=D.weeks,st=(w-lw-rw)/W.length;let y=0,pg='';const mx=Math.max(...D.people.flatMap(p=>Object.values(p.w)));
    D.people.forEach(p=>{if(pg&&p.g!==pg)y+=8;pg=p.g;const n=w<560&&p.n.length>14?p.n.slice(0,13)+'.':p.n;el(s,'text',{x:0,y:y+15,style:'fill:var(--ink);font-size:14px'},n);
      W.forEach((k,i)=>{const v=p.w[k.w]||0;const r=el(s,'rect',{x:lw+i*st,y:y+1,width:Math.max(1,st-(w<560?1:2)),height:21,rx:w<560?1:3,fill:v?col(p.g):'var(--panel)','fill-opacity':v?(.18+.82*Math.min(1,Math.sqrt(v/400))).toFixed(2):1});const yy=y;r.addEventListener('pointerenter',()=>tip(lw+i*st,yy,`<b>${p.n}</b>${f0(v)} commits, week of ${day(T(k.w))}`));r.addEventListener('pointerleave',()=>tip())});
      el(s,'text',{x:w,y:y+15,'text-anchor':'end',class:'ink'},f0(p.t));y+=25});
    let pm=-1,lx=-99;W.forEach((k,i)=>{const m=new Date(T(k.w)).getUTCMonth(),x=lw+i*st;if(m!==pm){if(pm>=0&&x-lx>32){el(s,'text',{x,y:y+16},MON[m]);lx=x}pm=m}})},'Commits per person per week');
  const O=D.own;if(O){chart('#own',136,(s,w,H,tip)=>{[['Production','prod'],['Tests','test']].forEach(([n,q],r)=>{const t=G.reduce((a,[g])=>a+(O[q][g]||0),0),y=r*72;el(s,'text',{x:0,y:y+13,style:'fill:var(--ink)'},n);let x=0;G.forEach(([g,gn])=>{const v=O[q][g]/t,ww=v*w;const b=el(s,'rect',{x,y:y+20,width:Math.max(1,ww-2),height:24,rx:3,fill:col(g)});if(ww>26)el(s,'text',{x:x+1,y:y+59,class:'ink'},Math.round(v*100)+'%');const xx=x;b.addEventListener('pointerenter',()=>tip(xx+ww/2,y+20,`<b>${gn}</b>${f0(O[q][g])} lines, ${f1(v*100)}%`));b.addEventListener('pointerleave',()=>tip());x+=ww})})},'Share of current lines by group')}
  const parts=[['web','Web app'],['server','Server'],['mobile','Mobile'],['shared','Shared packages'],['desktop','Desktop'],['rest','Tooling, cloud and site']];
  parts.forEach(([q,n])=>{const c=document.createElement('div');c.className='c';const e=R[R.length-1].s[q];c.innerHTML=`<h4>${n}, ${k(e)}</h4><div class="ch"></div>`;$('#parts').append(c);line(c.querySelector('.ch'),{h:140,max:450000,fmt:(v,t)=>t?f0(v)+' lines':k(v),label:n+' lines per release',series:[{lab:R.map(r=>'v'+r.v+', '+day(T(r.d))),v:R.map(r=>[T(r.d),r.s[q]||0])}]})});
  const lg=Object.entries(R[R.length-1].lang).sort((a,b)=>b[1]-a[1]).filter(a=>a[0]!=='Other');
  chart('#lang',lg.length*30,(s,w,H)=>{const lw=130,m=lg[0][1];lg.forEach(([n,v],i)=>{const y=i*30,ww=Math.max(2,(w-lw-80)*v/m);el(s,'text',{x:0,y:y+18,style:'fill:var(--ink);font-size:14px'},n);const r=Math.min(4,ww);el(s,'path',{d:`M${lw},${y+4}h${ww-r}q${r},0 ${r},${r}v${20-2*r}q0,${r} ${-r},${r}h${-(ww-r)}Z`,fill:'var(--line)'});el(s,'text',{x:lw+ww+7,y:y+19,class:'ink'},f0(v))})},'Lines by language');
  chart('#gap',230,(s,w,H,tip)=>{const r=D.rel.slice(1),st=w/r.length,bw=Math.max(2,st-2),pt=16,pb=22,top=30,Y=v=>pt+(1-v/top)*(H-pt-pb);for(const v of[0,15,30]){el(s,'line',{x1:0,x2:w,y1:Y(v),y2:Y(v),stroke:'var(--grid)'});if(v)el(s,'text',{x:0,y:Y(v)-4},v+' days')}
    r.forEach((a,i)=>{const h=Math.max(2,Y(0)-Y(a.gap)),q=Math.min(4,bw/2,h),x=i*st+1,y=Y(0)-h;el(s,'path',{d:`M${x},${Y(0)}V${y+q}q0,${-q} ${q},${-q}H${x+bw-q}q${q},0 ${q},${q}V${Y(0)}Z`,fill:'var(--line)'})});
    [['0.0.3',0],['0.1.0',.5],['0.1.18',1]].forEach(([v,a])=>{const i=r.findIndex(q=>q.v===v);el(s,'text',{x:i*st+(a===0?0:a===1?st:st/2),y:H-5,'text-anchor':a===0?'start':a===1?'end':'middle'},'v'+v)});
    hover(s,w,H-pb,r.map((_,i)=>i),i=>i*st+st/2,(j,px)=>tip(px,H/2,`<b>v${r[j].v}, ${day(T(r[j].d))}</b>${r[j].gap<1?f1(r[j].gap*24)+' hours':f1(r[j].gap)+' days'} after v${D.rel[j].v}${r[j].n?'<br>'+f0(r[j].n)+' commits by '+f0(r[j].ppl)+' people':''}`),()=>tip())},'Days between releases');
  const c=v=>v==null?'':f0(v);
  $('#tbl').innerHTML='<tr>'+['Release','Date','Days since last','Commits','Theo','Team','Regulars','Everyone else','People','First timers','Production lines','Test lines','Test cases'].map(h=>`<th>${h}</th>`).join('')+'</tr>'+[...D.rel].reverse().map(r=>'<tr>'+[`v${r.v}`,day(T(r.d)),r.gap==null?'':f1(r.gap),c(r.n),...G.map(([g])=>r.n?c(r.g[g]||0):''),c(r.ppl),c(r.new),c(r.prod),c(r.test),c(r.tst)].map(x=>`<td>${x}</td>`).join('')+'</tr>').join('');
});
