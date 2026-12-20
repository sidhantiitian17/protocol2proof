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
    artifacts:sets.length?sets.reduce((n,s)=>n+s.length,0):null,available:sets.length};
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
