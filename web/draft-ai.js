/* One button that runs the AI core on the open study. All text is written with textContent. */
import {make} from './study-draft.js';
const $=id=>document.getElementById('draft-ai-'+id);
export function stepText(s){
 const what=s.total===null?'waiting':s.total===0?'nothing to do':s.done<s.total?`${s.done} of ${s.total} batches`:'done';
 return `${s.name}: ${what}${s.saved?`, ${s.saved} suggestions saved`:''}${s.refused.length?`, ${s.refused.length} refused by checks`:''}`;
}
export const headline=j=>({idle:'Ready.',running:'Working… you can keep using the page.',done:'Finished. Suggestions are in the draft, waiting for your review.',partial:'Finished with gaps. Run it again to retry the missing parts.',failed:'Stopped.'}[j.state]??'')+(j.problem?' '+j.problem:'');
let scope=null,after=null,run=0,wired=false;
const url=()=>'/api/study-draft/ai?'+new URLSearchParams({study:scope.study,version:scope.version});
export async function setAiScope(next,refresh){
 if(!$('panel'))return;scope=next;after=refresh;const mine=++run;
 if(!wired){wired=true;$('build').addEventListener('click',build)}
 try{const j=await(await fetch(url())).json();if(mine!==run)return;$('panel').hidden=!j.available;if(!j.available)return;$('model').textContent=j.model;$('host').textContent=j.host;show(j);if(j.state==='running')watch(mine)}catch{if(mine===run)$('panel').hidden=true}
}
function show(j){$('status').textContent=headline(j);$('build').disabled=j.state==='running';$('build').textContent=j.state==='idle'?'Build with AI':j.state==='running'?'Building…':'Run again';$('steps').replaceChildren(...j.steps.map(s=>make('li',stepText(s))))}
async function watch(mine){
 while(mine===run){await new Promise(r=>setTimeout(r,2000));if(mine!==run)return;
  try{const j=await(await fetch(url())).json();if(mine!==run)return;show(j);if(j.state!=='running'){await after();return}}catch{$('status').textContent='Lost contact with the app. Still trying…'}}
}
async function build(){
 const mine=++run;$('build').disabled=true;
 try{const r=await fetch(url(),{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}),j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'The build did not start.');if(mine!==run)return;show(j);watch(mine)}
 catch(e){if(mine===run){$('status').textContent=e.message;$('build').disabled=false}}
}
