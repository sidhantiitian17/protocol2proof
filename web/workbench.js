import {gapPreview,sponsorLinks,matrixPreview,comparisonStats,endpoint,makeDecision,pretty,studyChoices,nextVersion,draftChoices,watchResultInputs,conflictText,draftStateLabel,crosswalkAttestation,canAttestCrosswalk,reviewReadiness,triagePage,blockerSummary,preparationHint,preparationPage,priorityRows,propertyOptions,reviewPacket,dmpReviewEvidence} from './logic.js';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const note=(id,msg)=>{$(id).textContent=msg};
const opts=(target,values,selected)=>{const select=$(target);select.replaceChildren(...values.map(([key,label])=>new Option(label,key)));if(values.some(([key])=>key===selected))select.value=selected;select.disabled=!values.length};
const asArray=v=>Array.isArray(v)?v:[];
let scenarioSerial=0;
let studies=[],build=null,queue=[],chosen=null,epoch=0,qSeq=0,loadStudy=null,scope=null,pageSize=30;
async function response(url,init={}){
 const r=await fetch(url,{...init,headers:{Accept:'application/json',...init.headers}});
 if(!r.ok){let detail='';try{const d=(await r.json()).detail;if(typeof d==='string')detail=d}catch{}const e=Error('HTTP '+r.status+(detail?': '+detail:''));e.status=r.status;e.code=detail;throw e}
 return r.json();
}
function request(route,extra={},init={}){if(!scope)throw Error('Select an available study.');return response(endpoint(route,scope.study,scope.version,extra),init)}
function versions(id,kind){const s=studies.find(s=>s.id===id);opts(kind,(s?.versions??[]).map(v=>[String(v),String(v)]));}
function resetDecision(){chosen=null;$('queue-evidence').replaceChildren();$('record-decision').disabled=true;note('chosen','Select a current queue item.');note('choice-guidance','');$('decision-form').reset();$('class-field').hidden=true}
function showDraftChoices(row){
 const allowed=draftChoices(row);
 for(const [id,permitted] of [['decision',allowed.decisions],['classification',allowed.classifications]]){
   for(const option of $(id).options)option.disabled=!!option.value&&!permitted.includes(option.value);
 }
 note('choice-guidance',allowed.decisions.length===1?'Only rejection is available: evidence is missing or blocked.':'A local draft decision is not clinical approval.');
}
function rawDisclosure(title,v){const d=el('details');d.append(el('summary',title),el('pre',pretty(v)));return d}
export async function startWorkbench(onLoad){
 loadStudy=onLoad;wire();
 await discover();
}
export async function discover(pick){
 note('notice','Loading registered local studies…');
 try{const result=await response('/api/studies');studies=studyChoices(result);if(!studies.length)throw Error('No versioned studies registered.');
 opts('study-picker',studies.map(x=>[x.id,x.label??x.id]),pick?.study??(document.getElementById("studio-role")?result.studio_default:result.default_study));
 chooseStudy(pick?.version);
 }catch(e){scope=null;note('notice','Study catalogue unavailable: '+e.message);$('retry').hidden=false;$('export').hidden=true;}
}
function chooseStudy(version){
 const current=$('study-picker').value;versions(current,'version');if(typeof version==='string')$('version').value=version;const alternatives=studies.filter(s=>s.id!==current);opts('other-study',alternatives.map(s=>[s.id,s.label??s.id]));versions($('other-study').value,'other-version');
 switchVersion();
}
function switchVersion(){
 resetGaps();
 resetMatrix();resetScenario(null);resetCrosswalk();resetTriage();resetPreparation();
 epoch++;scope={study:$('study-picker').value,version:$('version').value};
 const source=studies.find(s=>s.id===scope.study)?.version_sources?.[scope.version];note('study-source',({synthetic:'Source: invented tutorial',synthetic_demo:'Source: invented Studio demo, not participant data',private_participant_kit:'Source: local participant kit',opened_this_session:'Source: locally opened file'})[source]??'Source not labeled');
 build=null;queue=[];pageSize=30;resetDecision();$('export').hidden=true;
 for(const id of ['lookup-result','comparison-result','queue','reconciliation','history-output','amend-output'])$(id).replaceChildren();
 for(const id of ['decision-status','lookup-status','comparison-status','amend-status'])note(id,'');
 $('amend-form').hidden=true;$('carry-confirm').checked=false;note('queue-status','Loading review queue…');opts('persona',[['','All teams']]);$('search').value='';loadStudy(scope);
}
export function showTools(payload){
 resetGaps(payload);
 $('export').hidden=!payload||!scope;if(!$('export').hidden)$('export').href=endpoint('export',scope.study,scope.version);
 studyObligations=asArray(payload?.study?.obligations);
 showReconciliation(payload?.reconciliation,payload?.source_binding);
 resetScenario(payload);
 const next=nextVersion(studies.find(s=>s.id===scope?.study)?.versions??[],scope?.version);$('amend-form').hidden=!payload||!next;if(next)note('carry-label','Confirm carry-forward from '+scope.version+' to '+next+'.');
 if(payload){loadQueue();loadCrosswalk()}else note('queue-status','No study build available.');
}
function showReconciliation(r,binding){
 const root=$('reconciliation');root.replaceChildren();
 if(!r||r.status==='not_provided'){root.append(el('p','No comparable M11 document was supplied for this version.','mini'));return}
 const coverage=reviewReadiness({reconciliation:r,source_binding:binding}).coverage;
 const summary=[coverage,r.scope].filter(Boolean).join(' · ');root.append(el('p',summary||'No reconciliation status supplied.','mini'));
 const counts=Object.entries(r.counts??{});if(counts.length&&coverage!=='Not evaluated: companion identity conflict')root.append(el('p',counts.map(([k,v])=>k.replaceAll('_',' ')+': '+v).join('  ·  ')));
 const issues=asArray(r.issues);if(issues.length){const ul=el('ul');for(const i of issues.slice(0,12)){ul.append(el('li',[i.code,i.docx_ref,i.message].filter(Boolean).join(' · ')))}root.append(ul);if(issues.length>12)root.append(el('p','Showing 12 of '+issues.length+' issues.','mini'))}
 root.append(rawDisclosure('Inspect all discrepancy and source evidence',r));
}
function drawQueue(){
 const list=$('queue');list.replaceChildren();
 for(const r of queue.slice(0,pageSize)){const li=el('li'),b=el('button',undefined,'queue-pick');b.type='button';b.setAttribute('aria-pressed',String(chosen===r));b.append(el('strong',String(r.family??'Unknown family')+' · '+draftStateLabel(r)),el('span',String(r.row_id??'ID not supplied')));
 b.addEventListener('click',()=>{resetDecision();chosen=r;showDraftChoices(r);note('decision-status','');note('chosen',[r.family,r.row_id,draftStateLabel(r)].filter(Boolean).join(' · '));$('record-decision').disabled=!(build&&r.expected_token&&r.row_id);const detail=$('queue-evidence');if(asArray(r.blockers).length)detail.append(el('p','Needs reviewer attention: '+blockerSummary(r.blockers),'mini'));detail.append(rawDisclosure('Inspect this row and evidence before deciding',{preview:r.preview,evidence:r.evidence,prior_decision:r.record}));drawQueue();$('decision').focus()});li.append(b);list.append(li)}
 if(queue.length>pageSize){const li=el('li'),b=el('button','Show more queue items','secondary');b.type='button';b.addEventListener('click',()=>{pageSize+=30;drawQueue()});li.append(b);list.append(li)}
}
async function loadQueue(){
 const token=++qSeq,at=epoch,persona=$('persona').value;build=null;queue=[];resetDecision();drawQueue();note('queue-status','Loading review queue…');
 try{const result=await request('queue',persona?{persona}:{});if(token!==qSeq||at!==epoch)return;
 if(!Array.isArray(result.rows))throw Error('Queue rows were not supplied.');
 build=result.build_id;queue=result.rows;opts('persona',[['','All teams'],...asArray(result.personas).map(x=>[x,x])],persona);
 note('queue-status',queue.length+' review items'+(persona?' for '+persona:'')+'.');drawQueue();
 }catch(e){if(token===qSeq&&at===epoch)note('queue-status','Queue unavailable: '+e.message)}
}
export function sourceAction(container,pointer){
 if(typeof pointer!=='string'||!pointer.startsWith('/')||!scope)return;
 const b=el('button','Read source excerpt','source-button'),out=el('div',undefined,'source-preview');b.type='button';out.setAttribute('role','status');container.append(b,out);
 b.addEventListener('click',async()=>{const at=epoch;b.disabled=true;out.textContent='Reading source…';
 try{const r=await request('source',{pointer});if(at!==epoch)return;
 if(r.pointer!==pointer||!Object.hasOwn(r,'value'))throw Error('Selected pointer was not returned.');
 out.replaceChildren(rawDisclosure('View cited value',r.value));out.firstElementChild.open=true;
 }catch(e){if(at===epoch)out.textContent='Source unavailable: '+e.message}finally{b.disabled=false}});
}
function resetScenario(payload){
 scenarioSerial++;const visits=new Map(),invalid=new Set();
 for(const r of asArray(payload?.study?.obligations)){
  if(!r.encounter_id)continue;
  const timing=[r.target_day,r.window_before,r.window_after];
  if(!timing.every(Number.isInteger)){invalid.add(r.encounter_id);continue;}
  const label=String(r.visit_label??r.encounter_id)+' · day '+r.target_day+' (−'+r.window_before+'/+'+r.window_after+')';
  if(visits.has(r.encounter_id)&&visits.get(r.encounter_id)!==label)invalid.add(r.encounter_id);
  else visits.set(r.encounter_id,label);
 }
 for(const id of invalid)visits.delete(id);
 opts('whatif-visit',[...visits]);$('whatif-run').disabled=!visits.size;
 $('whatif-output').replaceChildren();$('whatif-before').value='';$('whatif-after').value='';
 note('whatif-status',visits.size?'Enter the proposed window.':'No fixed, comparable encounter available.');
}
let studyObligations=[],mapPage=1,dmpPage=1,dmpGroups=null;
function resetTriage(){
 studyObligations=[];mapPage=dmpPage=1;dmpGroups=null;
 for(const id of ['mapping-triage','dmp-controls'])$(id).hidden=true;
 for(const id of ['map-search','map-state','map-channel','dmp-search'])$(id).value='';
 for(const id of ['map-list','map-inspect','dmp-status','dmp-results'])$(id).replaceChildren();
 $('dmp-load').disabled=false;
}
function pagedText(total,current,pages){return total+' matching · page '+current+' of '+pages}
function renderMaps(){
 $('map-inspect').replaceChildren();
 const {items,total,page,pages}=triagePage(mappingData?.rows,studyObligations,{page:mapPage,status:$('map-state').value,channel:$('map-channel').value,search:$('map-search').value});
 mapPage=page;note('map-count',pagedText(total,page,pages));$('map-prev').disabled=page===1;$('map-next').disabled=page===pages;
 const list=$('map-list');list.replaceChildren();
 for(const {row,label} of items){
  const li=el('li'),btn=el('button',undefined,'queue-pick');btn.type='button';
  btn.append(el('strong',label),el('span',[row.channel,row.state,row.reason].filter(Boolean).join(' · ')));
  btn.addEventListener('click',()=>{
   const out=$('map-inspect');out.replaceChildren(el('h4',label),el('p',[row.channel,row.state,row.reason].filter(Boolean).join(' · ')));
   const source=asArray(row.source_evidence);out.append(el('h4','Protocol source'));if(!source.length)out.append(el('p','No protocol pointer supplied.'));
   for(const ptr of source){const ev=el('div',String(ptr),'evidence');sourceAction(ev,ptr);out.append(ev);}
   out.append(rawDisclosure('Inspect mapping evidence and source identifiers',{mapping:row.mapping_id,component:row.component_id,obligation:row.obligation_id,references:row.evidence}));
   if(!mappingData?.blockers?.length&&canAttestCrosswalk(row)){
    const pick=el('button','Inspect local attestation form','secondary');pick.type='button';pick.onclick=()=>{$('crosswalk-row').value=row.review_key;showMapping();$('crosswalk-row').focus();};out.append(pick);
   }else{out.append(el('p','Read-only inspection. This mapping cannot receive a new local attestation.'));}
   const close=el('button','Leave unchanged','secondary');close.type='button';close.onclick=()=>{out.replaceChildren();note('map-count',pagedText(total,page,pages)+'. No decision recorded.');btn.focus();};out.append(close);out.focus();
  });li.append(btn);list.append(li);
 }
 if(!items.length)list.append(el('li','No mappings match these filters. Clear a filter to see other rows.','empty'));
}
function renderDmp(){
 const term=$('dmp-search').value.toLowerCase().trim();
 const filtered=dmpGroups.filter(g=>!term||[g.concept,g.domain,g.activity_id,...asArray(g.candidates).map(c=>c.item_id)].some(x=>String(x??'').toLowerCase().includes(term)));
 const pages=Math.max(1,Math.ceil(filtered.length/20));dmpPage=Math.max(1,Math.min(pages,dmpPage));
 note('dmp-status',pagedText(filtered.length,dmpPage,pages)+' · candidate groups only; none auto-selected.');
 $('dmp-prev').disabled=dmpPage===1;$('dmp-next').disabled=dmpPage===pages;
 const out=$('dmp-results');out.replaceChildren();
 for(const g of filtered.slice((dmpPage-1)*20,dmpPage*20)){
  const d=el('details');d.append(el('summary',[g.concept??'Unknown concept',g.domain,asArray(g.candidates).length+' proposals'].filter(Boolean).join(' · ')));
  d.addEventListener('toggle',()=>{if(!d.open||d.dataset.loaded)return;d.dataset.loaded='1';
   d.append(rawDisclosure('Protocol obligations and their source references',g.obligations));
   for(const item of asArray(g.candidates)){
    const {fields,missing}=dmpReviewEvidence(item.review_packet);
    if(fields.length||missing.length){
     const detail=el('details');detail.append(el('summary','Review instructions and missing evidence · '+String(item.item_id??'Unknown item')));
     for(const f of fields){detail.append(el('p',f.label+': '+f.value),el('small',f.source+' · SHA-256 '+f.digest));}
     if(missing.length)detail.append(el('p','Still needed: '+missing.join('; ')+'.'));
     d.append(detail);
    }
    d.append(rawDisclosure('Proposed only · '+String(item.item_id??'Unknown item'),item));
   }
  });out.append(d);
 }
 if(!filtered.length)out.append(el('p','No proposed groups match. This is not a coverage verdict.'));
}
let prepRequest=0,prepState=null;
function resetPreparation(){$('prep-priority').checked=false;prepRequest++;prepState=null;$('prep-results').replaceChildren();$('prep-body').hidden=true;$('prep-load').disabled=false;note('prep-status','Not loaded.');}
function describeCandidate(c){
 const wrap=el('div'),d=preparationHint(c),m=c?.metadata??{};
 wrap.append(el('h4',d.type),el('p',[m.question,m.form_oid,m.field_oid,m.dta_id,m.vendor_code,c.component_id].filter(Boolean).join(' · ')||'Component identity not supplied.'));
 wrap.append(el('p',d.references.length+' source-bound catalogue reference(s).'));
 if(d.references.length)wrap.append(rawDisclosure('Inspect source pointers and SHA-256',d.references));
 if(asArray(c.basis).length)wrap.append(rawDisclosure('Why suggested',c.basis));
 if(asArray(c.unconfirmed).length)wrap.append(rawDisclosure('Still unconfirmed',c.unconfirmed));
 if(!d.targets.length)wrap.append(el('p','No supported dictionary target hint supplied.'));
 for(const t of d.targets){wrap.append(el('p',t.label+': '+t.target+(t.condition?' · condition: '+pretty(t.condition):'')));
  if(t.references.length)wrap.append(rawDisclosure('Target source references',t.references));}
 return wrap;
}
function renderReviewField(row,c){
 const section=el('section',undefined,'field-review'),read=el('button','Inspect field dictionary','secondary'),out=el('div');read.type='button';out.setAttribute('role','status');
 section.append(read,out);read.onclick=async()=>{
  const at=epoch,serial=prepRequest,live=()=>at===epoch&&serial===prepRequest&&section.isConnected;
  read.disabled=true;out.textContent='Reading source dictionary…';
  try{const data=await request('field-evidence',{form_oid:c.form_oid,field_oid:c.field_oid});if(!live())return;
   const packet=reviewPacket(scope,row,c,data),d=packet.dictionary;
   out.replaceChildren(el('h4',d.form_oid+' / '+d.field_oid),el('p','Dictionary only · Pending review · Not clinically validated. No mapping decision has been made.','mini'));
   const sources=(parent,title,refs)=>{for(const r of asArray(refs)){parent.append(el('small',title+': '+r.pointer+' · '+(r.source_sha256?'SHA-256 '+r.source_sha256:'synthetic fixture, no workbook digest')));}};
   sources(out,'Field record',d.evidence);
   for(const [label,cell] of [['Annotation',d.annotation],['Collection note',d.collection_note]])if(cell?.value){out.append(el('p',label+': '+cell.value));sources(out,label,cell.evidence);}
   const vocab=(parent,title,v)=>{parent.append(el('h5',title),el('p','Declared: '+(v?.declaration??'not supplied')+' · '+(v?.state??'not resolved')));sources(parent,'Declaration',v?.declared_at);
    if(asArray(v?.terms).length){const det=el('details');det.append(el('summary','Inspect '+v.terms.length+' source terms'));for(const t of v.terms){det.append(el('p',JSON.stringify(t.code)+' → '+t.decode));sources(det,'Term',t.evidence);}parent.append(det);}};
   vocab(out,'Collection dictionary',d.source_list);
   if(!asArray(d.targets).length)out.append(el('p','No target dictionary entry supplied. SDTM applicability remains unresolved.'));
   for(const t of asArray(d.targets)){const panel=el('section',undefined,'target-evidence');panel.append(el('h5','SDTM · '+t.variable),el('p','WHERE: '+(t.where??'not supplied')+' · study applicability not evaluated'));sources(panel,'WHERE source',t.where_evidence);sources(panel,'Target row',t.evidence);
    if(t.origin_method?.value){panel.append(el('p','Origin / method: '+t.origin_method.value));sources(panel,'Method',t.origin_method.evidence);}
    vocab(panel,'Target dictionary',t.terminology);panel.append(el('p','Value pairs: '+String(t.comparison).replaceAll('_',' ')+'. Not sponsor approval.'));out.append(panel);}
   const save=el('button','Download local reviewer packet','secondary');save.type='button';out.append(el('p','May contain private study metadata. Save locally; this file cannot approve or import a mapping.','mini'),save);
   save.onclick=()=>{if(!live())return;const url=URL.createObjectURL(new Blob([JSON.stringify(packet,null,2)],{type:'application/json'}));const a=el('a');a.download='local-field-review.json';a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);};
  }catch(e){if(live()){out.textContent='Field evidence unavailable: '+e.message;read.disabled=false;}}
 };return section;
}
function paintPreparation(){if(!prepState)return;const rows=priorityRows(prepState.rows,$('prep-priority').checked);$('prep-results').replaceChildren(...rows.map(preparationRecord));if(!rows.length)$('prep-results').append(el('p','No matching records on this page.'));}
function preparationRecord(row){
 const box=el('details'),scope=row.scope??{}, candidates=asArray(row.candidates);
 box.append(el('summary',[scope.concept??row.obligation_id,row.channel,row.state].filter(Boolean).join(' · ')));
 box.addEventListener('toggle',()=>{if(!box.open||box.dataset.loaded)return;box.dataset.loaded='1';
  box.append(el('p','Protocol obligation: '+(row.obligation_id??'not supplied')));
  for(const ptr of asArray(row.evidence)){const c=el('div',String(ptr),'evidence');sourceAction(c,ptr);box.append(c)}
  if(asArray(row.missing).length)box.append(el('p','Evidence gaps: '+row.missing.join(' · ')));
  if(!candidates.length)box.append(el('p','No acquisition candidate supplied. Leave unresolved.'));
  else{const label=el('label','Inspect one candidate'),select=el('select'),panel=el('div');label.append(select);
   select.replaceChildren(...candidates.map((c,i)=>new Option(String(c.component_id??'Unnamed candidate')+' · '+preparationHint(c).type,String(i))));
   const display=()=>{const c=candidates[Number(select.value)];panel.replaceChildren(describeCandidate(c));if(row.channel==='EDC'&&c.kind==='form_item'&&c.metadata?.form_oid&&c.metadata?.field_oid)panel.append(renderReviewField(row,{...c,form_oid:c.metadata.form_oid,field_oid:c.metadata.field_oid}));};select.onchange=display;box.append(label,panel);display();}
  for(const c of propertyOptions(row)){const part=el('details');part.append(el('summary','Property proposal · '+(c.property_label||c.property_id)+' → '+c.form_oid+' / '+c.field_oid));for(const ref of c.property_evidence){const citation=el('p',ref);sourceAction(citation,ref);part.append(citation);}part.append(renderReviewField(row,c));box.append(part);}
 });return box;
}
async function loadPreparation(offset){
 const at=epoch,t=++prepRequest;$('prep-load').disabled=true;$('prep-body').hidden=true;$('prep-results').replaceChildren();note('prep-status','Loading candidate preparation…');
 try{const res=await request('crosswalk-preparation',{offset,limit:20});if(at!==epoch||t!==prepRequest)return;
  const data=preparationPage(res);prepState=data;$('prep-body').hidden=false;$('prep-prev').disabled=data.previous===null;$('prep-next').disabled=data.next===null;
  note('prep-status',data.total?'Showing '+data.start+'–'+data.end+' of '+data.total+' obligation/channel records. Proposals only.':'No preparation records returned. This is not a coverage verdict.');
  paintPreparation();}
 catch(e){if(at===epoch&&t===prepRequest){prepState=null;$('prep-load').disabled=false;note('prep-status','Preparation unavailable: '+e.message);}}
}
function wireTriage(){
 $('prep-priority').onchange=paintPreparation;
 $('prep-load').onclick=()=>loadPreparation(0);$('prep-prev').onclick=()=>{if(prepState?.previous!=null)loadPreparation(prepState.previous)};$('prep-next').onclick=()=>{if(prepState?.next!=null)loadPreparation(prepState.next)};
 for(const [id,event] of [['map-search','input'],['map-state','change'],['map-channel','change']])$(id).addEventListener(event,()=>{mapPage=1;renderMaps()});
 for(const [id,step] of [['map-prev',-1],['map-next',1]])$(id).onclick=()=>{mapPage+=step;renderMaps()};
 $('dmp-search').oninput=()=>{dmpPage=1;renderDmp()};
 for(const [id,step] of [['dmp-prev',-1],['dmp-next',1]])$(id).onclick=()=>{dmpPage+=step;renderDmp()};
 $('dmp-load').onclick=async()=>{
  const at=epoch;$('dmp-load').disabled=true;note('dmp-status','Loading local reviewer proposals…');
  try{const result=await request('dmp-candidates');if(at!==epoch)return;
   if(result.status!=='review_only'||!Array.isArray(result.groups))throw Error('Review-only report not supplied.');
   dmpGroups=result.groups;dmpPage=1;$('dmp-controls').hidden=false;renderDmp();
  }catch(e){if(at===epoch){note('dmp-status','Proposals unavailable: '+e.message);$('dmp-load').disabled=false;}}
 };
}
let mappingData=null,mappingSerial=0;
function clearSponsorLinks(){ $('sponsor-links').hidden=true;for(const k of ['sponsor-book','sponsor-intake'])$(k).removeAttribute('href');}
function resetCrosswalk(){
 clearSponsorLinks();
 mappingSerial++;mappingData=null;$('crosswalk-form').hidden=true;$('crosswalk-form').reset();
 for(const id of ['crosswalk-report','crosswalk-evidence','crosswalk-save-status'])$(id).replaceChildren();
 note('crosswalk-status','Loading mapping status…');
}
function selectedMapping(){
 return mappingData?.rows.find(row=>row.review_key===$('crosswalk-row').value);
}
function showMapping(){
 const row=selectedMapping();$('crosswalk-confirm').checked=false;$('crosswalk-reason').value='';
 $('crosswalk-save-status').replaceChildren();$('crosswalk-evidence').replaceChildren();
 if(row){if(row.state==='documented_no_map')$('crosswalk-evidence').append(el('p','Collection only: no SDTM target. Source rationale: '+row.reason+' This records a local draft review, not clinical approval.'));
  const d=rawDisclosure('Review mapping and its source evidence',row);d.open=true;$('crosswalk-evidence').append(d);}
}
async function loadCrosswalk(){
 clearSponsorLinks();const at=epoch,t=++mappingSerial;
 try{
  const result=await request('crosswalk');if(at!==epoch||t!==mappingSerial)return;
  if(!Array.isArray(result.rows))throw Error('No mapping data supplied.');
  const links=sponsorLinks(scope,result.build_id);if(links){$('sponsor-book').href=links['sponsor-draft.xlsx'];$('sponsor-intake').href=links['sponsor-usage-template'];$('sponsor-links').hidden=false;}
  mappingData=result;const eligible=result.blockers?.length?[]:result.rows.filter(canAttestCrosswalk);
  opts('map-channel',[['','All channels'],...[...new Set(result.rows.map(r=>r.channel).filter(Boolean))].sort().map(x=>[x,x])],$('map-channel').value);
  $('mapping-triage').hidden=!result.rows.length;renderMaps();
  note('crosswalk-status',result.scope==='not_configured'?'No crosswalk configured for this study.':result.rows.length+' mappings reported · '+eligible.length+' available for local attestation.');
  $('crosswalk-report').replaceChildren();if(result.rows.length){const d=el('details');d.append(el('summary','Inspect all mapping records as JSON'));d.ontoggle=()=>{if(d.open&&!d.querySelector('pre'))d.append(el('pre',pretty(result.rows)))};$('crosswalk-report').append(d);}
  $('crosswalk-form').hidden=!eligible.length;
  if(eligible.length){opts('crosswalk-row',eligible.map(r=>[r.review_key,r.state==='documented_no_map'?'Collection only · '+r.usage_fields.form_oid+' / '+r.usage_fields.field_oid+' · no SDTM target':r.review_key]));showMapping();}
 }catch(e){if(at===epoch&&t===mappingSerial){mappingData=null;$('crosswalk-form').hidden=true;note('crosswalk-status','Mapping review unavailable: '+e.message);}}
}
let gapBuild=null,gapURL=null,gapSerial=0;
function resetGaps(payload=null){
 gapBuild=payload;++gapSerial;
 if(gapURL){URL.revokeObjectURL(gapURL);gapURL=null}
 $('gap-download').hidden=true;$('gap-download').removeAttribute('href');$('gap-output').replaceChildren();
 $('gap-load').disabled=!payload;note('gap-status','');
}
async function loadGaps(){
 if(!gapBuild)return;
 const active=gapBuild,at=epoch,seq=++gapSerial,live=()=>at===epoch&&seq===gapSerial&&active===gapBuild;
 $('gap-load').disabled=true;note('gap-status','Reading evidence for the selected version…');
 try{
  const r=await request('evidence-gaps');if(!live())return;const rows=gapPreview(r,active),out=$('gap-output');
  const summary=el('div');for(const [family,missing,unknown,route,unresolved,outside,waived,draft] of rows){
   const d=el('details');d.append(el('summary',family+': '+missing+' missing · '+(unknown+route+unresolved)+' unresolved'),
    el('p','Unknown applicability: '+unknown+' · Unknown route: '+route+' · Unresolved draft: '+unresolved+
    ' · Outside declared route: '+outside+' · Explicitly not required: '+waived+' · Draft links only: '+draft));summary.append(d);
  }
  out.replaceChildren(summary,el('h4','First evidence requests'));const list=el('ol');
  for(const q of r.requests.slice(0,3))list.append(el('li',q.authority+' ('+q.occurrence_count+' occurrences): '+q.minimum_evidence));out.append(list);
  if(gapURL)URL.revokeObjectURL(gapURL);gapURL=URL.createObjectURL(new Blob([JSON.stringify(r)],{type:'application/json'}));
  $('gap-download').href=gapURL;$('gap-download').hidden=false;
  note('gap-status',r.occurrence_count+' occurrences · '+r.study_id+' / '+r.version+' · private, read-only');
 }catch(e){if(live())note('gap-status','Report unavailable: '+e.message)}
 finally{if(live())$('gap-load').disabled=false}
}
function resetMatrix(){
 $('matrix-cells').replaceChildren();$('matrix-download').hidden=true;$('matrix-download').removeAttribute('href');
 $('matrix-load').disabled=false;note('matrix-status','Open to review this study version.');
}
async function inspectMatrix(){
 if(!scope)return;
 const at=epoch;resetMatrix();$('matrix-load').disabled=true;note('matrix-status','Loading source evidence…');
 try{
  const result=await request('candidate-matrix');if(at!==epoch)return;
  const rows=matrixPreview(result), target=$('matrix-cells'), link=$('matrix-download');
  link.href=endpoint('candidate-matrix',scope.study,scope.version,{download:'true'});link.hidden=false;
  note('matrix-status',rows.length?rows.length+' review hypotheses. None are approved.':'No candidate cells met the evidence rules. This is not proof that no forms are needed.');
  let pos=0;
  function more(){
   for(const r of rows.slice(pos,pos+12)){
    const d=el('details'),summary=el('summary',r.form_oid+' · '+r.encounter_id);
    d.append(summary);
    d.ontoggle=()=>{if(!d.open||d.children.length>1)return;
     for(const w of r.witnesses){
      d.append(el('h4','Activity '+w.activity_id),el('p',w.identity_basis+' · '+w.usage_basis));
      if(w.condition)d.append(el('p','Condition: '+w.condition));
      d.append(rawDisclosure('Source pointers and occurrence',w));
     }
    };target.append(d);
   }
   pos+=12;if(pos<rows.length){const b=el('button','Show more hypotheses','secondary');b.type='button';b.onclick=()=>{b.remove();more()};target.append(b)}
  }
  more();
 }catch(e){if(at===epoch)note('matrix-status','Candidate matrix unavailable: '+e.message)}
 finally{if(at===epoch)$('matrix-load').disabled=false}
}
function wire(){
 $('gap-load').addEventListener('click',loadGaps);
 $('matrix-load').addEventListener('click',inspectMatrix);
 wireTriage();
 $('crosswalk-row').addEventListener('change',showMapping);
 $('crosswalk-form').addEventListener('submit',async e=>{
  e.preventDefault();const at=epoch,go=$('crosswalk-save');
  if(!$('crosswalk-confirm').checked||go.disabled)return;go.disabled=true;
  try{
   const body=crosswalkAttestation(mappingData?.build_id,selectedMapping(),$('crosswalk-reviewer').value,$('crosswalk-reason').value);
   await request('crosswalk-review',{}, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(at!==epoch)return;
   $('crosswalk-form').reset();await loadCrosswalk();if(at===epoch)note('crosswalk-status','Local review recorded. '+$('crosswalk-status').textContent);
  }catch(err){if(at===epoch)note('crosswalk-save-status','Not confirmed: '+err.message+'. Refresh the study before retrying.');}
  finally{go.disabled=false;}
 });
 const clearView=(output,status,message)=>{ $(output).replaceChildren();note(status,message) };
 const compare=watchResultInputs([[$('other-study'),'change'],[$('other-version'),'change']],()=>clearView('comparison-result','comparison-status','Selection changed. Compare again.'));
 const lookup=watchResultInputs([[$('question'),'input']],()=>clearView('lookup-result','lookup-status','Query changed. Find evidence again.'));
 const scenario=watchResultInputs([[$('whatif-visit'),'change'],[$('whatif-before'),'input'],[$('whatif-after'),'input']],()=>clearView('whatif-output','whatif-status','Inputs changed. Preview the new scenario.'));

 $('whatif-form').addEventListener('submit',async ev=>{
  ev.preventDefault();const at=epoch,t=++scenarioSerial,input=scenario.begin(),out=$('whatif-output');
  out.replaceChildren();note('whatif-status','Rebuilding hypothetical draft…');
  try{const body={encounter_id:$('whatif-visit').value,window_before:$('whatif-before').valueAsNumber,window_after:$('whatif-after').valueAsNumber};
   const r=await request('what-if',{}, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(at!==epoch||t!==scenarioSerial||!scenario.current(input))return;
   note('whatif-status',r.affected_rows.length+' affected rows · '+r.changes.unchanged+' rows with identical contents · '+r.review_indicators.length+' existing decisions flagged for review.');
   out.append(el('p','Affected teams: '+(r.affected_teams.join(', ')||'none')),rawDisclosure('Changed window checks',r.changed_checks),rawDisclosure('Affected rows and review indicators',{rows:r.affected_rows,review:r.review_indicators}));
  }catch(error){if(at===epoch&&t===scenarioSerial&&scenario.current(input))note('whatif-status','No scenario applied. Select a fixed encounter and a different valid window. '+error.message)}
 });
 $('history').addEventListener('click',async()=>{const at=epoch,out=$('history-output');out.textContent='Reading local history…';try{const r=await request('history');if(at!==epoch)return;if(!Array.isArray(r.history))throw Error('History unavailable');out.replaceChildren(rawDisclosure(r.history.length+' local decision event(s)',r.history))}catch(e){if(at===epoch)out.textContent=e.message}});
 $('amend-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,go=ev.currentTarget.querySelector('button'),next=nextVersion(studies.find(s=>s.id===scope?.study)?.versions??[],scope?.version);if(!next||!$('carry-confirm').checked||go.disabled)return;go.disabled=true;$('carry-confirm').checked=false;
 try{const r=await request('amend',{other_version:next},{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirm:true})});if(at!==epoch)return;note('amend-status','Carry-forward processed. Inspect the result for preserved and stale decisions.');$('amend-output').replaceChildren(rawDisclosure('Carry-forward result',r))}catch(e){if(at===epoch)note('amend-status','Carry-forward not confirmed: '+e.message)}finally{go.disabled=false}});

 $('study-picker').addEventListener('change',chooseStudy);$('version').addEventListener('change',switchVersion);$('other-study').addEventListener('change',()=>versions($('other-study').value,'other-version'));
 $('persona').addEventListener('change',()=>{pageSize=30;loadQueue()});$('decision').addEventListener('change',()=>{$('class-field').hidden=$('decision').value!=='reclassify'});
 $('decision-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,submit=$('record-decision');if(submit.disabled)return;submit.disabled=true;
 try{
 const body=makeDecision(build,chosen,{decision:$('decision').value,reviewer:$('reviewer').value,reason:$('reason').value,classification:$('classification').value});
 const result=await request('decision',{}, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(at!==epoch)return;
 if(!result||!Object.hasOwn(result,'decision'))throw Error('Decision receipt missing; check current queue before resubmitting.');
 note('decision-status','Local draft decision recorded: '+body.decision+' · '+body.row_id+'.');await loadQueue();
 }catch(e){if(at!==epoch)return;if(e.status===409){note('decision-status',conflictText(e.code));await loadQueue()}else{note('decision-status','Decision not confirmed: '+e.message);if(chosen)submit.disabled=false}}
 });
 $('comparison-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,t=compare.begin(),out=$('comparison-result');out.replaceChildren();note('comparison-status','Comparing study components…');
 try{const r=await request('compare',{other_study:$('other-study').value,other_version:$('other-version').value});if(at!==epoch||!compare.current(t))return;
 const counts=comparisonStats(r);note('comparison-status',counts?'Shared: '+counts.shared+' · only in selected study: '+counts.only_before+' · only in comparison: '+counts.only_after:'Component counts not supplied.');
 const profile=r.study_profile_comparison;
 if(profile){
   const a=profile.left,b=profile.right,table=el('table'),head=el('tr');
   for(const h of ['Draft family',a.study_id,b.study_id,'Difference'])head.append(el('th',h));
   table.append(head);
   for(const [family,d] of Object.entries(profile.artifact_deltas)){
     const row=el('tr');for(const v of [family,a.families[family].total,b.families[family].total,d])row.append(el('td',v==null?'Not supplied':String(v)));table.append(row)
   }
   out.append(el('p',a.obligations+' vs '+b.obligations+' obligation records (scheduled and unscheduled). Draft counts only; no clinical equivalence or approvals transfer.'),table);
 }
 out.append(rawDisclosure('Inspect comparison evidence',r));
 }catch(e){if(at===epoch&&compare.current(t))note('comparison-status','Comparison unavailable: '+e.message)}});
 $('lookup-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,t=lookup.begin(),out=$('lookup-result');out.replaceChildren();note('lookup-status','Looking for supporting records…');
 try{const r=await request('question',{q:$('question').value.trim()});if(at!==epoch||!lookup.current(t))return;
 const evidence=asArray(r.evidence),supported=r.status==='supported'&&evidence.length>0;
 note('lookup-status',supported?'Supported by cited study evidence.':'No supported answer for this query.');
 if(supported){if(r.answer)out.append(el('p',pretty(r.answer)));const ul=el('ul');for(const p of evidence){const li=el('li',pretty(p));sourceAction(li,p);ul.append(li)}out.append(ul);if(asArray(r.rows).length)out.append(rawDisclosure('Matching rows',r.rows))}
 }catch(e){if(at===epoch&&lookup.current(t))note('lookup-status','Lookup unavailable: '+e.message)}});
}
