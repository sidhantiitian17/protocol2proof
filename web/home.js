import {changeText, citedRows, evidenceText, linkPaths, matchText, rowLabel, rowLinks, traceGuide,
 columns, counts, families, needsDecision, ordered, overview, relevant, reviewOrder, sourceNode, summary, trace} from './graph-model.js';

const $ = id => document.getElementById(id);
const main = document.querySelector('main');
const panel = $('content');
const mobile = matchMedia('(max-width:899px)');
const stateText = {suggested:'Needs a decision',stale:'Review again',approved:'Approved',rejected:'Rejected'};
const changedNames = {
 activity:'activity description',concepts:'required fields',schedule:'visits',conditions:'conditions',
 population:'study population',eligibility:'eligibility criteria',suggestion:'suggested form',
 library:'library form',selected_dependencies:'selected form or outputs',endpoint_mapping_choices:'endpoint forms',
 protocol_source:'protocol text',routing_configuration:'study rules',study_output:'study outputs'
};
const clean = value => String(value).replace(/\b(?:N[IF])?[0-9a-f]{32,}(?:_CL)?\b/gi,'study item').replace(/\bPENDING\b/g,'Pending');
function make(tag,text,cls){
 const el=document.createElement(tag);
 if(text!=null)el.textContent=clean(text);
 if(cls)el.className=cls;
 return el;
}
function button(text,click,cls){
 const b=make('button',text,cls);
 b.type='button';
 b.addEventListener('click',click);
 return b;
}
function label(text,control){
 const l=make('label',text);
 l.append(control);
 return l;
}
function option(value,text){
 const o=make('option',text);
 o.value=value;
 return o;
}
function details(text,...children){
 const d=make('details');
 d.append(make('summary',text),...children);
 return d;
}
function say(text='',retry=null){
 $('status').replaceChildren(...(text?[make('span',text)]:[]));
 $('status').classList.toggle('error',!!retry);
 if(retry)$('status').append(button('Try again',retry));
}
function facts(values){
 const dl=make('dl');
 for(const [key,value] of Object.entries(values))dl.append(make('dt',key),make('dd',value));
 return dl;
}
const short = text => text.length>210?text.slice(0,207)+'…':text;
const path = '/api/study-draft';
let studies=[], scope, draft, graph, nodes, linked, selected, family, reviewKey, answer, tool;
let reviewer='', refreshId=0, questionId=0, catalogId=0, saveId=0;
const query = (extra={}) => new URLSearchParams({study:scope.study,version:scope.version,...extra});
const url = (suffix='',extra) => path+suffix+'?'+query(extra);
async function request(address,body){
 const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:body instanceof File?body:JSON.stringify(body)};
 const response=await fetch(address,options);
 const data=await response.json().catch(()=>null);
 if(!response.ok||!data){
  const message=typeof data?.detail==='string'?data.detail:'The app could not complete this request.';
  throw Object.assign(Error(message),{status:response.status});
 }
 return data;
}

// Include the study and version so a copied trace resolves in a fresh tab.
const locationState = () => new URLSearchParams(location.hash.slice(1));
function remember(replace=false){
 const params=query();
 if(selected)params.set('node',selected);
 if(family)params.set('family',family);
 if(reviewKey)params.set('review',reviewKey);
 if($('changes').checked)params.set('since',scope.previous);
 history[replace?'replaceState':'pushState'](null,'','#'+params);
}
function restore(){
 const params=locationState();
 selected=params.get('node');
 family=params.get('family');
 reviewKey=params.get('review');
 answer=tool=null;
}
function select(id=null,group=null,key=null){
 selected=id;
 family=group;
 reviewKey=key;
 answer=tool=null;
 ++questionId;
 $('send').disabled=$('question').disabled;
 remember();
 say();
 render(true);
}
function scopedStudy(){
 return studies.find(s=>s.id===$('study').value);
}
async function catalog(opened){
 const mine=++catalogId;
 try{
  const data=await request('/api/studies');
  if(mine!==catalogId)return;
  studies=data.studies;
  if(!studies.length){say('No studies found. Open a protocol file from More options.');return}
  $('study').replaceChildren(...studies.map(s=>option(s.id,s.label)));
  $('study').disabled=false;
  const params=locationState();
  const wanted=opened?.study||params.get('study')||data.studio_default;
  $('study').value=studies.some(s=>s.id===wanted)?wanted:data.studio_default;
  choose(opened?.version||params.get('version'),!opened&&params.get('study')===$('study').value);
 }catch{
  if(mine===catalogId)say('Could not load studies. Check that the local app is running.',()=>catalog());
 }
}
function choose(version,fromHistory=false){
 const study=scopedStudy();
 const versions=study.versions;
 $('version').replaceChildren(...versions.map(v=>option(v,'Version '+v)));
 $('version').disabled=false;
 $('version').value=versions.includes(version)?version:versions.at(-1);
 const value=$('version').value;
 scope={study:study.id,version:value,previous:versions[versions.indexOf(value)-1]};
 ++catalogId;
 ++questionId;
 ++saveId;
 graph=draft=answer=tool=selected=family=reviewKey=null;
 main.hidden=true;
 $('question').value='';
 $('question').disabled=$('send').disabled=true;
 $('privacy').hidden=$('ai').hidden=true;
 $('overview').textContent=$('progress').textContent='';
 $('compare').hidden=!scope.previous;
 $('since').textContent=scope.previous?'Changes since '+scope.previous:'';
 $('changes').checked=!!scope.previous&&fromHistory&&locationState().get('since')===scope.previous;
 if(fromHistory)restore();
 remember(true);
 downloads();
 refresh();
}
function downloads(){
 const blocked=draft?.open.filter(o=>o['Blocks reviewed export']==='Yes').length;
 for(const name of ['package','draft','reviewed']){
  const enabled=draft&&(name!=='reviewed'||!blocked);
  if(enabled)$(name).href=name==='package'?url('/package.zip'):url('.xlsx',{scope:name});
  else $(name).removeAttribute('href');
  $(name).setAttribute('aria-disabled',String(!enabled));
 }
 $('blocked').textContent=blocked?'Resolve '+blocked+' open items before downloading the reviewed workbook.':'';
}
async function refresh(message=''){
 const mine=++refreshId, initial=!graph;
 if(initial)say('Reading the protocol and preparing the draft…');
 try{
  const data=await request(url());
  if(mine!==refreshId)return;
  if(!data.available){
   const missing=data.reason.includes('participant library');
   say(missing?'This example has no participant library. Choose a study from a participant kit or start the app with a kit. ':data.reason+' Choose another study or reopen the protocol.');
   if(missing){
    const link=make('a','Explore this example in the full workspace');
    link.href='/workspace';
    $('status').append(link);
   }
   return;
  }
  const result=await request(url('/graph',$('changes').checked?{since:scope.previous}:{}));
  if(mine!==refreshId)return;
  draft=data;
  graph=result;
  nodes=new Map(graph.nodes.map(n=>[n.id,n]));
  main.hidden=false;
  $('send').disabled=$('question').disabled||!!answer?.loading;
  $('partial').hidden=!graph.truncated;
  downloads();
  say(message);
  render();
  if(initial)aiStatus(scope);
 }catch{
  if(mine!==refreshId)return;
  say('Could not load the latest draft. Check the study and version, then try again.',()=>refresh());
 }
}
function render(focus=false){
 if(!graph)return;
 if(selected&&!nodes.has(selected)){
  selected=family=null;
  remember(true);
  say('That row is no longer in the draft. Select another row.');
 }
 if(!Object.hasOwn(families,family))family=null;
 linked=selected?trace(graph.edges,selected):citedRows(answer,graph.nodes);
 pairs=rowLinks(graph.edges,nodes,linked);
 const rows=linked?graph.nodes.filter(n=>linked.has(n.id)):graph.nodes;
 const queue=reviewOrder(draft.items,$('role').value);
 $('guide').textContent=selected?clean(traceGuide(nodes.get(selected),rows.filter(n=>n.id!==selected))):
  linked?'Highlighted rows are cited in the answer.':'Select a row to trace its links.';
 $('overview').textContent=overview(graph.totals,queue.length);
 $('clear').hidden=!(selected||family||reviewKey||answer||tool);
 drawColumns(rows);
 showPanel(rows,queue);
 if(focus){
  $('title').focus({preventScroll:true});
  if(mobile.matches)$('panel').scrollIntoView({block:'start'});
 }
}

// The SVG uses the visible row centres. Discard off-screen endpoints at each scroll.
let pairs, preview, frame;
function redraw(){
 if(!frame)frame=requestAnimationFrame(drawLinks);
}
function drawLinks(){
 frame=null;
 if(!graph||mobile.matches||main.hidden)return;
 const map=$('links').getBoundingClientRect(), points=new Map();
 columnBox.querySelectorAll('.rows').forEach((list,column)=>{
  const box=list.getBoundingClientRect(), top=box.top-map.top;
  for(const row of list.children){
   const y=top+row.offsetTop+row.offsetHeight/2-list.scrollTop;
   if(y>top+box.height)break;
   if(row.dataset.id&&y>=top)points.set(row.dataset.id,{column,x:box.left-map.left,end:box.right-map.left,y,top});
  }
 });
 const paths=linkPaths(pairs,points,!!linked,preview);
 for(const id of ['faint','strong'])$(id).setAttribute('d',paths[id]);
}
function peek(id){
 if(preview===id||linked)return;
 preview=id;
 redraw();
}
const columnBox=$('columns');
columnBox.addEventListener('pointermove',e=>peek(e.target.closest('.node')?.dataset.id));
columnBox.addEventListener('pointerleave',()=>peek());
columnBox.addEventListener('focusin',e=>peek(e.target.dataset.id));
columnBox.addEventListener('focusout',()=>peek());
function applyRole(){
 const role=$('role').value;
 $('columns').querySelectorAll('.column').forEach((section,index)=>{
  section.classList.toggle('focus',columns[index].slice(1).some(k=>relevant(role,k)));
 });
 $('columns').querySelectorAll('.family').forEach(b=>{
  b.classList.toggle('emphasis',relevant(role,b.dataset.kind));
 });
}
function drawColumns(rows){
 preview=null;
 const totals=counts(rows);
 const fullOutputs=answer&&!rows.some(n=>families[n.kind]);
 const outputs=fullOutputs?graph.totals:totals;
 const aiKinds=new Set((fullOutputs?graph.nodes:rows).filter(n=>n.ai).map(n=>n.kind));
 const sections=columns.map(([heading,...kinds],index)=>{
  const section=make('section',null,'column');
  const list=make('div',null,'rows');
  list.id='rows-'+index;
  list.addEventListener('scroll',redraw);
  if(index===0&&linked&&totals.endpoint&&!totals.visit)kinds.reverse();
  const items=index===3?Object.entries(families).map(([kind,label])=>({kind,label,id:'group:'+kind})):
    kinds.flatMap(kind=>ordered(graph.nodes.filter(n=>n.kind===kind),linked));
  const step=button(heading,()=>{
   step.setAttribute('aria-expanded',String(section.classList.toggle('expanded')));
  },'step');
  const expand=!!linked&&rows.some(n=>kinds.includes(n.kind));
  section.classList.toggle('expanded',expand);
  step.setAttribute('aria-expanded',String(expand));
  step.setAttribute('aria-controls',list.id);
  section.append(make('h3',heading),step,list);
  if(!items.length)list.append(make('small','None in this draft.'));
  let lastKind;
  for(const n of items){
   if(index===0&&n.kind!==lastKind)list.append(make('h4',n.kind==='visit'?'Visits':'Endpoints'));
   lastKind=n.kind;
   const group=index===3;
   const active=group?totals[n.kind]>0:linked?.has(n.id);
   const b=button(null,()=>group?select(selected,n.kind):select(n.id),'node '+(group?'family':n.kind));
   b.dataset.id=n.id;
   const name=rowLabel(n);
   b.title=clean(name);
   b.setAttribute('aria-pressed',String(group?family===n.kind||(!family&&nodes.get(selected)?.kind===n.kind):selected===n.id));
   b.classList.toggle('linked',!!linked&&active);
   b.classList.toggle('quiet',!!(linked||group)&&!active);
   if(group)b.dataset.kind=n.kind;
   if(needsDecision(n)){
    const mark=make('i',null,'pending');
    mark.setAttribute('aria-hidden','true');
    b.append(mark);
   }
   b.append(make('span',name,'name'));
   const marks=[];
   if(n.detail?.Form==='New')marks.push('New');
   if(n.ai||(group&&aiKinds.has(n.kind)))marks.push('AI');
   if(n.change)marks.push(n.change==='added'?'Added':'Changed');
   for(const mark of marks)b.append(make('b',mark));
   if(group)b.append(make('strong',outputs[n.kind]));
   b.setAttribute('aria-label',[n.kind==='endpoint'?'Endpoint':null,name,stateText[n.state],...marks,group?String(outputs[n.kind]):null].filter(Boolean).join(', '));
   list.append(b);
  }
  return section;
 });
 $('columns').replaceChildren(...sections);
 applyRole();
 redraw();
}

const formName = oid => oid==='NEW'?'New study form':draft.forms.find(f=>f.oid===oid)?.name||'Unknown form';
const currentForms = item => item.state==='approved'?item.decision.forms:item.forms;
function rowList(items,describe,open){
 const ul=make('ul',null,'list');
 for(const item of items){
  const [name,sub]=describe(item);
  const li=make('li'), b=button(null,()=>open(item));
  b.title=clean(name);
  b.append(make('span',name,'name'));
  if(sub)b.append(make('small',sub,'name'));
  li.append(b);
  ul.append(li);
 }
 return ul;
}
function activityNode(item){
 return sourceNode({kind:'Decision',source:item.key},graph.nodes);
}
function openDecision(i){
 if(i.kind)select(null,null,i.key);
 else select(activityNode(i).id);
}
function showPanel(rows,queue){
 panel.replaceChildren();
 $('panel').scrollTop=0;
 const title=text=>{$('title').textContent=clean(text)};
 const node=nodes.get(selected);
 if(graph.since){
  const changes=graph.unplaced;
  const marked=graph.nodes.filter(n=>n.change);
  const list=[];
  if(changes.length)list.push(make('h3','Changes outside the graph'));
  function showChange(c,id){
   const heading=c.area+' · '+changeText(c.what,nodes);
   const item=make('div',null,'change');
   const name=make('strong',heading);
   if(id){
    const link=button(null,()=>select(id));
    link.append(name);
    item.append(link);
   }else item.append(name);
   item.append(make('small',[c.change==='removed'?'Removed':c.change==='added'?'Added':'Changed',c.aspect].filter(Boolean).join(' · ')),
    make('div','Before: '+changeText(c.before||'—',nodes)),
    make('div','After: '+changeText(c.after||'—',nodes)));
   list.push(item);
  }
  for(const c of changes)showChange(c);
  if(marked.length)list.push(make('h3','Marked in the graph'));
  for(const n of marked)for(const c of n.changes)showChange(c,n.id);
  const group=details('Changes since '+graph.since+' · '+marked.length+' marked, '+changes.length+' other',...list);
  if(!list.length)group.append(make('p','No protocol changes found.'));
  panel.append(group);
 }
 if(answer){
  title('Study answer');
  showAnswer();
 }else if(tool){
  title(tool.name);
  panel.append(tool.view);
 }else if(family){
  const items=rows.filter(n=>n.kind===family);
  title(families[family]+' · '+items.length);
  if(node)panel.append(button('Back to '+short(node.label),()=>select(node.id)));
  if(family==='vendor'&&!node)panel.append(...transfers());
  if(!items.length)panel.append(make('p',node?'No rows link to this selection. Clear the trace to see all outputs.':'There are no rows in this draft.'));
  panel.append(rowList(items,n=>[n.label,n.ai?'AI suggestion':n.detail.Variable||n.detail.Specimen],n=>select(n.id)));
 }else if(node){
  title(node.label);
  if(node.kind==='activity'){
   const item=draft.items.find(i=>!i.kind&&activityNode(i)?.id===selected);
   review(item,queue);
  }else{
   if(node.ai)panel.append(make('strong','AI suggestion · needs review'));
   if(Object.keys(node.detail).length)panel.append(facts(node.detail));
  }
 }else{
  const studyItem=draft.items.find(i=>i.kind&&i.key===reviewKey);
  if(studyItem){
   title(studyItem.activity);
   review(studyItem,queue);
  }else{
   title('Needs your decision');
   const exact=queue.filter(i=>i.bulk_ok);
   if(exact.length){
    panel.append(reviewerField(),decisionButtons(button('Approve '+exact.length+' exact '+(exact.length===1?'match':'matches'),
      ()=>save(exact.map(i=>entry(i,'approve'))),'approve')));
   }
   if(!queue.length)panel.append(make('p',draft.items.length?'All decisions recorded. Select any row to inspect the draft.':'No decisions yet. Open another protocol from More options.'));
   panel.append(rowList(queue,i=>[i.activity,i.state==='stale'?'Review again':i.kind?'Study level':
    (i.bulk_ok?'Exact match · ':'')+(i.forms.map(formName).join(', ')||'Choose a form')],
    openDecision));
  }
 }
 if(node){
  const lines=summary(rows.filter(n=>n.id!==node.id));
  if(lines.length){
   const equivalent=details('Trace summary',...lines.map(line=>make('p',line)));
   equivalent.id='trace-summary';
   panel.append(equivalent);
  }else panel.append(make('p','No explicit links for this row. Clear the trace to explore the draft.'));
 }
}
function decisionButtons(...buttons){
 const actions=make('div',null,'actions'), error=make('p');
 error.id='decision-error';
 error.setAttribute('role','alert');
 for(const b of buttons)b.setAttribute('aria-describedby',error.id);
 actions.append(...buttons,error);
 return actions;
}
function clearError(){
 const invalid=panel.querySelector('[aria-invalid]');
 invalid?.removeAttribute('aria-invalid');
 invalid?.removeAttribute('aria-describedby');
 const error=panel.querySelector('#decision-error');
 if(error)error.textContent='';
}
function invalid(field,message){
 clearError();
 const error=panel.querySelector('#decision-error');
 error.textContent=message;
 field.setAttribute('aria-invalid','true');
 field.setAttribute('aria-describedby',error.id);
 field.focus();
}
panel.addEventListener('input',event=>{
 if(event.target.hasAttribute('aria-invalid'))clearError();
});
function reviewerField(){
 const input=make('input');
 input.id='reviewer';
 input.autocomplete='off';
 input.required=true;
 input.maxLength=160;
 input.value=reviewer;
 input.addEventListener('input',()=>{reviewer=input.value});
 return label('Reviewer name',input);
}
function entry(i,action){
 return {key:i.key,action,dep_hash:i.dep_hash};
}
async function save(items,reason=''){
 if(!reviewer.trim())return invalid($('reviewer'),'Enter your name to record a decision.');
 clearError();
 const mine=++saveId;
 const buttons=[...panel.querySelectorAll('button')];
 buttons.forEach(b=>b.disabled=true);
 say('Saving your decision…');
 try{
  await request(url('/decisions'),{reviewer:reviewer.trim(),reason,items});
  if(mine!==saveId)return;
  await refresh(items.length>1?items.length+' matches approved.':'Decision saved.');
 }catch(e){
  if(mine!==saveId)return;
  if(e.status===409)await refresh('This draft changed. Check the latest suggestion and decide again.');
  else if(e.status===400&&buttons[0]?.isConnected){
   say();
   panel.querySelector('#decision-error').textContent=clean(e.message);
  }else say('Could not save. Check the local app and try again.');
 }finally{
  buttons.forEach(b=>b.disabled=false);
 }
}
function review(i,queue){
 const previous=i.decision;
 if(i.state==='stale'){
  const names=i.changed.map(key=>changedNames[key]).filter(Boolean);
  panel.append(make('p','The decision by '+previous.reviewer+' for version '+previous.version+
    ' needs review. Check the updated '+(names.join(', ')||'suggestion')+'.'));
 }else if(previous){
  panel.append(make('p',stateText[i.state]+' by '+previous.reviewer+'. '+previous.reason));
 }else if(i.prior_version){
  const changed=i.amendment_review==='inputs_changed'?'Relevant details changed':'Relevant details stayed the same';
  panel.append(make('p',changed+' since version '+i.prior_version+'. This version needs a new decision.'));
 }
 if(i.kind){
  panel.append(make('p',i.why),details('Review evidence',...i.evidence.map(e=>make('p',e.text))));
 }else{
  const visits=graph.nodes.filter(n=>n.kind==='visit'&&i.encounters.includes(decodeURIComponent(n.id.slice(6)))).map(n=>n.label);
  const suggested=i.forms.map(f=>f==='NEW'?'New · '+i.new_name:formName(f)).join(', ');
  const evidence=i.evidence.find(e=>e.kind==='Protocol names the form')||
    i.evidence.find(e=>e.kind==='Fields the protocol needs')||i.evidence.find(e=>e.kind==='Library form')||i.evidence[0];
  const text=evidenceText(evidence);
  const story={'Suggested form':suggested||'No form suggested',Evidence:short(text),Match:matchText(i)};
  const visitText=visits.join(', ')||'No scheduled visits';
  story.Visits=short(visitText);
  panel.append(facts(story));
  if(text.length>210)panel.append(details('Full evidence',make('p',text)));
  if(visitText.length>210)panel.append(details('All visits',make('p',visitText)));
  if(i.state==='approved')panel.append(make('p','Approved form · '+currentForms(i).map(f=>f==='NEW'?previous.new_name:formName(f)).join(', ')));
 }
 if(needsDecision(i))decisionEditor(i);
 else{
  const change=button('Change decision',()=>{
   actions.remove();
   decisionEditor(i);
   $('reviewer').focus();
  });
  const actions=make('div',null,'actions');
  actions.append(change);
  if(queue.length)actions.append(button('Next decision',()=>openDecision(reviewOrder(draft.items,$('role').value)[0]),'approve'));
  panel.append(actions);
 }
}
function decisionEditor(i){
 const previous=i.decision, editor=make('div',null,'editor');
 const reason=make('textarea');
 reason.rows=2;
 reason.maxLength=2000;
 let forms=[...currentForms(i)], editing=false, rejecting=false, pick;
 const name=make('input'), log=make('select');
 name.maxLength=80;
 name.value=previous?.new_name||i.new_name;
 log.append(option('','Choose'),option('no','One entry per visit'),option('yes','Repeating entries (log form)'),option('pending','Leave pending'));
 log.value=previous?.new_log||'';
 function edit(){
  clearError();
  editor.replaceChildren();
  if(editing){
   const chosen=make('div',null,'actions');
   pick=make('select');
   for(const oid of forms){
    const remove=button(formName(oid)+' ×',()=>{forms=forms.filter(f=>f!==oid);edit()});
    remove.setAttribute('aria-label','Remove '+formName(oid));
    chosen.append(remove);
   }
   pick.append(option('','Choose a form'),option('NEW','New study form'),...draft.forms.map(f=>option(f.oid,f.name)));
   pick.addEventListener('change',()=>{
    if(pick.value&&!forms.includes(pick.value))forms.push(pick.value);
    edit();
   });
   editor.append(chosen,label('Add a form',pick));
  }
  if(forms.includes('NEW')&&!rejecting)editor.append(label('New form name',name),label('How is this form filled in?',log));
  if(editing||rejecting)editor.append(label('Reason for your decision',reason));
 }
 function decide(action){
  const row=entry(i,action);
  const changed=!i.kind&&(i.forms.length!==forms.length||forms.some(f=>!i.forms.includes(f))||
    (forms.includes('NEW')&&name.value.trim()!==i.new_name));
  if(action==='approve'&&!i.kind){
   if(!forms.length){
    editing=true;
    edit();
    return invalid(pick,'Add at least one form before approving.');
   }
   row.forms=forms;
   if(forms.includes('NEW')){
    rejecting=false;
    edit();
    if(!name.value.trim())return invalid(name,'Enter the new form name.');
    if(!log.value)return invalid(log,'Choose how the new form is filled in.');
    row.new_name=name.value;
    row.new_log=log.value;
   }
  }
  if((action==='reject'||changed)&&!reason.value.trim()){
   rejecting=action==='reject';
   editing=!rejecting;
   edit();
   return invalid(reason,'Give a reason to change or reject the suggestion, then confirm your decision.');
  }
  save([row],reason.value);
 }
 const buttons=[button('Approve',()=>decide('approve'),'approve')];
 if(!i.kind)buttons.push(button('Change form',()=>{editing=true;rejecting=false;edit()}));
 buttons.push(button('Reject',()=>decide('reject'),'reject'));
 edit();
 panel.append(reviewerField(),editor,decisionButtons(...buttons));
}

function showAnswer(){
 if(answer.loading){panel.append(make('p','Looking through the study…'));return}
 for(const sentence of answer.sentences||[]){
  panel.append(make('p',sentence.text+' '+sentence.sources.map(n=>'['+n+']').join('')));
 }
 if(answer.note)panel.append(make('p',answer.note));
 if(answer.removed)panel.append(make('small','Statements without supporting passages were left out.'));
 if(!answer.passages?.length)return;
 const ol=make('ol');
 for(const p of answer.passages){
  const source=sourceNode(p,graph.nodes), li=make('li');
  li.append(source?button(source.label,()=>select(source.id)):make('strong',p.title),make('p',p.text));
  ol.append(li);
 }
 panel.append(make('h3',answer.sentences?.length?'Sources':'Matching passages'),ol);
}
$('ask').addEventListener('submit',async event=>{
 event.preventDefault();
 const mine=++questionId;
 $('send').disabled=true;
 selected=family=reviewKey=tool=null;
 remember();
 answer={loading:true};
 say();
 render(true);
 try{
  const data=await request(url('/ask'),{question:$('question').value});
  if(mine!==questionId)return;
  answer=data;
 }catch{
  if(mine!==questionId)return;
  answer={note:'Could not answer that question. Try a visit or form name.'};
 }
 $('send').disabled=false;
 render();
 say('Study answer ready.');
});

// Vendor transfers in the words a data manager and a vendor would both use.
function transfers(){
 const {columns:names,rows}=draft.tables.DTA_Summary;
 return rows.map(row=>{
  const {DTAID:id,'Vendor data':vendor,'Review State':state,...rest}=Object.fromEntries(names.map((n,i)=>[n,row[i]]));
  return details(vendor,facts(Object.fromEntries(Object.entries(rest).filter(([,v])=>v))));
 });
}

const outputNames={Visits:'Visits',Form_by_Visit:'Form-by-visit list',Occurrences:'Scheduled forms',Forms:'eCRF forms',Fields:'eCRF fields',
 Codelists:'Codelists',Form_Templates:'CDASH fields',EditChecks:'Edit checks',TestCases:'Test cases',Endpoints:'Endpoints',DMP_Items:'Data management plan',
 ReviewReports:'Reports',SDTM_Datasets:'SDTM datasets',SDTM_Variables:'SDTM variables',SDTM_Codelists:'SDTM codelists',SDTM_TA:'Trial arms',SDTM_TE:'Trial elements',
 SDTM_TV:'Trial visits',SDTM_TI:'Trial eligibility criteria',SDTM_TS:'Trial summary',DTA_Summary:'Vendor transfer summary',DTA_Study:'Vendor transfer study details',DTA_Concepts:'Vendor tests',
 DTA_Visit_Map:'Vendor visit map',DTA_Requirements:'Vendor transfer requirements',DTA_Variables:'Vendor transfer variables',DTA_Reconciliation:'Vendor checks',
 DTA_Conversions:'Unit conversions'};
function openTool(name){
 selected=family=reviewKey=answer=null;
 ++questionId;
 remember();
 say();
 const view=make('div',null,'editor');
 tool={name,view};
 render(true);
 return view;
}
function numberField(text,value){
 const input=make('input');
 input.type='number';
 input.required=true;
 input.value=value??'';
 return [label(text,input),()=>input.valueAsNumber];
}
function pickField(text,rows){
 const select=make('select');
 select.append(...rows.map(r=>option(r.id,r.label)));
 return [label(text,select),()=>select.value,select];
}
$('try').addEventListener('click',async()=>{
 const view=openTool('Try a change'), where=scope;
 view.append(make('p','See what a protocol change would affect. Nothing is saved.'));
 let choices;
 try{choices=await request(url('/what-if'))}
 catch{view.append(make('p','Could not load the choices. Close this and try again.'));return}
 if(where!==scope)return;
 const [kindLabel,kind,kindSelect]=pickField('What would change?',Object.entries(choices.kinds).map(([id,text])=>({id,label:text})));
 const fields=make('div',null,'editor'), result=make('div',null,'editor');
 result.setAttribute('aria-live','polite');
 const visitRow=id=>{
  const {columns:names,rows}=draft.tables.Visits;
  const row=rows.find(r=>r[names.indexOf('USDM Encounter ID')]===id)||[];
  return ['TargetDay','WindowBefore(days)','WindowAfter(days)'].map(n=>row[names.indexOf(n)]);
 };
 let edit;
 function show(){
  result.replaceChildren();
  if(kind()==='participants'){
   const [field,count]=numberField('Planned participants');
   fields.replaceChildren(field);
   edit=()=>({count:count()});
  }else if(kind()==='visit'){
   const fixed=choices.visits.filter(v=>visitRow(v.id)[0]!=null);
   const [visitLabel,visit,select]=pickField('Visit',fixed), days=make('div',null,'days');
   const load=()=>{
    const [day,before,after]=visitRow(visit());
    const [a,getDay]=numberField('Study day',day), [b,getBefore]=numberField('Days before',before??0), [c,getAfter]=numberField('Days after',after??0);
    days.replaceChildren(a,b,c);
    edit=()=>({id:visit(),day:getDay(),before:getBefore(),after:getAfter()});
   };
   select.addEventListener('change',load);
   fields.replaceChildren(visitLabel,days);
   load();
  }else if(kind()==='endpoint'){
   const [a,endpoint]=pickField('Endpoint',choices.endpoints), [b,visit]=pickField('Move its last assessment to',choices.visits);
   fields.replaceChildren(a,b);
   edit=()=>({id:endpoint(),visit:visit()});
  }else{
   const [a,change]=pickField('Add or remove',[{id:'add',label:'Add'},{id:'remove',label:'Remove'}]);
   const [b,activity]=pickField('Activity',choices.activities), [c,visit]=pickField('Visit',choices.visits);
   fields.replaceChildren(a,b,c);
   edit=()=>({id:activity(),visit:visit(),change:change()});
  }
 }
 kindSelect.addEventListener('change',show);
 show();
 const run=button('Show what changes',async()=>{
  run.disabled=true;
  result.replaceChildren(make('p','Rebuilding the drafts…'));
  const {source_sha256,basis_sha256}=choices, body={source_sha256,basis_sha256,edit:{kind:kind(),...edit()}};
  try{
   const plan=await request(url('/what-if'),body);
   const teams=Map.groupBy?Map.groupBy(plan.output_changes,c=>c.team):plan.output_changes.reduce((m,c)=>m.set(c.team,[...(m.get(c.team)||[]),c]),new Map());
   const parts=[make('h3',plan.change)];
   if(!teams.size)parts.push(make('p','No output changes.'));
   for(const [team,changes] of teams){
    const list=make('ul');
    for(const c of changes)list.append(make('li',(outputNames[c.output]||c.output)+': '+
     ['added','removed','changed'].filter(k=>c[k]).map(k=>c[k]+' '+k).join(', ')));
    parts.push(make('strong',team||'Study team'),list);
   }
   const again=plan.look_again||[];
   if(again.length){
    const list=make('ul');
    for(const r of again)list.append(make('li',(outputNames[r.output]||r.output)+': '+r.id+' ('+r.endpoints.join(', ')+'). '+r.text));
    parts.push(make('strong','Check again: same wording, but they depend on this endpoint'),list);
   }
   const download=button('Download the changed drafts',async()=>{
    download.disabled=true;
    try{
     const response=await fetch(url('/what-if/package.zip'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
     if(!response.ok)throw Error();
     const link=make('a');
     link.href=URL.createObjectURL(await response.blob());
     link.download='HYPOTHETICAL_'+where.study+'_V'+where.version+'_study-package.zip';
     link.click();
     setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    }catch{say('Could not build the changed drafts. Try again.')}
    download.disabled=false;
   });
   if(teams.size)parts.push(download);
   result.replaceChildren(...parts);
  }catch(e){
   result.replaceChildren(make('p',e.status===400?e.message:'Could not try this change. Check each value and try again.'));
  }
  run.disabled=false;
 },'approve');
 view.append(kindLabel,fields,run,result);
});
$('versus').addEventListener('click',()=>{
 const view=openTool('Compare studies');
 const others=studies.filter(s=>s.id!==scope.study&&s.source!=='synthetic').map(s=>({id:s.id,label:s.label}));
 if(!others.length){view.append(make('p','Open a second study to compare.'));return}
 const [field,other]=pickField('Compare '+scope.study+' with',others), result=make('div',null,'editor');
 result.setAttribute('aria-live','polite');
 const run=button('Compare',async()=>{
  run.disabled=true;
  result.replaceChildren(make('p','Building both drafts…'));
  const id=other(), version=studies.find(s=>s.id===id).versions.at(-1);
  try{
   const data=await request(url('/compare',{other:id,other_version:version}));
   result.replaceChildren(...data.parts.map(p=>{
    const lists=[['In both',p.shared],['Only '+scope.study,p.left],['Only '+id,p.right],['Check by hand',[...new Set(p.ambiguous)]]].filter(([,rows])=>rows.length);
    return details(p.part+' · '+(p.shared.length||!p.ambiguous.length?p.shared.length+' shared':'check by hand'),...(lists.length?lists.map(([name,rows])=>details(name+' · '+rows.length,...rows.map(r=>make('p',r)))):[make('p','None in either study.')]));
   }));
  }catch{result.replaceChildren(make('p','Could not compare these studies. Try again.'))}
  run.disabled=false;
 },'approve');
 view.append(field,run,result);
});

async function aiStatus(where,start=false,watching=false){
 if(where!==scope)return;
 $('build').disabled=true;
 try{
  const job=await request(url('/ai'),start?{}:undefined);
  if(where!==scope)return;
  $('question').disabled=false;
  $('send').disabled=!!answer?.loading;
  if(!job.available)return;
  $('host').textContent=job.host;
  $('ai').hidden=$('privacy').hidden=false;
  const running=job.state==='running';
  $('build').disabled=running;
  const step=job.steps.find(s=>s.total===null||s.done<s.total);
  const meter=$('meter');
  meter.hidden=!(running&&step?.total);
  if(!meter.hidden){
   meter.max=step.total;
   meter.value=step.done;
  }
  const progress=step?step.name+(step.total?' · '+step.done+' of '+step.total:'…'):'Finishing…';
  $('progress').textContent=running?progress:({idle:'',done:'Suggestions ready for review.',partial:'Some suggestions are missing. Run again to retry.',failed:'Build stopped. Try again.'}[job.state]);
  if(running)setTimeout(()=>aiStatus(where,false,true),2000);
  else if(start||watching)await refresh();
 }catch{
  if(where!==scope)return;
  if(watching){
   $('meter').hidden=true;
   $('progress').textContent='Reconnecting…';
   setTimeout(()=>aiStatus(where,false,true),2000);
  }else{
   $('build').disabled=false;
   if(start)say('Could not start the build. Check the app and try again.');
   else say('Could not check whether AI is on. Retry to enable questions.',()=>aiStatus(where));
  }
 }
}
$('build').addEventListener('click',()=>aiStatus(scope,true));
$('open').addEventListener('click',()=>{
 $('menu').open=false;
 $('file').click();
});
$('file').addEventListener('change',async()=>{
 const file=$('file').files[0], where=scope;
 if(!file)return;
 $('file').value='';
 $('open').disabled=true;
 say('Reading the protocol…');
 try{
  const opened=await request(path+'/protocol',file);
  if(where===scope)await catalog(opened);
 }catch(e){
  if(where===scope)say(e.status===400?e.message:'Could not open this protocol. Choose a USDM JSON file and check that the app has a participant kit.');
 }finally{$('open').disabled=false}
});
document.addEventListener('click',event=>{
 if(!$('menu').contains(event.target)||event.target.closest('a'))$('menu').open=false;
});
$('study').addEventListener('change',()=>choose());
$('version').addEventListener('change',()=>choose($('version').value));
$('changes').addEventListener('change',()=>{remember();refresh()});
$('role').addEventListener('change',()=>{
 applyRole();
 if(!selected&&!family&&!answer&&!tool&&!reviewKey)showPanel(graph.nodes,reviewOrder(draft.items,$('role').value));
});
$('clear').addEventListener('click',()=>select());
document.addEventListener('keydown',event=>{
 if(event.key!=='Escape')return;
 if($('menu').open)$('menu').open=false;
 else if(graph)select();
});
window.addEventListener('hashchange',()=>{
 const params=locationState();
 const study=params.get('study'), version=params.get('version');
 if(!scope)return;
 if(studies.some(s=>s.id===study)&&(study!==scope.study||version!==scope.version)){
  $('study').value=study;
  choose(version,true);
  return;
 }
 restore();
 ++questionId;
 $('send').disabled=$('question').disabled;
 const compare=!!scope.previous&&params.get('since')===scope.previous;
 if(compare!==$('changes').checked){
  $('changes').checked=compare;
  refresh();
 }else render();
});
new ResizeObserver(redraw).observe($('map'));
catalog();
