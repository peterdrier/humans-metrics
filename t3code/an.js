const {Worker,isMainThread,workerData}=require('worker_threads');const fs=require('fs');const cp=require('child_process');
const R=process.env.T3_HOME+'/t3code';
if(isMainThread){
  const b=Object.entries(JSON.parse(fs.readFileSync('./blobs.json')));const N=3;let left=N;
  let done=new Set();if(fs.existsSync('./an.jsonl'))for(const l of fs.readFileSync('./an.jsonl','utf8').split('\n'))if(l)done.add(JSON.parse(l).h);
  const todo=b.filter(x=>!done.has(x[0]));console.log('todo',todo.length);if(!todo.length)process.exit();
  for(let i=0;i<N;i++){const w=new Worker(__filename,{workerData:{i,l:todo.filter((_,k)=>k%N==i)},resourceLimits:{maxOldGenerationSizeMb:3000}});w.on('error',e=>console.log('ERR',e));w.on('exit',()=>{if(!--left){for(let j=0;j<N;j++){fs.appendFileSync('./an.jsonl',fs.readFileSync(`./an.${j}`));}console.log('ok')}})}
}else{
  const ts=require('typescript');const {i,l}=workerData;const out=fs.createWriteStream(`./an.${i}`);
  const p=cp.spawn('git',['-C',R,'cat-file','--batch']);let buf=[],len=0,idx=0,need=null;
  const K=ts.SyntaxKind;
  const isFn=n=>n.kind===K.FunctionDeclaration||n.kind===K.FunctionExpression||n.kind===K.ArrowFunction||n.kind===K.MethodDeclaration||n.kind===K.Constructor||n.kind===K.GetAccessor||n.kind===K.SetAccessor;
  function an(h,e,s){
    const o={h,e};const L=s.split('\n');let nb=0,cm=0,blk=false,sup=0,todo=0;const js=['ts','tsx','mts','cts','js','jsx','mjs','cjs'].includes(e);
    const hash=['sh','py','ps1','rb'].includes(e);
    for(const r of L){const t=r.trim();if(!t)continue;nb++;
      if(blk){cm++;if(t.includes('*/')||(e==='html'||e==='astro')&&t.includes('-->'))blk=false;continue}
      if(hash){if(t[0]==='#')cm++;continue} if(e==='sql'){if(t.startsWith('--'))cm++;continue}
      if(t.startsWith('//')){cm++}else if(t.startsWith('/*')||t.startsWith('{/*')){cm++;if(!t.includes('*/'))blk=true}else if(t.startsWith('<!--')){cm++;if(!t.includes('-->'))blk=true}
    }
    o.nb=nb;o.cm=cm;
    if(js){
      o.sup=(s.match(/(eslint|oxlint|biome|react-doctor)-(disable|ignore)|@ts-(ignore|expect-error|nocheck)|@effect-diagnostics[^\n]*:off/g)||[]).length;
      o.todo=(s.match(/\b(TODO|FIXME|HACK|XXX)\b/g)||[]).length;
      const sf=ts.createSourceFile('x.'+(e==='jsx'||e==='js'?'tsx':e),s,ts.ScriptTarget.Latest,false,e==='tsx'||e==='js'||e==='jsx'?ts.ScriptKind.TSX:ts.ScriptKind.TS);
      const c={any:0,dbl:0,nn:0,memo:0,eff:0,st:0,tst:0,mock:0,em:0,fn:0,f60:0,f100:0,f200:0,cx15:0,cx30:0,maxf:0,maxcx:0,cxs:0,imp:0,catch0:0,loose:0};
      const ls=sf.getLineStarts();const ln=x=>sf.getLineAndCharacterOfPosition(x).line;
      const stack=[];
      (function w(n){
        const k=n.kind;let fn=null;
        if(isFn(n)&&n.body){fn={cx:1};stack.push(fn);c.fn++}
        const cur=stack[stack.length-1];
        switch(k){
          case K.IfStatement:case K.ForStatement:case K.ForInStatement:case K.ForOfStatement:case K.WhileStatement:case K.DoStatement:case K.CaseClause:case K.CatchClause:case K.ConditionalExpression:if(cur)cur.cx++;
            if(k===K.CatchClause&&n.block.statements.length===0)c.catch0++;break;
          case K.BinaryExpression:{const op=n.operatorToken.kind;if(cur&&(op===K.AmpersandAmpersandToken||op===K.BarBarToken||op===K.QuestionQuestionToken))cur.cx++;break}
          case K.AnyKeyword:c.any++;break;
          case K.NonNullExpression:c.nn++;break;
          case K.AsExpression:{if(n.type.kind===K.AnyKeyword)c.loose++;if(n.expression.kind===K.AsExpression||(n.expression.kind===K.ParenthesizedExpression&&n.expression.expression.kind===K.AsExpression))c.dbl++;break}
          case K.ImportDeclaration:c.imp++;break;
          case K.StringLiteral:case K.NoSubstitutionTemplateLiteral:case K.TemplateHead:case K.TemplateMiddle:case K.TemplateTail:case K.JsxText:{const x=n.text;if(x)for(let q=0;q<x.length;q++)if(x.charCodeAt(q)===0x2014)c.em++;break}
          case K.CallExpression:{let f=n.expression;let a='',b='';if(f.kind===K.PropertyAccessExpression){b=f.name.text;let g=f.expression;while(g.kind===K.PropertyAccessExpression||g.kind===K.CallExpression)g=g.expression;if(g.kind===K.Identifier)a=g.text}else if(f.kind===K.Identifier)a=f.text;else if(f.kind===K.CallExpression||f.kind===K.TaggedTemplateExpression){let g=f.expression||f.tag;while(g&&g.expression)g=g.expression;if(g&&g.kind===K.Identifier&&(g.text==='it'||g.text==='test'))c.tst++}
            const nm=b||a;
            if(nm==='useMemo'||nm==='useCallback')c.memo++;else if(nm==='useEffect'||nm==='useLayoutEffect')c.eff++;else if(nm==='useState')c.st++;
            if((a==='it'||a==='test')&&(b===''||['effect','live','scoped','only','skip','prop','concurrent','scopedLive','todo'].includes(b))&&n.arguments.length>=2)c.tst++;
            if((a==='vi'||a==='vitest'||a==='jest')&&(b==='mock'||b==='doMock'||b==='fn'||b==='spyOn'))c.mock++;break}
        }
        ts.forEachChild(n,w);
        if(fn){stack.pop();const len=ln(n.end)-ln(n.pos+ (s.slice(n.pos,n.end).search(/\S/)||0))+1;if(len>60)c.f60++;if(len>100)c.f100++;if(len>200)c.f200++;if(len>c.maxf)c.maxf=len;if(fn.cx>15)c.cx15++;if(fn.cx>30)c.cx30++;if(fn.cx>c.maxcx)c.maxcx=fn.cx;c.cxs+=fn.cx}
      })(sf);
      Object.assign(o,c);
    } else { o.em=0 }
    // em dashes anywhere
    let em=0;for(let q=0;q<s.length;q++)if(s.charCodeAt(q)===0x2014)em++;o.emAll=em;
    out.write(JSON.stringify(o)+'\n');
  }
  let acc=Buffer.alloc(0);
  p.stdout.on('data',d=>{buf.push(d);len+=d.length;
    if(need!==null&&len<need+1)return;
    acc=Buffer.concat(buf);let o=0;
    while(true){ if(need===null){const j=acc.indexOf(10,o);if(j<0)break;const [h,t,z]=acc.toString('utf8',o,j).split(' ');need=+z;o=j+1}
      if(acc.length-o<need+1)break;const s=acc.toString('utf8',o,o+need);o+=need+1;need=null;const [h,e]=l[idx++];try{an(h,e,s)}catch(x){out.write(JSON.stringify({h,e,err:String(x).slice(0,80),nb:s.split('\n').filter(y=>y.trim()).length,cm:0})+'\n')}
    }
    acc=acc.subarray(o);buf=[acc];len=acc.length;
    if(idx>=l.length){p.stdin.end();out.end()}
  });
  let q=0;(function feed(){while(q<l.length){if(!p.stdin.write(l[q++][0]+'\n')){p.stdin.once('drain',feed);return}}})();
}
