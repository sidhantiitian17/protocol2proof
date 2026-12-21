export const families = [
  ['ecrf','eCRF'],['cdash','CDASH'],['collation','Collation'],['dta','DTA'],
  ['edit_checks','Edit checks'],['dmp','DMP'],['reports','Reports'],['sdtm','SDTM']
];
export function rowsFor(data,key){
  const rows=data?.artifacts?.[key]; return Array.isArray(rows)?rows:null;
}
export function summaries(data){
  const sets=families.map(([key])=>rowsFor(data,key)).filter(Array.isArray);
  return {obligations:Array.isArray(data?.study?.obligations)?data.study.obligations.length:null,
    artifacts:sets.length===families.length?sets.reduce((n,s)=>n+s.length,0):null,available:sets.length};
}
export const pretty=v=>v===null||v===undefined?'Not supplied':typeof v==='object'?JSON.stringify(v,null,2):String(v);
export const stateOf=r=>String(r?.review_state??r?.state??'Not supplied');
export function findRows(rows,query,state=''){
  const term=query.trim().toLowerCase();
  return rows.filter(r=>(!state||stateOf(r).toLowerCase()===state.toLowerCase())&&(!term||pretty(r).toLowerCase().includes(term)));
}
export function evidenceFor(r){
  const v=r?.evidence; return v===null||v===undefined?[]:Array.isArray(v)?v:[v];
}
export const titleOf=r=>[r?.title,r?.activity_name,r?.question,r?.label,r?.description,r?.concept,r?.kind,r?.form_oid,r?.name,r?.field_name,r?.requirement,r?.activity,r?.rule,r?.statement,r?.text,r?.form_name,r?.variable,r?.domain].find(x=>typeof x==='string'&&x.trim())??String(r?.id??'Untitled record');

export function impactRows(delta){
  const result=[];
  for(const [key,group] of [['added','Added'],['modified','Modified'],['removed','Removed'],['approvals','Review']]){
    if(!Array.isArray(delta?.[key]))continue;
    for(const x of delta[key]){
      const fields=Array.isArray(x.changed_fields)?x.changed_fields:[];
      const detail=key==='approvals'?[x.status,x.reason].filter(Boolean).join(': ')||'Not supplied':fields.join(', ')||'No fields listed';
      result.push({group,id:x.id??x.row_id??'ID not supplied',family:x.family??'Family not supplied',detail});
    }
  }
  return result;
}
const localRoutes=new Set(['study','question','queue','export','candidate-matrix','evidence-gaps','evidence-ladder/report','decision','history','amend','compare','source','what-if','crosswalk','crosswalk-review','dmp-candidates','crosswalk-preparation','field-evidence','occurrence-scope','sponsor-usage-template','sponsor-draft.xlsx']);
export function endpoint(route,study,version,extra={}){
 if(!localRoutes.has(route)||!study||!version)throw Error('A local study version is required.');
 const params=new URLSearchParams({study,version});
 for(const [k,v] of Object.entries(extra)){if(!['q','persona','other_study','other_version','pointer','offset','limit','form_oid','field_oid','download','build_id','obligation_id','protocol_sha256'].includes(k))throw Error('Unexpected scope parameter');params.set(k,v)}
 return '/api/'+route+'?'+params.toString();
}
// A local draft choice can never substitute for the server's current evidence check.
export function draftChoices(row){
 if(!Array.isArray(row?.blockers)||row.blockers.length)return {decisions:['reject'],classifications:[]};
 return {decisions:['accept','reject','reclassify'],classifications:row.classification==='Reused'?['New','Modified','Reused']:['New','Modified']};
}
export function watchResultInputs(inputs,clear){
 let generation=0;
 const invalidate=()=>{generation++;clear()};
 for(const [input,event] of inputs)input.addEventListener(event,invalidate);
 return {begin:()=>++generation,current:token=>token===generation};
}
export function makeDecision(build,row,values){
 const out={build_id:build,family:row?.family,row_id:row?.row_id,expected_token:row?.expected_token,
  decision:values?.decision,reviewer:values?.reviewer?.trim(),reason:values?.reason?.trim()};
 if(Object.values(out).some(v=>typeof v!=='string'||!v.trim())||!['accept','reject','reclassify'].includes(out.decision))throw Error('Select a current queue item, decision, reviewer, and reason.');
 const allowed=draftChoices(row);
 if(!allowed.decisions.includes(out.decision))throw Error('Incomplete or blocked evidence. Only rejection is available for this draft.');
 if(out.decision==='reclassify'){if(!allowed.classifications.includes(values.classification))throw Error('Choose a supported classification; reuse needs an existing source match.');out.classification=values.classification}
 return out;
}
export function conflictText(code){
 if(code==='BLOCKED_EVIDENCE')return 'Evidence is blocked. Review the cited inputs before making a new decision.';
 if(code==='DUPLICATE_DECISION')return 'This decision is already recorded. Inspect local history before taking further action.';
 if(code==='STALE_TOKEN'||code==='STALE_BUILD')return 'The row or build changed. Inspect the refreshed record before deciding.';
 return 'The server reported a conflict. Inspect local history and the refreshed queue before retrying.';
}
export function comparisonStats(delta){
 const c=delta?.cross_study;if(!c||!['shared','only_before','only_after'].every(k=>Array.isArray(c[k])))return null;
 return Object.fromEntries(['shared','only_before','only_after'].map(k=>[k,c[k].length]));
}
export function studyChoices(payload){
 return Array.isArray(payload?.studies)?payload.studies.filter(s=>typeof s?.id==='string'&&Array.isArray(s.versions)&&s.versions.length>0):[];
}

export function nextVersion(versions,current){const i=versions.indexOf(current);return i>=0&&i+1<versions.length?versions[i+1]:null}

// The compiler's artifact warning stream includes ledger warnings. Count each
// exact warning once and preserve where it appeared, not an inferred origin.
export function warningSummary(data){
 const entries=new Map();let supplied=0;
 for(const [label,rows] of [['Study ledger',data?.study?.warnings],['Combined artifact output',data?.artifacts?.warnings]]){
   if(!Array.isArray(rows))continue;supplied++;
   for(const warning of rows){
     const key=JSON.stringify(warning,(_,value)=>value&&typeof value==='object'&&!Array.isArray(value)?
       Object.fromEntries(Object.entries(value).sort(([a],[b])=>a<b?-1:a>b?1:0)):value);
     if(!entries.has(key))entries.set(key,{warning,sources:[]});
     const item=entries.get(key);if(!item.sources.includes(label))item.sources.push(label);
   }
 }
 return {count:supplied?entries.size:null,supplied,entries:[...entries.values()]};
}

export function reviewReadiness(data){
 const rec=data?.reconciliation??{}, binding=data?.source_binding??{}, rd=data?.readiness??{};
 const issues=Array.isArray(rec.issues)?rec.issues:[];
 const conflict=binding.scope==='conflicting_companion'||issues.some(i=>['IDENTITY_MISMATCH','IDENTITY_UNVERIFIED'].includes(i?.code));
 const status=rec.readiness??rec.status;
 const structure=data?.verification?.ok;
 return {structure:structure===true?'Passed structural checks only':structure===false?'Structural issues found':'Not supplied',
  coverage:conflict?'Not evaluated: companion identity conflict':!status||status==='not_provided'?'Not supplied':status==='schedule_cells_match'?'Evaluated schedule cells match; narrative not validated':'Review required: '+String(status),
  clinical:'Not clinically validated',unresolved:Number.isInteger(rd.unresolved_rows)?rd.unresolved_rows:null,
  blockers:[...new Set([...(Array.isArray(rd.blockers)?rd.blockers:[]),...(Array.isArray(binding.blockers)?binding.blockers:[]),...issues.map(i=>i?.code).filter(Boolean)])]};
}
export function draftStateLabel(row){
 if(row.state==='stale'&&row.stale_reason==='UPSTREAM_REVIEW_CHANGED')return 'Stale draft decision · upstream review changed';
 if(row.state==='accepted'&&(!Array.isArray(row.blockers)||row.blockers.length))return 'Blocked draft · prior local decision exists';
 return ({accepted:'Locally accepted draft',pending:'Pending draft',stale:'Stale draft decision',rejected:'Locally rejected draft',reclassified:'Locally reclassified draft'})[row.state]??'State not supplied';
}

export function canAttestCrosswalk(r){
 const text=v=>typeof v==='string'&&!!v.trim();
 if(!r||r.review_status!==r.state||r.local_attestation||!text(r.review_key))return false;
 if(r.state==='evidence_checked')return true;
 // Only the GET endpoint validates source bytes; the POST never accepts client usage/target data.
 const u=r.usage_fields,a=u?.anchor;
 return r.state==='documented_no_map'&&r.channel==='EDC'&&r.target===null&&
  /^[a-f0-9]{64}$/.test(r.review_key)&&[r.reason,r.obligation_id,r.mapping_id,r.component_id,r.decision_id,u?.form_oid,u?.field_oid,u?.cdash_variable,a?.design_id,a?.timeline_id,a?.instance_id].every(text)&&
  ['encounter_id','condition','condition_scopes'].every(k=>Object.hasOwn(a,k))&&
  typeof u.scheduled==='boolean'&&typeof u.log==='boolean'&&(u.scheduled||u.log)&&(!u.scheduled||text(a.encounter_id));
}
export function crosswalkAttestation(build,row,reviewer,reason){
 if(typeof build!=='string'||!build.trim()||!canAttestCrosswalk(row)||!reviewer?.trim()||!reason?.trim())
   throw Error('Select an evidence-checked mapping and supply a reviewer and reason.');
 return {build_id:build,review_key:row.review_key,reviewer:reviewer.trim(),reason:reason.trim(),attest:true};
}

// Keep review workload counts independent from adjudication, and never mutate source rows.
export function triagePage(rows,obligations,{page=1,status='',channel='',search=''}={}){
 const byId=new Map((obligations??[]).map(x=>[x.id,x]));
 const needle=search.trim().toLowerCase(), matches=[];
 for(const row of rows??[]){
  const ob=byId.get(row.obligation_id)??{}, state=row.state??'unknown';
  const label=[ob.activity_name??ob.concept,ob.visit_label].filter(Boolean).join(' · ')||row.obligation_id||'Unnamed obligation';
  if(channel&&row.channel!==channel)continue;
  if(status==='needs_review' ? ['evidence_checked','documented_no_map'].includes(state) : status&&state!==status)continue;
  if(needle&&![label,row.obligation_id,row.review_key,row.reason,row.mapping_id,row.component_id,row.channel,state].some(s=>String(s??'').toLowerCase().includes(needle)))continue;
  matches.push({row,label});
 }
 const pages=Math.max(1,Math.ceil(matches.length/20)), current=Math.max(1,Math.min(Math.floor(Number(page))||1,pages));
 return {items:matches.slice((current-1)*20,current*20),total:matches.length,pages,page:current};
}

export function blockerSummary(codes){
 const reasons={UPSTREAM_REVIEW_REJECTED:'upstream draft rejected',UPSTREAM_REVIEW_RECLASSIFIED:'upstream draft reclassified',UPSTREAM_REVIEW_STALE:'upstream review is stale'};
 return (codes??[]).map(code=>reasons[code]??String(code).replaceAll('_',' ').toLowerCase()).join(' · ');
}
export function preparationPage(p){
 if(p?.scope!=='candidate_preparation_only'||!Array.isArray(p.rows)||!Number.isSafeInteger(p.total)||!Number.isSafeInteger(p.offset)||!Number.isSafeInteger(p.limit)||p.offset<0||p.limit<1||p.total<0||p.rows.length!==Math.min(p.limit,Math.max(0,p.total-p.offset))||p.offset>p.total)throw Error('Candidate preparation page not confirmed.');
 const end=p.offset+p.rows.length;
 return {rows:p.rows,total:p.total,start:p.rows.length?p.offset+1:0,end,previous:p.offset>0?Math.max(0,p.offset-p.limit):null,next:end<p.total?end:null};
}
export function preparationHint(c){
 const refs=v=>(Array.isArray(v)?v:[]).filter(r=>typeof r?.pointer==='string'&&r.pointer&&typeof r.source_sha256==='string'&&/^[a-f0-9]{64}$/i.test(r.source_sha256));
 return {type:({form_item:'Form item proposal',registered_assay:'Vendor assay proposal'})[c?.kind]??'Unclassified proposal',
  references:refs(c?.evidence), targets:(Array.isArray(c?.targets)?c.targets:[]).filter(t=>t?.basis==='dictionary_metadata_only'&&typeof t.target==='string'&&t.target.trim())
  .map(t=>({label:'Dictionary hint only',target:t.target,condition:t.where??null,references:refs(t.evidence)}))};
}

// Reviewer reading material only. A valid workbook digest identifies a source, not a clinical approval.
export function dmpReviewEvidence(packet) {
 const fields=[],missing=[];
 if(packet?.status!=='requires_study_evidence')return {fields,missing};
 for(const [group,records] of [['Item',packet.item_metadata],['Report',packet.report_metadata]]) {
  for(const [name,cell] of Object.entries(records??{})) {
   if(typeof cell?.pointer!=='string'||!cell.pointer||!/^[0-9a-f]{64}$/.test(cell.workbook_sha256)||
     !['string','number'].includes(typeof cell.value))continue;
   fields.push({label:group+': '+name.replaceAll('_',' '),value:String(cell.value),source:cell.pointer,digest:cell.workbook_sha256});
  }
 }
 for(const code of Array.isArray(packet.required_evidence)?packet.required_evidence:[]){
  if(typeof code==='string')missing.push(code.toLowerCase().replaceAll('_',' '));
 }
 return {fields,missing};
}

// This local work packet is deliberately not the import schema for a sponsor decision.
const sha=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
const words=v=>Array.isArray(v)?v.filter(x=>typeof x==='string'&&x.trim()):[];
function catalogueRefs(rs){return Array.isArray(rs)?rs.filter(x=>x&&typeof x.pointer==='string'&&
 ((x.pointer.includes('#')&&sha(x.source_sha256))||(x.pointer.startsWith('fixture:')&&x.source_sha256===null))):[];}
export function priorityRows(rows,only){return only?rows.filter(r=>['ambiguous','unresolved'].includes(r.state)):rows}
export function propertyOptions(row){return (Array.isArray(row.property_field_candidates)?row.property_field_candidates:[]).filter(c=>
 c?.importable===false&&c.form_oid&&c.field_oid&&c.property_id&&words(c.property_evidence).length&&sha(c.component_sha256)&&catalogueRefs(c.evidence).length)}
export function reviewPacket(scope,row,c,p){
 if(!scope?.study||!scope.version||row?.channel!=='EDC'||!row.obligation_id||!sha(row.obligation_sha256)||!words(row.evidence).length||
 !c?.form_oid||!c.field_oid||!sha(c.component_sha256)||p?.schema!=='protocol2proof.field-dictionary-evidence.v1'||p.scope!=='dictionary_only'||
 p.importable!==false||p.sme_accepted!==false||p.form_oid!==c.form_oid||p.field_oid!==c.field_oid||p.component_sha256!==c.component_sha256||
 !catalogueRefs(p.evidence).length||!catalogueRefs(c.evidence).some(a=>catalogueRefs(p.evidence).some(b=>a.pointer===b.pointer&&a.source_sha256===b.source_sha256))||
 (p.targets||[]).some(t=>t.applicability!=='not_evaluated'))throw Error('Study row and source dictionary could not be bound. No packet created.');
 const {form_oid,field_oid,component_sha256,evidence,annotation,collection_note,acquisition_role,source_list,targets}=p;
 return {schema:'protocol2proof.local-field-review.v1',status:'pending_review',importable:false,sme_accepted:false,clinical_validation:'not_established',
 study:scope.study,version:scope.version,channel:row.channel,obligation_id:row.obligation_id,obligation_sha256:row.obligation_sha256,protocol_refs:words(row.evidence),
 property:c.property_id?{id:c.property_id,source_refs:words(c.property_evidence)}:null,missing:words(row.missing),
 dictionary:{form_oid,field_oid,component_sha256,evidence:catalogueRefs(evidence),annotation,collection_note,acquisition_role,source_list,targets},purpose:'Private reviewer work only; no mapping or decision has been recorded.'};
}

export function matrixPreview(data){
 if(data?.schema!=='candidate-matrix/1'||data.review_only!==true||data.clinical_signoff!==false||data.importable!==false||!Array.isArray(data.rows))throw Error('Expected private review hypotheses.');
 for(const r of data.rows){
  if(!r?.form_oid||!r.encounter_id||r.review_state!=='pending'||r.clinical_signoff!==false||!Array.isArray(r.evidence)||!r.evidence.length||!Array.isArray(r.witnesses)||!r.witnesses.length||
   !r.witnesses.every(w=>w?.activity_id&&w.identity_basis&&w.usage_basis&&Array.isArray(w.evidence)&&w.evidence.length))throw Error('Unsupported or unevidenced candidate.');
 }
 return data.rows;
}

export function scopeCard(packet,id,protocolHash){
 if(!/^[a-f0-9]{64}$/.test(protocolHash??'')||packet?.protocol_sha256!==protocolHash||packet?.row?.id!==id||
    packet.review_only!==true||packet.clinical_signoff!==false||packet.sponsor_form_usage!==false)throw Error('Scope does not match the selected source.');
 const facts=packet.row.facts??{}, out={};for(const axis of ['encounter_id','epoch_id','condition_id']){
   const f=facts[axis];out[axis]=typeof f?.id==='string'&&f.id&&Array.isArray(f.pointers)&&f.pointers.length&&f.pointers.every(p=>typeof p==='string'&&p.startsWith('/'))?f.id:null;
 }return out;
}
export function sponsorLinks(scope,id){
 if(!scope?.study||!scope.version||!/^[a-f0-9]{64}$/.test(id??''))return null;
 return Object.fromEntries(['sponsor-draft.xlsx','sponsor-usage-template'].map(r=>[r,endpoint(r,scope.study,scope.version,{build_id:id})]));
}

export function gapPreview(r,active){
 const fail=()=>{throw Error('Gap report does not match the current study or its counts.')};
 if(r?.schema!=='evidence-gaps/1'||r.importable!==false||r.clinical_signoff!==false||r.review_only!==true||
    !r.protocol_sha256||r.protocol_sha256!==active?.source_binding?.protocol_sha256||
    r.study_id!==active?.study?.study_id||r.version!==active?.study?.version||
    !Number.isSafeInteger(r.occurrence_count)||r.occurrence_count<0||!Array.isArray(r.requests))fail();
 const keys=['missing_artifact','unknown','unknown_route','unresolved_draft','outside_declared_route','explicitly_not_required','draft_link_only'];
 return families.map(([f,label])=>{
  const raw=r.by_family?.[f];
  if(!raw||Object.keys(raw).some(k=>!keys.includes(k)))fail();
  const counts=keys.map(k=>raw[k]??0);
  if(counts.some(n=>!Number.isSafeInteger(n)||n<0)||counts.reduce((a,b)=>a+b,0)!==r.occurrence_count)fail();
  return [label,...counts];
 });
}
