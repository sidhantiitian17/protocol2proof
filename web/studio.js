import {queueSummary} from './studio-queue.js';
const tabs=[...document.querySelectorAll('.studio-nav [role="tab"]')];
function activate(tab,focus=false){
 for(const t of tabs){const on=t===tab;t.setAttribute('aria-selected',String(on));t.tabIndex=on?0:-1;
 const panel=document.getElementById(t.getAttribute('aria-controls'));panel.hidden=!on;
 if(on){const details=panel.querySelector('details:not([hidden])');if(details && ['tab-planning','tab-changes','tab-search'].includes(t.id))details.open=true}}
 if(focus)tab.focus();
}
tabs.forEach((tab,i)=>{tab.addEventListener('click',()=>activate(tab));tab.addEventListener('keydown',e=>{
 const next={ArrowRight:(i+1)%tabs.length,ArrowLeft:(i+tabs.length-1)%tabs.length,Home:0,End:tabs.length-1}[e.key];
 if(next!==undefined){e.preventDefault();activate(tabs[next],true)}})});


for(const button of document.querySelectorAll('[data-panel]'))button.addEventListener('click',()=>activate(document.getElementById('tab-'+button.dataset.panel),true));

let queue=null;
function summary(){
 const role=document.getElementById('studio-role').value,out=document.getElementById('studio-progress');
 if(!queue){out.textContent='Choose a study with an available local draft.';return}
 const q=queueSummary(queue.items,queue.open,role);
 const focus={all:'all items',medical:'form mappings',outputs:'design and transfer items',monitor:'stale items requiring renewed review',stats:'endpoint and SDTM tasks',lead:'outstanding decisions'}[role];
 out.textContent=queue.scope.study+' · version '+queue.scope.version+' · '+focus+': '+q.todo+' to review, '+q.approved+' locally approved, '+q.rejected+' rejected. '+q.total+' of '+q.all+' items in this focus. '+q.blocked+' open issues block export across the study. All records remain accessible.';
}
document.addEventListener('studio:queue',e=>{queue=e.detail;summary()});
document.getElementById('studio-role').addEventListener('change',()=>{summary();activate(document.getElementById('tab-overview'))});
summary();
