/* Questions about the study. Model and protocol text is written with textContent only. */
import {make} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
export const modelNote=m=>m.problem||(m.model?`Answers are written by ${m.model} at ${m.host}. Your question and matching protocol passages are sent there.`:'No language model is connected. The closest passages from this study are shown.');
export const cite=s=>`${s.text} ${s.sources.map(n=>`[${n}]`).join('')}`;
let scope=null,wired=false,run=0;
export function setAskScope(next){
 scope=next;run++;if(!wired){wired=true;$('ask-form').addEventListener('submit',ask);$('ask').addEventListener('toggle',setup)}
 $('answer').replaceChildren();$('ask-send').disabled=false;
}
async function setup(){if(!$('ask').open)return;try{const r=await fetch('/api/study-draft/ask');$('ask-model').textContent=modelNote(await r.json())}catch{$('ask-model').textContent='The model setting could not be read.'}}
async function ask(event){
 event.preventDefault();const mine=++run,box=$('answer');box.replaceChildren(make('p','Looking through the study…',{class:'mini'}));$('ask-send').disabled=true;
 try{const r=await fetch('/api/study-draft/ask?'+new URLSearchParams({study:scope.study,version:scope.version}),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:$('question').value})}),body=await r.json().catch(()=>({}));
  if(mine!==run)return;if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The question was not answered.');show(box,body);
 }catch(e){if(mine===run)box.replaceChildren(make('p',e.message,{class:'mini'}))}finally{if(mine===run)$('ask-send').disabled=false}
}
function show(box,a){
 box.replaceChildren(...a.sentences.map(s=>make('p',cite(s))));
 if(a.note)box.append(make('p',a.note));
 if(a.removed)box.append(make('p',`${a.removed} sentence${a.removed>1?'s':''} removed because the passages did not support ${a.removed>1?'them':'it'}.`,{class:'mini'}));
 if(!a.passages.length)return;
 const list=make(a.mode==='answer'?'ol':'ul');for(const p of a.passages){const li=make('li');li.append(make('strong',p.title+': '),document.createTextNode(p.text),make('small',` ${p.kind} · ${p.source}`));list.append(li)}
 box.append(make('h4',a.mode==='answer'?'Sources':'Matching passages'),list);
}
