/* The lineage map: one element in the middle, its sources on the left, what follows on the right. */
import {make,showItem,draftData} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
let scope=null,elements=[],focus=null,wired=false,run=0;
export function matches(list,text,limit=10){const words=text.toLowerCase().split(/\s+/).filter(Boolean);if(!words.length)return [];return list.filter(e=>words.every(w=>(e.label+' '+e.id+' '+e.kind).toLowerCase().includes(w))).sort((a,b)=>a.label.length-b.label.length).slice(0,limit)}
export const startAt=list=>(list.find(e=>e.kind==='Endpoint')??list.find(e=>e.kind==='Activity')??list[0])?.id??null;
const url=extra=>'/api/study-draft/lineage?'+new URLSearchParams({...scope,...extra});
export function setLineageScope(next){scope=next;elements=[];focus=null;run++;$('map').replaceChildren();$('found').replaceChildren();$('find').value='';if(!wired){wired=true;$('find').addEventListener('input',find);addEventListener('resize',lines)}if(!document.getElementById('panel-lineage').hidden)openLineage()}
export async function openLineage(){
 if(!scope||elements.length){lines();return}const mine=++run;
 try{const r=await fetch(url({}));if(!r.ok)throw Error('HTTP '+r.status);const got=(await r.json()).elements;if(mine!==run)return;elements=got;const first=startAt(elements);if(first)await go(first)}catch(e){if(mine===run)$('map').replaceChildren(make('p','The lineage could not be loaded ('+e.message+').'))}
}
function find(){$('found').replaceChildren(...matches(elements,$('find').value).map(e=>{const li=make('li'),b=make('button',e.label,{type:'button'});b.append(make('small',e.kind));b.addEventListener('click',()=>{$('find').value='';$('found').replaceChildren();go(e.id)});li.append(b);return li}))}
async function go(id){
 const mine=++run;focus=id;try{const r=await fetch(url({id}));if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();if(mine===run)draw(d)}catch(e){if(mine===run)$('map').replaceChildren(make('p','That element could not be opened ('+e.message+').'))}
}
function column(groups,title,empty){
 const box=make('div',null,{class:'map-column'});box.append(make('h3',title));if(!groups.length)box.append(make('p',empty,{class:'hint'}));
 for(const g of groups){const c=make('div',null,{class:'map-group'});c.append(make('h4',`${g.kind} (${g.total})`));for(const n of g.nodes){const b=make('button',n.label,{type:'button',title:n.code});if(n.direct)b.dataset.direct='';b.addEventListener('click',()=>go(n.id));c.append(b)}if(g.total>g.nodes.length)c.append(make('small',`and ${g.total-g.nodes.length} more`));box.append(c)}return box;
}
function draw(d){
 const map=make('div',null,{class:'map'}),svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('aria-hidden','true');const mid=make('div',null,{class:'map-column'}),card=make('div',null,{class:'map-focus'});
 card.append(make('small',`${d.focus.kind} · ${d.focus.code}`),make('strong',d.focus.label));if(d.focus.detail)card.append(make('span',d.focus.detail));
 if(d.focus.kind==='Activity'&&draftData()?.items.some(i=>i.key===d.focus.code)){const b=make('button','Open its decision',{type:'button',class:'link'});b.addEventListener('click',()=>{showItem(d.focus.code);document.getElementById('tab-review').click()});card.append(b)}
 mid.append(make('h3','Selected'),card);map.append(svg,column(d.from,'Comes from','This is a starting point in the protocol.'),mid,column(d.to,'Leads to','Nothing follows from it.'));$('map').replaceChildren(map);lines();
}
function lines(){
 const map=document.querySelector('.map');if(!map||!map.offsetWidth)return;const svg=map.querySelector('svg'),at=map.getBoundingClientRect(),c=map.querySelector('.map-focus').getBoundingClientRect(),[left,,right]=map.querySelectorAll('.map-column');svg.replaceChildren();
 if(right.getBoundingClientRect().left<=c.right)return;svg.setAttribute('width',at.width);svg.setAttribute('height',at.height);const y=c.top+c.height/2-at.top;
 const path=(x1,y1,x2,y2)=>{const p=document.createElementNS('http://www.w3.org/2000/svg','path'),m=(x1+x2)/2;p.setAttribute('d',`M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}`);svg.append(p)};
 for(const g of left.querySelectorAll('.map-group')){const r=g.getBoundingClientRect();path(r.right-at.left,r.top+18-at.top,c.left-at.left,y)}for(const g of right.querySelectorAll('.map-group')){const r=g.getBoundingClientRect();path(c.right-at.left,y,r.left-at.left,r.top+18-at.top)}
}
