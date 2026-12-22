/* Hypothetical changes. The server drafts the study again under a what-if version. */
import {make,draftData} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
const KINDS=[['visit','Change a visit day or window'],['endpoint','Move an endpoint to another visit'],['activity','Add or remove an activity at a visit'],['participants','Change the number of participants']];
let scope=null,wired=false,subjects=[];
export const column=(t,name)=>t.columns.indexOf(name);
export function visitValues(t,id){const r=t.rows.find(r=>r[column(t,'USDM Encounter ID')]===id);return r&&{day:r[column(t,'TargetDay')],before:r[column(t,'WindowBefore(days)')],after:r[column(t,'WindowAfter(days)')]}}
export function bodyOf(kind,get){
 const whole=k=>get(k).trim()===''?null:Number(get(k));
 return {visit:()=>({kind,id:get('id'),day:whole('day'),before:whole('before'),after:whole('after')}),endpoint:()=>({kind,id:get('id'),visit:get('visit')}),
  activity:()=>({kind,id:get('id'),visit:get('visit'),change:get('change')}),participants:()=>({kind,count:whole('count')})}[kind]();
}
export function setWhatIfScope(next){scope=next;subjects=[];$('whatif-status').textContent='';$('whatif-form').replaceChildren();if(!wired){wired=true;$('whatif-form').addEventListener('submit',send)}}
export async function openWhatIf(){
 if(!scope||subjects.length||!draftData())return;try{const r=await fetch('/api/study-draft/impact?'+new URLSearchParams(scope));if(!r.ok)throw Error('HTTP '+r.status);subjects=(await r.json()).subjects;draw('visit')}catch(e){$('whatif-status').textContent='The choices could not be loaded ('+e.message+').'}
}
const field=(text,control,name)=>{control.name=name;const l=make('label',text);l.append(control);return l};
const choose=(kind,keep=()=>true)=>{const s=make('select');s.append(...subjects.filter(x=>x.kind===kind&&keep(x)).map(x=>make('option',x.label.slice(0,120),{value:x.id})));return s};
const number=(min,max,value)=>{const i=make('input',null,{type:'number',min,max,step:1,required:''});if(value!=null)i.value=value;return i};
function draw(kind){
 const form=$('whatif-form'),what=make('select'),visits=draftData().tables.Visits;what.append(...KINDS.map(([v,t])=>make('option',t,{value:v})));what.value=kind;what.addEventListener('change',()=>draw(what.value));form.replaceChildren(field('Change',what,'kind'));
 if(kind==='visit'){const s=choose('visit',x=>{const v=visitValues(visits,x.id);return v&&v.day!=null&&v.before!=null}),day=number(-999,9999),before=number(0,365),after=number(0,365),fill=()=>{const v=visitValues(visits,s.value);day.value=v?.day??'';before.value=v?.before??'';after.value=v?.after??''};s.addEventListener('change',fill);form.append(field('Visit',s,'id'),field('Study day',day,'day'),field('Days allowed before',before,'before'),field('Days allowed after',after,'after'));fill()}
 if(kind==='endpoint')form.append(field('Endpoint',choose('endpoint'),'id'),field('New visit',choose('visit'),'visit'));
 if(kind==='activity'){const c=make('select');c.append(make('option','Add',{value:'add'}),make('option','Remove',{value:'remove'}));form.append(field('Add or remove',c,'change'),field('Activity',choose('activity'),'id'),field('Visit',choose('visit'),'visit'))}
 if(kind==='participants')form.append(field('Planned participants',number(1,1000000),'count'));
 form.append(make('button','Draft the study with this change',{type:'submit',class:'primary'}));
}
async function send(event){
 event.preventDefault();const form=$('whatif-form'),b=form.querySelector('button'),status=$('whatif-status');b.disabled=true;status.textContent='Drafting the study again…';
 try{const r=await fetch('/api/study-draft/what-if?'+new URLSearchParams(scope),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(bodyOf(form.elements.kind.value,k=>form.elements[k].value))}),body=await r.json().catch(()=>({}));
  if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The change was not applied.');document.dispatchEvent(new CustomEvent('p2p-version',{detail:body}));
 }catch(e){status.textContent=e.message;b.disabled=false}
}
