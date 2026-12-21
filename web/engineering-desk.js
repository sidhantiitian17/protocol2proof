/* Local read-only instruments. Study switches discard every outstanding result. */
const el=id=>document.getElementById('engineering-'+id);
const make=(tag,value)=>{const node=document.createElement(tag);node.textContent=value;return node};
let scope=null, source=null, build=null, queryBuild=null, pending=null;
const media={txt:'text/plain',pdf:'application/pdf',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'};
const showScalar=x=>x==null?'Not supplied':typeof x==='object'?JSON.stringify(x):String(x);
function clear(){
 pending?.abort();pending=null;el('output').replaceChildren();el('status').textContent='';
}
export function setEngineeringScope(s,data){
 clear();queryBuild=null;scope=s;source=data?.source_binding?.protocol_sha256;build=data?.crosswalk?.build_id;
 for(const k of ['tasks','ask','lineage'])el(k).disabled=!source;
 const isFictionalWorkbook=Boolean(build&&s.study==='lantern-workbook'&&s.version==='1');
 el('deliveries').hidden=!isFictionalWorkbook;el('dmp').disabled=!isFictionalWorkbook;el('file').value='';
}
function append(val){el('output').append(val)}
function renderRows(rows,label,format){
 const list=document.createElement('ol');for(const r of rows.slice(0,12))list.append(make('li',format(r)));
 append(make('h3',label));if(list.childNodes.length)append(list);else append(make('p','No rows returned.'));
 if(rows.length>12)append(make('p','First 12 of '+rows.length+' shown.'));
}
function full(data,title){
 const details=document.createElement('details');details.append(make('summary',title));const pre=make('pre','');
 details.addEventListener('toggle',()=>{if(details.open&&!pre.textContent)pre.textContent=JSON.stringify(data,null,2)});
 details.append(pre);append(details);
}
async function run(request,render){
 clear();const ctrl=new AbortController();pending=ctrl;el('status').textContent='Reading…';
 try{const res=await request(ctrl.signal);if(!res.ok)throw Error('Request refused ('+res.status+').');
 const j=await res.json();if(ctrl!==pending)return;render(j);el('status').textContent='Read-only result. No decisions were recorded.';}
 catch(err){if(ctrl!==pending)return;el('status').textContent=err.message||'Unavailable.'}
}
function qpin(){return {source_sha256:source,...(queryBuild?{build_sha256:queryBuild}:{})}}
function path(kind,extra){return '/api/local/'+kind+'?'+new URLSearchParams({study:scope.study,version:scope.version,...extra})}
el('tasks').onclick=()=>run(signal=>fetch(path('persona',{source_sha256:source,persona:el('persona').value}),{signal}),j=>{
 append(make('h3',j.label));append(make('p',j.question+' '+j.total+' tasks; '+j.attention_count+' require attention. Not an authorization role.'));
 renderRows(j.rows,'Tasks on this page',r=>r.family+' · '+r.id+' · '+(r.requires_attention?'Review needed':'Draft available'));full(j,'Inspect task facts and citations');});
el('ask').onclick=()=>run(signal=>fetch(path('question',qpin()),{method:'POST',headers:{'Content-Type':'text/plain'},body:el('question').value,signal}),j=>{
 queryBuild=j.build_sha256;append(make('h3','Answer: '+j.status));if(j.status==='supported'){
 renderRows(j.rows,'Cited draft evidence',r=>[r.visit_label,r.concept,r.family,r.form_oid||r.row_id,r.citations?.[0]?.pointer].filter(Boolean).join(' · '));}
 else append(make('p','No evidence-backed answer returned. Use an exact visit, concept name or obligation ID.'));
 full(j,'Inspect answer and source citations');});
el('lineage').onclick=()=>run(signal=>fetch(path('lineage',qpin()),{signal}),j=>{
 queryBuild=j.build_sha256;append(make('h3','Lineage: '+j.status));append(make('p',j.nodes.length+' nodes · '+j.edges.length+' links. Draft derivation, not clinical validation.'));
 graphExplorer(j);full(j,'Inspect complete graph');});
el('dmp').onclick=()=>run(signal=>fetch(path('dmp-report',{build_id:build}),{signal}),j=>{
 append(make('h3','Fictional DMP run: '+j.status));renderRows(j.results,'Planned cases',r=>r.case_id+' · '+r.status+' · '+r.reason);full(j,'Inspect pinned build and report');});
el('read').onclick=()=>{const file=el('file').files[0];const type=media[file?.name.split('.').pop().toLowerCase()];
 if(!file||!type||file.size>8*1024*1024){clear();el('status').textContent='Choose a supported file no larger than 8 MiB.';return;}
 run(signal=>fetch('/api/local/narrative',{method:'POST',headers:{'Content-Type':type},body:file,signal}),j=>{
 append(make('h3','Narrative: '+j.status));append(make('p',Object.entries(j.counts).map(([k,v])=>k+': '+v).join(' · ')));
 renderRows(j.units,'Source excerpts and disposition',u=>[showScalar(u.locator),u.decision,u.quote].join(' · '));
 if(j.issues.length)renderRows(j.issues,'Needs manual reading',i=>showScalar(i.locator)+' · '+i.reason);
 full(j,'Inspect all extracted units and source digest');offerPreview(j,file);});};

function graphExplorer(g){
 const byId=new Map(g.nodes.map(n=>[n.id,n])),neighbors=new Map();
 for(const e of g.edges){for(const [a,b] of [[e.from,e.to],[e.to,e.from]]){
 if(!neighbors.has(a))neighbors.set(a,[]);neighbors.get(a).push(b);}}
 const initial=g.nodes.find(n=>n.type==='obligation');if(!initial)return;
 const panel=document.createElement('section'), title=make('h4','Follow one evidence chain');
 panel.setAttribute('aria-label','Evidence graph explorer');panel.append(title);
 const nav=document.createElement('div'), back=make('button','Previous selection');back.type='button';back.className='secondary';
 const choice=document.createElement('select');choice.setAttribute('aria-label','Choose an obligation in the graph');
 for(const n of g.nodes.filter(n=>n.type==='obligation'))choice.add(new Option(n.obligation_id,n.id));
 const reset=make('button','Inspect obligation');reset.type='button';reset.className='secondary';
 nav.append(choice,reset,back);panel.append(nav);const summary=make('p','');summary.setAttribute('aria-live','polite');panel.append(summary);
 const cols=document.createElement('div');cols.className='lineage-columns';panel.append(cols);append(panel);
 const hist=[];let current=null;
 const label=n=>n.pointer||n.row_id||n.obligation_id||n.type;
 function paint(id,remember=true){
  const n=byId.get(id);if(!n)return;if(current&&remember&&current!==id)hist.push(current);current=id;back.disabled=!hist.length;
  const obs=n.type==='obligation'?[id]:(neighbors.get(id)||[]).filter(i=>byId.get(i)?.type==='obligation');
  const ids=new Set([id,...obs]);for(const o of obs)for(const k of neighbors.get(o)||[])ids.add(k);
  summary.textContent='Selected '+n.type+': '+label(n)+'. Columns show paths through linked obligations.';cols.replaceChildren();
  for(const [type,heading] of [['source_coordinate','Source citations'],['obligation','Protocol obligations'],['draft_row','Draft outputs']]){
   const section=document.createElement('div');const matches=[...ids].map(i=>byId.get(i)).filter(x=>x?.type===type);
   section.append(make('h4',heading+' ('+matches.length+')'));const ul=document.createElement('ul');
   const draw=(from,to)=>{for(const m of matches.slice(from,to)){const li=document.createElement('li'),button=make('button',m.family?m.family+': '+label(m):label(m));button.type='button';button.setAttribute('aria-pressed',String(m.id===id));button.onclick=()=>paint(m.id);li.append(button);ul.append(li)}};
   draw(0,20);section.append(ul);if(matches.length>20){const more=make('button','Show all '+matches.length);more.type='button';more.onclick=()=>{draw(20,matches.length);more.remove()};section.append(more)}cols.append(section);
  }
 }
 back.onclick=()=>{if(hist.length)paint(hist.pop(),false)};reset.onclick=()=>paint(choice.value);paint(initial.id);
}

function offerPreview(j,file){
 if(!j.units.length)return;
 const section=document.createElement('section');section.setAttribute('aria-label','Build one pending obligation');
 section.append(make('h3','Build one pending obligation'),make('p','Select the exact source line and visible text for each field. Nothing is inferred or approved. Repeated text in a line needs an explicit offset via the CLI.'));
 const selects={},inputs={};
 function choices(key,title){
  const label=make('label',title),s=document.createElement('select');
  s.add(new Option('Select a source unit',''));for(const [i,r] of j.units.entries())s.add(new Option((i+1)+'. '+r.quote.slice(0,80),String(i)));
  label.append(s);section.append(label);selects[key]=s;
 }
 function field(key,title){const l=make('label',title),i=document.createElement('input');i.maxLength=256;l.append(i);section.append(l);inputs[key]=i}
 choices('study','Source unit containing study ID');field('study','Exact study ID');
 choices('version','Source unit containing version');field('version','Exact version');
 choices('item','One instruction containing the activity, concept and visit');
 field('activity','Exact activity phrase');field('concept','Exact concept phrase');field('visit','Exact visit label');
 const button=make('button','Preview cited draft');button.type='button';button.className='secondary';section.append(button);append(section);
 button.onclick=()=>{
  const span=(k,choice)=>{
   const sel=selects[choice].value,text=inputs[k].value;
   if(!text||sel==='')throw Error('Select every source unit and its exact text.');
   const r=j.units[Number(sel)],start=r.quote.indexOf(text);
   if(start===-1||r.quote.indexOf(text,start+1)!==-1)throw Error('Use unique exact text within each selected source unit.');
   // The evaluator indexes Unicode code points, not UTF-16 code units.
   const a=Array.from(r.quote.slice(0,start)).length;
   return {unit_id:r.id,locator:r.locator,quote_sha256:r.quote_sha256,start:a,end:a+Array.from(text).length,text};
  };
  let plan;
  try{plan={schema:'protocol2proof.narrative-mapping.v1',source_sha256:j.source_sha256,
   study_id:span('study','study'),version:span('version','version'),
   items:[{activity:span('activity','item'),concept:span('concept','item'),visit:span('visit','item')}]};}
  catch(e){el('status').textContent=e.message;return}
  const json=new TextEncoder().encode(JSON.stringify(plan)),length=new ArrayBuffer(4);
  new DataView(length).setUint32(0,json.byteLength,false);
  run(signal=>fetch('/api/local/narrative-preview?'+new URLSearchParams({format:j.format}),{
   method:'POST',headers:{'Content-Type':'application/vnd.p2p.narrative-preview'},body:new Blob([length,json,file]),signal}),r=>{
   append(make('h3','Draft preview: '+r.status));
   append(make('p',r.compiled?'Pending obligations: '+r.compiled.study.obligations.length+'. No study was saved and no mapping was approved.':'No compiled study. Source scope needs human review.'));
   if(r.source_links?.length)renderRows(r.source_links,'Source-linked obligations',v=>v.obligation_id);
   full(r,'Inspect compiled draft, exact source links and limitations');
  });
 };
}

el('file').addEventListener('change',clear);
