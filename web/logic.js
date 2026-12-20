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
const localRoutes=new Set(['study','question','queue','export','decision','history','amend','compare','source','what-if','crosswalk','crosswalk-review']);
export function endpoint(route,study,version,extra={}){
 if(!localRoutes.has(route)||!study||!version)throw Error('A local study version is required.');
 const params=new URLSearchParams({study,version});
 for(const [k,v] of Object.entries(extra)){if(!['q','persona','other_study','other_version','pointer'].includes(k))throw Error('Unexpected scope parameter');params.set(k,v)}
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
 if(row.state==='accepted'&&(!Array.isArray(row.blockers)||row.blockers.length))return 'Blocked draft · prior local decision exists';
 return ({accepted:'Locally accepted draft',pending:'Pending draft',stale:'Stale draft decision',rejected:'Locally rejected draft',reclassified:'Locally reclassified draft'})[row.state]??'State not supplied';
}

export function canAttestCrosswalk(r){
 return r?.state==='evidence_checked'&&r.review_status==='evidence_checked'&&!r.local_attestation&&typeof r.review_key==='string'&&!!r.review_key.trim();
}
export function crosswalkAttestation(build,row,reviewer,reason){
 if(typeof build!=='string'||!build.trim()||!canAttestCrosswalk(row)||!reviewer?.trim()||!reason?.trim())
   throw Error('Select an evidence-checked mapping and supply a reviewer and reason.');
 return {build_id:build,review_key:row.review_key,reviewer:reviewer.trim(),reason:reason.trim(),attest:true};
}
