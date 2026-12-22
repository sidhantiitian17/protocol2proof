export const stageScope=(study,version)=>JSON.stringify([study,version]);
export function acceptFile(kind,file){return Boolean(file && file.size>0 && file.size<=5*1024*1024 && (kind==='doc'?/\.(docx|pdf)$/i:/\.xlsx$/i).test(file.name))}
const $=id=>document.getElementById('intake-'+id);
const current=()=>({study:document.getElementById('study-picker').value,version:document.getElementById('version').value});
async function post(path,body,mime){const r=await fetch('/api/study-draft/'+path,{method:'POST',redirect:'error',headers:{'Content-Type':mime},body});const data=await r.json();if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'Request refused. Nothing was applied.');return data}
export function wireStudioIntake(select){
 if(!$('doc'))return;
 let epoch=0,stage=null,report=null;
 function displayReport(r){report=r;$('download').disabled=false;const text=JSON.stringify(r,null,2);$('preview').textContent=text.length>12000?text.slice(0,12000)+'\n… Display shortened. Download the full report.':text}
 $('download').addEventListener('click',()=>{if(!report)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='local-document-evidence.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});

 function reset(){epoch++;stage=null;report=null;$('download').disabled=true;$('confirm').disabled=true;$('agree').checked=false;$('preview').textContent='';$('status').textContent='No proposal selected.'}
 const invalidate=()=>{reset();$('doc').value=''};
 for(const id of ['study-picker','version'])document.getElementById(id).addEventListener('change',invalidate);
 $('doc').addEventListener('change',reset);
 $('stage').addEventListener('click',async()=>{reset();const n=epoch,file=$('doc').files[0],c=current();
 if(!acceptFile('doc',file)){$('status').textContent='Choose a DOCX or PDF up to 5 MiB.';return}
 try{const b=await post('document/preview',file,'application/octet-stream');if(n!==epoch||stageScope(...Object.values(c))!==stageScope(...Object.values(current())))return;
 if(b.confirmable===false){$('status').textContent='Inventory only for '+b.study+' · '+b.version+'. No schedule or reviewable build registered.';displayReport(b.report);return}
 if(!b.preview_id||!b.source_sha256||!b.version||!b.study)throw Error('Incomplete proposal receipt.');
 stage=b;$('status').textContent='Proposal for '+b.study+' · version '+b.version+' · source SHA-256 '+b.source_sha256;
 displayReport(b.report);$('agree').checked=false;
 }catch(e){if(n===epoch)$('status').textContent=e.message}});
 $('agree').addEventListener('change',()=>{$('confirm').disabled=!stage||!$('agree').checked});
 $('confirm').addEventListener('click',async()=>{if(!stage||!$('agree').checked)return;const n=epoch,{study,version,source_sha256,preview_id}=stage;stage=null;$('confirm').disabled=true;
 try{const b=await post('document/confirm',JSON.stringify({study,version,source_sha256,preview_id,confirm:true}),'application/json');if(n!==epoch)return;reset();await select(b);$('status').textContent=(b.added===false?'Matched the registered structured study ':'Opened ')+study+' · '+version+' locally. No clinical approval was recorded.'}
 catch(e){if(n===epoch)$('status').textContent=e.message+' Preview again before retrying.'}});
}

export function wireSheet(refresh){
 if(!$('sheet'))return;
 let stamp=0,stage=null;
 const query=()=>'?'+new URLSearchParams(current());
 function reset(){stamp++;stage=null;$('rows').replaceChildren();$('save').disabled=true;$('sheet-note').textContent='No staged values.';$('template').href='/api/study-draft/value-sheet.xlsx'+query()}
 for(const id of ['study-picker','version'])document.getElementById(id).addEventListener('change',()=>{reset();$('sheet').value=''});
 $('template').addEventListener('click',()=>{$('template').href='/api/study-draft/value-sheet.xlsx'+query()});
 $('sheet').addEventListener('change',reset);reset();
 $('inspect').addEventListener('click',async()=>{reset();const n=stamp,file=$('sheet').files[0],scope=query();
 if(!acceptFile('sheet',file)){$('sheet-note').textContent='Choose an XLSX up to 5 MiB.';return}
 try{const b=await post('value-sheet/preview'+scope,file,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');if(n!==stamp||scope!==query())return;
 if(!b.stage||!Array.isArray(b.rows))throw Error('Missing stage receipt.');
 stage={id:b.stage,scope};$('sheet-note').textContent=b.rows.length+' proposed local edits. Select each change you intend to save.';
 for(const row of b.rows){const l=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.value=row.key;
 l.append(input,document.createTextNode([row.label,row.field,String(row.value)].join(' · ')));$('rows').append(l)}
 }catch(e){if(n===stamp)$('sheet-note').textContent=e.message}});
 $('rows').addEventListener('change',()=>{$('save').disabled=!stage||!$('rows').querySelector('input:checked')});
 $('save').addEventListener('click',async()=>{const chosen=Array.from($('rows').querySelectorAll('input:checked'),i=>i.value),reviewer=$('name').value.trim(),s=stage,n=stamp;
 if(!s||s.scope!==query()||!chosen.length)return;if(!reviewer){$('sheet-note').textContent='Enter a self-declared display name.';return}
 $('save').disabled=true;stage=null;
 try{const b=await post('value-sheet/save'+s.scope,JSON.stringify({stage:s.id,selected:chosen,reviewer,confirm_local:true}),'application/json');
 if(n!==stamp||s.scope!==query())return;await refresh(current());reset();$('sheet-note').textContent=b.recorded+' selected edits saved locally. No clinical approval.'}
 catch(e){if(n===stamp)$('sheet-note').textContent=e.message+' Preview the sheet again.'}});
}
