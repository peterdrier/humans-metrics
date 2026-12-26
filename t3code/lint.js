// Lint scoreboard, step 2: takes the t3code/* rules and their file scopes out of T3 Code's own vite.config.ts and writes an Oxlint
// config with nothing else in it. Files excused from the mock rule are counted too. Usage: lint.js <vite.config.ts> <plugin> <out>
const ts=require('typescript'),fs=require('fs'),vm=require('vm'),[,,cfg,plugin,out]=process.argv;
const s=ts.createSourceFile('v.ts',fs.readFileSync(cfg,'utf8'),ts.ScriptTarget.Latest,true);let lint;const K={};
(function v(n){
  if(ts.isPropertyAssignment(n)&&n.name.getText()==='lint'&&ts.isObjectLiteralExpression(n.initializer))lint=n.initializer;
  if(ts.isVariableDeclaration(n)&&['lintIgnorePatterns','untranslatedCopy'].includes(n.name.getText()))K[n.name.getText()]=n.initializer.getText();
  ts.forEachChild(n,v)})(s);
const get=k=>lint.properties.find(p=>p.name&&p.name.getText()===k).initializer;
const js=t=>vm.runInNewContext('('+ts.transpile('('+t+')').trim().replace(/;$/,'')+')',{legacyMockSoupAllowlist:[],Object});
const mine=r=>Object.fromEntries(Object.entries(r||{}).filter(([k])=>k.startsWith('t3code/')));
const rules={},ov=[];
for(const p of get('rules').properties)if(p.name?.text?.startsWith('t3code/'))rules[p.name.text]=js(p.initializer.getText());
for(const e of get('overrides').elements){const t=K[e.getText()]||e.getText();if(!t.includes('t3code/'))continue;
  const o=js(t);ov.push({files:o.files,...(o.excludeFiles?.length?{excludeFiles:o.excludeFiles}:{}),rules:mine(o.rules)})}
fs.writeFileSync(out,JSON.stringify({plugins:[],categories:{correctness:'off'},jsPlugins:[plugin],ignorePatterns:js(K.lintIgnorePatterns),rules,overrides:ov},null,1));
