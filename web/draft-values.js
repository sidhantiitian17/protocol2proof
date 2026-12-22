/* Values, form fields and test cases a person supplies. All text is written with textContent. */
import {make} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
export const isOpen=v=>v.state!=='filled';
/* Only what changed is sent, so an untouched answer keeps its original name and date. */
export const changedValues=(items,read)=>items.map(i=>({i,value:read(i.key).trim()})).filter(({i,value})=>value!==i.value||(i.state==='confirm'&&value)).map(({i,value})=>({key:i.key,basis:i.basis,value}));
export function parseFields(text,types){
 return text.split('\n').map(l=>l.trim()).filter(Boolean).map(l=>{const [q,kind='text',choices='']=l.split('|').map(x=>x.trim());return [q,types.find(t=>t===kind.toLowerCase())??kind,choices.split(';').map(x=>x.trim()).filter(Boolean)]});
}
export const fieldLines=fields=>fields.map(([q,k,c])=>[q,k,...(c.length?[c.join('; ')]:[])].join(' | ')).join('\n');
let scope=null,after=null,data=null,wired=false,run=0;
const say=text=>{$('values-status').textContent=text};
const url=()=>'/api/study-draft/values?'+new URLSearchParams({study:scope.study,version:scope.version});

export function setValueScope(next,refresh){
 scope=next;after=refresh;data=null;run++;if(!wired){wired=true;$('values').addEventListener('toggle',refreshValues);$('group').addEventListener('change',()=>{say('');draw()});$('values-form').addEventListener('submit',save);$('sheet-check').addEventListener('click',checkSheet);$('sheet-save').addEventListener('click',saveSheet);$('sheet-file').addEventListener('change',clearSheet);$('value-review').addEventListener('click',confirmValues)}
 clearSheet();$('sheet-file').value='';$('sheet-get').href='/api/study-draft/values.xlsx?'+new URLSearchParams({study:next.study,version:next.version});
 $('value-review').disabled=true;$('value-reviewed-state').textContent='';$('value-reason').value='';$('values').open=false;$('group').replaceChildren();$('values-form').replaceChildren();say('');
}
export async function refreshValues(){
 if(!$('values').open)return;const mine=++run;
 try{const r=await fetch(url());const body=await r.json();if(!r.ok)throw Error(body.detail??'HTTP '+r.status);if(mine!==run)return;data=body;$('value-review').disabled=!body.has_value_events||body.reviewed_values;$('value-reviewed-state').textContent=body.reviewed_values?'Current snapshot reviewed locally.':'Current values are not reviewed.';
  const keep=$('group').value,groups=[...new Set(data.values.map(v=>v.group))],count=g=>data.values.filter(v=>v.group===g&&isOpen(v)).length;
  const options=groups.map(g=>['v|'+g,`${g} (${count(g)} open)`]);
  for(const f of data.forms)options.push(['f|'+f.key,`Fields for ${f.name}${f.fields.length?'':' (open)'}`]);
  if(data.checks.length)options.push(['c|',`Edit check test cases (${data.checks.filter(c=>!c.cases.length).length} open)`]);
  $('group').replaceChildren(...options.map(([v,t])=>make('option',t,{value:v})));if(options.some(([v])=>v===keep))$('group').value=keep;
  $('group').disabled=!options.length;if(!options.length)say('Nothing to fill in.');draw();
 }catch(e){if(mine===run)say('Could not load the values ('+e.message+').')}
}
const by=e=>e?`Entered by ${e.reviewer} for version ${e.version}.`:'';
function input(label,hint,control){const l=make('label',label);if(hint)l.append(make('small',hint));l.append(control);return l}
function draw(){
 const form=$('values-form'),[kind,...rest]=$('group').value.split('|'),id=rest.join('|');form.replaceChildren();if(!data||!$('group').value)return;
 if(kind==='v')for(const v of data.values.filter(x=>x.group===id)){
  const c=make('input',null,{maxlength:v.max,autocomplete:'off'});c.value=v.value;c.dataset.key=v.key;
  form.append(input(`${v.field}: ${v.label}`,[v.current&&'Library text: '+v.current,v.format&&'Use '+v.format+'.',v.state==='confirm'?'The protocol changed since this was entered. Save to confirm it.':by(v.entered)].filter(Boolean).join(' '),c));
 }
 if(kind==='f'){const f=data.forms.find(x=>x.key===id),t=make('textarea',null,{rows:8,id:'draft-field-lines'});t.value=fieldLines(f.fields);
  form.append(input(`Fields for ${f.name}`,`One field per line: question | type | choices. Types: ${data.types.join(', ')}. Separate choices with a semicolon. ${by(f.entered)}`,t))}
 if(kind==='c'){
  const pick=make('select',null,{id:'draft-check'}),box=make('div');pick.append(...data.checks.map(c=>make('option',`${c.cases.length?'Done · ':''}${c.id}: ${c.logic}`.slice(0,140),{value:c.key})));
  const next=data.checks.find(c=>!c.cases.length);if(next)pick.value=next.key;
  const show=()=>{const c=data.checks.find(x=>x.key===pick.value),rows=[...c.cases];while(rows.length<3)rows.push(['','','']);
   box.replaceChildren(make('p',c.logic),make('p','Query text: '+(c.message??''),{class:'hint'}),...rows.map((r,n)=>{const d=make('div',null,{class:'draft-case'}),res=c.results.length?make('select'):make('input',null,{maxlength:200});res.append(...c.results.map(x=>make('option',x,{value:x})));
    const name=make('input',null,{maxlength:80}),given=make('input',null,{maxlength:200});name.value=r[0];given.value=r[1];res.value=r[2]||(c.results[n?1:0]??'');d.append(input(`Case ${n+1}`,'',name),input('Input','',given),input('Expected','',res));return d}))};
  pick.addEventListener('change',show);form.append(input('Edit check','',pick),box);show();
 }
 form.append(make('button','Save',{type:'submit',class:'primary'}));
}
async function save(event){
 event.preventDefault();const form=$('values-form'),[kind,...rest]=$('group').value.split('|'),id=rest.join('|');let values;
 if(kind==='v')values=changedValues(data.values.filter(x=>x.group===id),key=>[...form.querySelectorAll('input')].find(i=>i.dataset.key===key).value);
 if(kind==='f'){const f=data.forms.find(x=>x.key===id);values=[{key:f.key,basis:f.basis,fields:parseFields($('field-lines').value,data.types)}]}
 if(kind==='c'){const c=data.checks.find(x=>x.key===$('check').value);values=[{key:c.key,basis:c.basis,cases:[...form.querySelectorAll('.draft-case')].map(d=>[...d.querySelectorAll('input,select')].map(x=>x.value.trim())).filter(r=>r[0]||r[1])}]}
 if(!values.length){say('Nothing has changed.');return}
 const button=form.querySelector('button[type=submit]');button.disabled=true;
 try{const r=await fetch(url(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:data.revision,reviewer:$('reviewer').value,values})}),body=await r.json().catch(()=>({}));
  if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The values were not saved.');await after();say(`${values.length} saved. Outputs updated.`);
 }catch(e){say(e.message)}finally{button.disabled=false}
}

const XLSX='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const sheetUrl=(extra={})=>'/api/study-draft/values/worksheet?'+new URLSearchParams({study:scope.study,version:scope.version,...extra});
/* A plain account of what a filled worksheet would change. */
export function worksheetSummary(r){
 const parts=Object.entries(r.counts).map(([k,n])=>`${k}: ${n}`);
 return r.ready?`${r.ready} new ${r.ready===1?'answer':'answers'} from ${r.reviewer} (${parts.join(', ')}).`:`Nothing new to save from ${r.reviewer}.`;
}
let checked=null;
function clearSheet(){checked=null;$('sheet-save').hidden=true;$('sheet-result').replaceChildren()}
async function sendSheet(file,extra){
 const r=await fetch(sheetUrl(extra),{method:'POST',headers:{'Content-Type':XLSX},body:file}),body=await r.json().catch(()=>({}));
 if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The worksheet could not be read.');return body;
}
async function checkSheet(){
 const file=$('sheet-file').files[0],box=$('sheet-result');clearSheet();if(!file){box.append(make('p','Choose a filled worksheet first.'));return}
 const here=scope,button=$('sheet-check');button.disabled=true;
 try{const r=await sendSheet(file,{});if(here!==scope)return;box.append(make('p',worksheetSummary(r)));
  if(r.refused.length){const ul=make('ul');ul.append(...r.refused.map(x=>make('li',`${x.where}: ${x.why}`)));box.append(make('p',`${r.refused.length} will be left out:`),ul)}
  if(r.ready){checked={file,revision:r.revision};$('sheet-save').textContent=`Save ${r.ready} ${r.ready===1?'answer':'answers'}`;$('sheet-save').hidden=false}
 }catch(e){if(here===scope)box.append(make('p',e.message))}finally{button.disabled=false}
}
async function saveSheet(){
 if(!checked)return;const {file,revision}=checked,button=$('sheet-save');button.disabled=true;
 try{const r=await sendSheet(file,{save:true,revision});clearSheet();$('sheet-file').value='';await after();$('sheet-result').append(make('p',`${r.recorded} saved from ${r.reviewer}. Confirm the supplied values below before a reviewed export.`));
 }catch(e){$('sheet-result').append(make('p',e.message))}finally{button.disabled=false}
}
async function confirmValues(){
 if(!data||!scope)return;
 const here=run,token=data.review_token,reviewer=$('reviewer').value,reason=$('value-reason').value;
 if(!reviewer.trim()||!reason.trim())return say('Enter the reviewer name and a reason.');
 try{const r=await fetch('/api/study-draft/values/review?'+new URLSearchParams({study:scope.study,version:scope.version}),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,reviewer,reason})});const got=await r.json();if(here!==run)return;if(!r.ok)throw Error(got.detail||'Not reviewed.');await refreshValues();say('Supplied value snapshot reviewed for this version only.');}catch(e){if(here===run)say(e.message)}
}
