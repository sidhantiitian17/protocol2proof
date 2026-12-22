/* Values, form fields and test cases a person supplies. All text is written with textContent. */
import {make} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
export const isOpen=v=>v.state!=='filled';
/* Only what changed is sent, so an untouched answer keeps its original name and date. */
export const changedValues=(items,read)=>items.map(i=>({i,value:read(i.key).trim()})).filter(({i,value})=>value!==i.value||(i.state==='confirm'&&value)).map(({i,value})=>({key:i.key,basis:i.basis,value}));
/* Open cells that have a proposal. A proposal is a suggestion until a person saves it. */
export const proposed=items=>items.filter(v=>v.proposal&&!v.value);
export function parseFields(text,types){
 return text.split('\n').map(l=>l.trim()).filter(Boolean).map(l=>{const [q,kind='text',choices='']=l.split('|').map(x=>x.trim());return [q,types.find(t=>t===kind.toLowerCase())??kind,choices.split(';').map(x=>x.trim()).filter(Boolean)]});
}
export const fieldLines=fields=>fields.map(([q,k,c])=>[q,k,...(c.length?[c.join('; ')]:[])].join(' | ')).join('\n');
let scope=null,after=null,data=null,wired=false,run=0;
const say=text=>{$('values-status').textContent=text};
const url=()=>'/api/study-draft/values?'+new URLSearchParams({study:scope.study,version:scope.version});

export function setValueScope(next,refresh){
 scope=next;after=refresh;data=null;run++;if(!wired){wired=true;$('values').addEventListener('toggle',refreshValues);$('group').addEventListener('change',()=>{say('');draw()});$('values-form').addEventListener('submit',save);$('value-review').addEventListener('click',confirmValues)}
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
  form.append(input(`${v.field}: ${v.label}`,[v.current&&'Library text: '+v.current,v.proposal&&!v.value&&'Proposed: '+v.proposal+'.',v.format&&'Use '+v.format+'.',v.state==='confirm'?'The protocol changed since this was entered. Save to confirm it.':by(v.entered)].filter(Boolean).join(' '),c));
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
 if(kind==='v'){const open=proposed(data.values.filter(x=>x.group===id));if(open.length){const b=make('button',`Fill in ${open.length} ${open.length===1?'proposal':'proposals'}`,{type:'button',class:'secondary'});b.addEventListener('click',()=>{let n=0;for(const v of open){const c=[...form.querySelectorAll('input')].find(i=>i.dataset.key===v.key);if(!c.value.trim()){c.value=v.proposal;n++}}say(`${n} filled in, not saved. Check each one, then save.`)});form.append(b,document.createTextNode(' '))}}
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

async function confirmValues(){
 if(!data||!scope)return;
 const here=run,token=data.review_token,reviewer=$('reviewer').value,reason=$('value-reason').value;
 if(!reviewer.trim()||!reason.trim())return say('Enter the reviewer name and a reason.');
 try{const r=await fetch('/api/study-draft/values/review?'+new URLSearchParams({study:scope.study,version:scope.version}),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,reviewer,reason})});const got=await r.json();if(here!==run)return;if(!r.ok)throw Error(got.detail||'Not reviewed.');await refreshValues();say('Supplied value snapshot reviewed for this version only.');}catch(e){if(here===run)say(e.message)}
}
