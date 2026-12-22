// Local workspace only. Preview hashes identify calculations, not versions or approvals.
import {renderLineage} from './draft-lineage-scoped.js';
const $=id=>document.getElementById('draft-'+id);
const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e};
const opt=(id,text)=>{const o=node('option',text);o.value=id;return o};
let current=null,epoch=0,options=null,wired=false,requests=0,traceSeq=0,compareSeq=0;
const shape={participants:['count'],visit:['id','day','before','after'],endpoint:['id','visit'],activity:['id','visit','change']};
export function editPayload(pin,basis,kind,vals){
 if(!Object.hasOwn(shape,kind))throw Error('Unknown edit');
 const edit={kind};
 for(const k of shape[kind]){
  const v=vals[k];if(v==null||String(v).trim()==='')throw Error('Complete every field');
  if(['count','day','before','after'].includes(k)){if(!/^-?\d+$/.test(String(v))||!Number.isSafeInteger(Number(v)))throw Error('Use whole numbers');edit[k]=Number(v)}else edit[k]=String(v);
 }
 return {source_sha256:pin,basis_sha256:basis,edit};
}
export const comparisonText=p=>p.part+': '+p.shared.length+' shared identifiers, '+p.left.length+' only here, '+p.right.length+' only there, '+p.ambiguous.length+' unresolved';
async function call(path,extra={},body){
 const res=await fetch('/api/study-draft/'+path+'?'+new URLSearchParams({...current,...extra}),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
 const v=await res.json();if(!res.ok)throw Error(typeof v.detail==='string'?v.detail:'Request declined');return v;
}
function params(){
 const box=$('plan-fields'),kind=$('plan-kind').value;box.replaceChildren();
 const captions={count:'Planned participants',day:'Nominal day',before:'Days before',after:'Days after',id:kind==='visit'?'Visit':kind==='endpoint'?'Endpoint':'Activity',visit:'Target visit',change:'Schedule change'};
 for(const k of shape[kind]||[]){
  const label=node('label',captions[k]);let control;
  const choices=k==='id'?options[kind==='visit'?'visits':kind==='endpoint'?'endpoints':'activities']:k==='visit'?options.visits:k==='change'?[{id:'add',label:'Add'},{id:'remove',label:'Remove'}]:null;
  if(choices){control=document.createElement('select');control.append(...choices.map(r=>opt(r.id,r.label+' ('+r.id+')')))}else{control=document.createElement('input');control.type='number';control.step=1}
  control.name=k;control.required=true;label.append(control);box.append(label);
 }
}
async function load(){
 const mine=epoch;try{
  const [v,list]=await Promise.all([call('what-if'),fetch('/api/studies').then(r=>r.json())]);if(mine!==epoch)return;
  options=v;$('plan-kind').replaceChildren(...Object.entries(v.kinds).map(([k,t])=>opt(k,t)));params();
  $('trace-activity').replaceChildren(...v.activities.map(r=>opt(r.id,r.label+' ('+r.id+')')));
  const others=list.studies.filter(s=>s.id!==current.study&&s.source!=='synthetic').flatMap(s=>s.versions.map(ver=>opt(JSON.stringify([s.id,ver]),s.label+' · '+ver)));
  $('compare-other').replaceChildren(...others);$('compare-go').disabled=!others.length;$('plan-go').disabled=false;
 }catch(e){if(mine===epoch)$('plan-result').textContent=e.message}
}
async function plan(evt){
 evt.preventDefault();if(!options)return;const mine=epoch,req=++requests;
 try{const values=Object.fromEntries(new FormData(evt.currentTarget));const r=await call('what-if',{},editPayload(options.source_sha256,options.basis_sha256,$('plan-kind').value,values));
 if(mine!==epoch||req!==requests)return;
 $('plan-result').replaceChildren(node('strong',r.change),node('p','Simulation only. No version saved; no decisions or values carried.'),...r.output_changes.map(o=>node('p',o.output+': '+o.added+' added, '+o.changed+' changed, '+o.removed+' removed.')));
 if(!r.output_changes.length)$('plan-result').append(node('p','No difference in these generated output rows.'));
 }catch(e){if(mine===epoch&&req===requests)$('plan-result').textContent=e.message}
}
async function trace(){const mine=epoch,req=++traceSeq;
 try{const g=await call('lineage',{activity_id:$('trace-activity').value,scope:$('trace-scope').value});
 if(mine===epoch&&req===traceSeq)renderLineage($('trace-result'),g);
 }catch(e){if(mine===epoch&&req===traceSeq)$('trace-result').textContent=e.message}}
async function compare(){const mine=epoch,req=++compareSeq;
 try{const [other,other_version]=JSON.parse($('compare-other').value),r=await call('compare',{other,other_version});
 if(mine===epoch&&req===compareSeq)$('compare-result').replaceChildren(node('p',r.scope),...r.parts.map(p=>node('p',comparisonText(p))));
 }catch(e){if(mine===epoch&&req===compareSeq)$('compare-result').textContent=e.message}}
export function setPreviewScope(scope){
 current={study:scope.study,version:scope.version};++epoch;options=null;
 if(!wired){wired=true;$('plan-tools').addEventListener('toggle',()=>{if($('plan-tools').open&&!options)load()});$('plan-kind').addEventListener('change',()=>{++requests;$('plan-result').replaceChildren();params()});$('plan-form').addEventListener('submit',plan);$('plan-fields').addEventListener('input',()=>{++requests;$('plan-result').replaceChildren()});for(const id of ['trace-scope','trace-activity'])$(id).addEventListener('change',()=>{++traceSeq;$('trace-result').replaceChildren()});$('compare-other').addEventListener('change',()=>{++compareSeq;$('compare-result').replaceChildren()});$('trace-go').addEventListener('click',trace);$('compare-go').addEventListener('click',compare)}
 $('plan-tools').open=false;$('plan-go').disabled=true;$('compare-go').disabled=true;
 for(const id of ['plan-kind','plan-fields','plan-result','trace-activity','trace-result','compare-other','compare-result'])$(id).replaceChildren();
}
