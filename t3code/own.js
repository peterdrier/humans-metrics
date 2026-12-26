// Function length without the functions nested inside it, so a wrapper around a whole file does not count as one long
// function. Reads own.todo.json ([sha,ext]...), appends to own.jsonl: over 100 own lines, and the longest [lines,name,line].
const {Worker,isMainThread,workerData}=require('worker_threads'),fs=require('fs'),cp=require('child_process');
if(isMainThread){
  const done=new Set(fs.existsSync('own.jsonl')?fs.readFileSync('own.jsonl','utf8').split('\n').filter(Boolean).map(l=>JSON.parse(l).h):[]);
  const todo=JSON.parse(fs.readFileSync('own.todo.json')).filter(x=>!done.has(x[0])),N=+process.env.N||3;console.log('todo',todo.length);
  for(let i=0;i<N;i++)new Worker(__filename,{workerData:todo.filter((_,k)=>k%N===i)}).on('message',m=>fs.appendFileSync('own.jsonl',m));
}else{
  const ts=require('typescript'),{parentPort}=require('worker_threads');
  for(let q=0;q<workerData.length;q+=400){
    const part=workerData.slice(q,q+400),raw=cp.execFileSync('git',['-C',process.env.T3_HOME+'/t3code','cat-file','--batch'],{input:part.map(x=>x[0]).join('\n')+'\n',maxBuffer:2**30});let o=0,out='';
    for(const [h,e] of part){
      const j=raw.indexOf(10,o),z=+raw.toString('utf8',o,j).split(' ')[2],s=raw.toString('utf8',j+1,j+1+z);o=j+z+2;
      const sf=ts.createSourceFile('x.'+(/^[cm]?ts$/.test(e)?'ts':'tsx'),s,99,true),ln=x=>sf.getLineAndCharacterOfPosition(x).line;let n=0,best=[0,'',0];
      (function w(a,up){let me=up;
        if(ts.isFunctionLike(a)&&a.body){me={in:0};const st=ln(a.getStart(sf)),len=ln(a.end)-st+1;ts.forEachChild(a,c=>w(c,me));const own=len-me.in;if(up)up.in+=len-1;
          if(own>100)n++;if(own>best[0]){let p=a,nm='';while(p&&!(nm=p.name&&p.name.getText(sf)))p=p.parent;best=[own,nm||'',st+1]}return}
        ts.forEachChild(a,c=>w(c,me))})(sf,null);
      out+=JSON.stringify({h,n,best})+'\n'}
    parentPort.postMessage(out)}
}
