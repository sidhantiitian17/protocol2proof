"use strict";
const $ = id => document.getElementById(id);
let csrf = "", actor, queue, current = "", generation = 0;
async function api(path, method="GET", body) {
  const opt = {method, credentials:"same-origin", cache:"no-store", headers:{}};
  if (method==="POST") { opt.headers["X-P2P-CSRF"]=csrf; if (body!==undefined) {opt.headers["Content-Type"]="application/json"; opt.body=JSON.stringify(body);} }
  const r=await fetch(path,opt);
  if (!r.ok) {
    let detail;
    try {detail=(await r.json()).detail;} catch {}
    throw Object.assign(new Error(typeof detail==="string"?detail:"Request failed"),{status:r.status});
  }
  return r.json();
}
function message(err) { $("status").textContent = err.message || String(err); }
function renderRow() {
  $("chain").replaceChildren();
  const row = queue.rows[Number($("row").value)];
  $("evidence").textContent = row ? JSON.stringify({artifact:row.family,row:row.row_id,state:row.state,evidence:row.evidence,blockers:row.blockers},null,2) : "No rows.";
  $("decision").hidden = !row || actor.role !== "reviewer";
  $("reason").value="";
  const ptr=row?.evidence.find(p=>typeof p==="string" && p.startsWith("/"));
  $("source").hidden=!ptr; if(ptr) $("source").href=current+"/source?pointer="+encodeURIComponent(ptr);
  $("action").options[0].disabled=!!row?.blockers.length;
  $("action").value=row?.blockers.length?"reject":"accept";
}
async function load() {
  const seq=++generation;
  resetAmendment();
  current=""; proposalData=null; $("proposal-select").replaceChildren(); $("proposal-select").disabled=true;
  $("proposal-feedback").textContent=""; resetProposalExport(); renderProposal();
  $("decision").hidden=true; $("row").replaceChildren(); $("evidence").textContent="Loading…"; $("history").replaceChildren();
  $("answer").hidden=true; $("answer").textContent=""; $("task-list").replaceChildren(); $("chain").replaceChildren();
  for(const id of ["export","trace","crosswalk","compare","source","persona-view","lineage"]) $(id).removeAttribute("href");
  const scope=$("study").value.split(":").map(encodeURIComponent).join("/");
  const base="/shared/"+scope;
  const [q, events]=await Promise.all([api(base+"/queue"),api(base+"/history")]);
  if(seq!==generation) return;
  current=base; queue=q;
  resetAmendment();
  $("row").replaceChildren(...q.rows.map((r,i)=>new Option(r.family+" · "+r.row_id,String(i))));
  $("lineage").href=base+"/lineage?expected_sha256="+encodeURIComponent(q.source_binding.protocol_sha256);
  $("persona").onchange=()=>{$("persona-view").href=base+"/personas/"+encodeURIComponent($("persona").value);}; $("persona").onchange();
  $("crosswalk").href=base+"/crosswalk"; $("trace").href=base+"/cell-trace?protocol_sha256="+encodeURIComponent(q.source_binding.protocol_sha256);
  $("compare-study").onchange=()=>{$("compare").href=base+"/comparison/"+$("compare-study").value.split(":").map(encodeURIComponent).join("/")}; $("compare-study").onchange();
  $("export").href=base+"/export.xlsx";
  $("history").replaceChildren(...events.map(e=>{ const el=document.createElement("li"); el.textContent=e.reviewer+" · "+e.decision+" · "+e.row_id+": "+e.reason; return el; }));
  if(!events.length) $("history").textContent="No decisions yet.";
  renderRow();
  await loadProposals(base,seq);
}
$("login").onsubmit=async event=>{event.preventDefault(); try {
  const key=$("key").value; $("key").value=""; csrf=(await api("/shared/session","POST",{user:$("user").value,key})).csrf;
  actor=await api("/shared/me"); $("who").textContent=actor.workspace+" / "+actor.user+" ("+actor.role+")";
  for(const id of ["study","compare-study"]) $(id).replaceChildren(...actor.studies.map(s=>new Option(s.key,s.key)));
  $("desk").hidden=false; $("login").hidden=true; $("status").textContent=""; await load();
} catch(e){ message(e); }};
$("study").onchange=()=>load().catch(message);
$("row").onchange=renderRow;
$("decision").onsubmit=async event=>{event.preventDefault(); if(!current || actor.role!=="reviewer") return;
  const r=queue.rows[Number($("row").value)];
  try{await api(current+"/decision","POST",{build_id:queue.build_id,family:r.family,row_id:r.row_id,expected_token:r.expected_token,decision:$("action").value,reason:$("reason").value}); await load(); $("status").textContent="Decision recorded."; }catch(e){message(e);}
};
$("logout").onclick=async()=>{try{ await api("/shared/logout","POST"); csrf=""; location.reload(); }catch(e){message(e);}};

$("question").onsubmit=async event=>{event.preventDefault();const base=current;const seq=generation;if(!base)return;
  try {const value=await api(base+"/questions?"+new URLSearchParams({q:$("query").value,expected_sha256:queue.source_binding.protocol_sha256}));
  if(seq!==generation)return; $("answer").hidden=false;
  $("answer").textContent=value.status==="supported"?JSON.stringify(value.rows,null,2):"No grounded answer: "+value.status;
  }catch(e){if(seq===generation)message(e);}};

function part(tag,text) {const e=document.createElement(tag); e.textContent=text; return e;}
$("show-tasks").onclick=async()=>{
 const seq=generation; const perspective=$("persona").value; if(!current)return;
 try {const data=await api(current+"/personas/"+encodeURIComponent(perspective)+"?limit=8");
 if(seq!==generation || perspective!==$("persona").value)return;
 const title=part("h3",data.label); const intro=part("p",data.question+" First "+data.rows.length+" of "+data.total+" tasks.");
 const cards=data.rows.map(r=>{const card=document.createElement("article");card.className="task-card";card.append(part("strong",r.family+" · "+r.id));
 const entries=Object.entries(r.facts).filter(([,v])=>v!==null && v!=="").slice(0,4);
 card.append(part("span",entries.map(([k,v])=>k.replaceAll("_"," ")+": "+String(v)).join(" · ")||"No documented facts for this task."));
 return card;}); $("task-list").replaceChildren(title,intro,...cards);}catch(e){if(seq===generation)message(e);}
};
$("show-lineage").onclick=async()=>{
 const seq=generation; const pos=$("row").value; if(!current||pos==="")return;
 try {const graph=await api(current+"/lineage?expected_sha256="+encodeURIComponent(queue.source_binding.protocol_sha256));
 if(seq!==generation || pos!==$("row").value)return;
 const selected=queue.rows[Number(pos)]; const row=graph.nodes.find(n=>n.type==="draft_row"&&n.family===selected.family&&n.row_id===selected.row_id);
 if(!row){$("chain").replaceChildren(part("p","No supported trace for this row."));return;}
 const map=new Map(graph.nodes.map(n=>[n.id,n])); const obligations=graph.edges.filter(e=>e.from===row.id && e.relationship==="derived_from").map(e=>map.get(e.to));
 const items=[part("h3","Source → obligation → draft row")];
 for(const ob of obligations.slice(0,12)){const chain=part("ol","");chain.className="trace-chain";const src=part("li","");src.append(part("strong","Cited source"));
 const cites=graph.edges.filter(e=>e.from===ob.id&&e.relationship==="cites").map(e=>map.get(e.to));
 for(const cite of cites.slice(0,3)){const a=part("a",cite.pointer);a.target="_blank";a.rel="noopener";a.href=current+"/source?pointer="+encodeURIComponent(cite.pointer);src.append(a);}
 if(cites.length>3)src.append(part("small","+"+(cites.length-3)+" additional citations in full graph"));
 if(!cites.length)src.append(part("small","No cited coordinate"));
 const obEl=part("li",ob.obligation_id);obEl.prepend(part("strong","Protocol obligation"));
 const out=part("li",row.row_id);out.prepend(part("strong",row.family+" draft"));chain.append(src,obEl,out);items.push(chain);}
 if(!obligations.length)items.push(part("p","No obligation edges recorded."));
 if(obligations.length>12)items.push(part("p","Showing 12 of "+obligations.length+" obligations. Open full artifact lineage for the rest."));
 $("chain").replaceChildren(...items);}catch(e){if(seq===generation)message(e);}
};

// Review authority is the authenticated server session, not a UI input.
let proposalData=null, proposalBusy=false;
function selectedProposal(){return proposalData?.proposals[Number($("proposal-select").value)];}
function resetProposalExport(message=""){
  for(const id of ["proposal-download","proposal-download-xlsx"]){
    $(id).removeAttribute("href"); $(id).hidden=true;
  }
  $("proposal-export-state").textContent=message;
}
function chosenProposalForms(row, selections){
  if(!row?.selection_required)return null;
  const allowed=new Set(row.approvable_forms || []);
  const chosen=[...selections].map(value=>typeof value==="string"?value:value.value);
  return chosen.length && new Set(chosen).size===chosen.length && chosen.every(value=>allowed.has(value))
    ? chosen : null;
}
function proposalCanApprove(row, selections){
  return row?.can_approve===true && !!row.forms?.length &&
    (!row.selection_required || !!chosenProposalForms(row,selections));
}
function renderProposal(){
  const row=selectedProposal();
  $("proposal-details").hidden=!row;
  $("proposal-form").hidden=!row || actor?.role!=="reviewer";
  $("proposal-generate").disabled=proposalBusy || !proposalData?.proposals.some(r=>r.state==="approved");
  $("proposal-reason").value="";
  if(!row)return;
  $("proposal-tier").textContent=row.tier || "Unclassified";
  $("proposal-state").textContent=(row.state || "pending")+(row.reason?" · "+row.reason:"");
  $("proposal-forms").textContent=(row.forms || []).join(", ") || "No supported existing form";
  $("proposal-alternatives").textContent=(row.alternatives || []).join(", ") || "None documented";
  $("proposal-cites").replaceChildren(...(row.source_refs || []).map(ref=>{
    const item=part("li","");
    if(typeof ref==="string" && ref.startsWith("/")){
      const link=part("a",ref);link.href=current+"/source?pointer="+encodeURIComponent(ref);
      link.target="_blank";link.rel="noopener";item.append(link);
    }else item.textContent=String(ref);
    return item;
  }));
  $("proposal-choice-wrap").hidden=!row.selection_required;
  $("proposal-choice").replaceChildren(...(row.approvable_forms || []).map(oid=>new Option(oid,oid)));
  $("proposal-approve").disabled=!proposalCanApprove(row,[]);
}
async function loadProposals(base,seq,keep){
  proposalData=null;
  $("proposal-select").replaceChildren();
  $("proposal-select").disabled=true;
  $("proposal-meta").textContent="Loading proposal snapshot…";
  resetProposalExport();
  renderProposal();
  try{
    const data=await api(base+"/proposals");
    if(seq!==generation)return;
    proposalData=data;
    $("proposal-select").replaceChildren(...data.proposals.map((row,i)=>new Option(row.activity_id+" · "+row.tier+" · "+row.state,String(i))));
    const selected=data.proposals.findIndex(r=>r.activity_id===keep);
    if(selected>=0)$("proposal-select").value=String(selected);
    $("proposal-select").disabled=!data.proposals.length;
    $("proposal-meta").textContent=data.proposals.length+" proposals · source "+data.source_sha256.slice(0,12);
    renderProposal();
  }catch(e){if(seq===generation)$("proposal-meta").textContent="Proposal snapshot unavailable: "+e.message;}
}
$("proposal-select").onchange=renderProposal;
$("proposal-choice").onchange=()=>{
  $("proposal-approve").disabled=!proposalCanApprove(selectedProposal(),$("proposal-choice").selectedOptions);
};
$("proposal-form").onsubmit=async event=>{
  event.preventDefault();
  const row=selectedProposal(), base=current, seq=generation, state=event.submitter?.value;
  if(proposalBusy || !row || !base || actor?.role!=="reviewer" ||
    (state!=="rejected" && !(state==="approved" && proposalCanApprove(row,$("proposal-choice").selectedOptions))))return;
  const selectedForms=state==="approved"?chosenProposalForms(row,$("proposal-choice").selectedOptions):null;
  const reason=$("proposal-reason").value;
  proposalBusy=true;resetProposalExport("The prior export is no longer current.");
  try{
    await api(base+"/proposal-decision","POST",{activity_id:row.activity_id,proposal_sha256:row.proposal_sha256,
      revision:row.revision,state,reason,...(selectedForms?{selected_forms:selectedForms}:{})});
    if(seq===generation){
      await loadProposals(base,seq,row.activity_id);
      if(seq===generation)$("proposal-feedback").textContent="Decision recorded.";
    }
  }catch(e){if(seq===generation){
    await loadProposals(base,seq,row.activity_id);
    if(seq===generation)$("proposal-feedback").textContent="Decision refused. Snapshot refreshed: "+e.message;
  }} finally{proposalBusy=false;if(seq===generation)renderProposal();}
};
$("proposal-generate").onclick=async()=>{
  const base=current,seq=generation;
  if(proposalBusy || !base || $("proposal-generate").disabled)return;
  proposalBusy=true;$("proposal-generate").disabled=true;
  resetProposalExport("Checking the current decision snapshot…");
  try{
    const snapshot=await api(base+"/decision-snapshot");
    if(seq!==generation)return;
    if(!/^[0-9a-f]{64}$/.test(snapshot.sha256))throw new Error("Invalid decision snapshot");
    const uri=base+"/approved-artifacts?snapshot_sha256="+encodeURIComponent(snapshot.sha256);
    const preview=await api(uri+"&preview=true");
    if(seq!==generation)return;
    if(!/^[0-9a-f]{64}$/.test(preview.generation_sha256))throw new Error("Invalid reviewed-artifact generation");
    const pinned=uri+"&generation_sha256="+encodeURIComponent(preview.generation_sha256);
    for(const [id,suffix] of [["proposal-download",""],["proposal-download-xlsx","&format=xlsx"]]){
      $(id).href=pinned+suffix; $(id).hidden=false;
    }
    $("proposal-export-state").textContent="Ready · snapshot "+snapshot.sha256.slice(0,12)+
      " · generation "+preview.generation_sha256.slice(0,12)+" · approved proposals only.";
  }catch(e){if(seq===generation)resetProposalExport(e.status===409?"Export is stale. Refresh and regenerate.":e.message);}
  finally{proposalBusy=false;if(seq===generation)renderProposal();}
};
for(const [id,ext] of [["proposal-download","json"],["proposal-download-xlsx","xlsx"]]){
  $(id).onclick=async event=>{
    event.preventDefault();
    const link=$(id), uri=link.href, seq=generation;
    if(link.hidden || !uri || proposalBusy)return;
    proposalBusy=true;
    try{
      const response=await fetch(uri,{credentials:"same-origin",cache:"no-store"});
      if(!response.ok)throw Object.assign(new Error("Approved export unavailable"),{status:response.status});
      const file=await response.blob();
      if(seq!==generation || link.hidden || link.href!==uri)return;
      const local=URL.createObjectURL(file);
      const a=document.createElement("a");
      a.href=local;a.download="approved-artifacts."+ext;a.click();
      setTimeout(()=>URL.revokeObjectURL(local),30000);
    }catch(e){if(seq===generation)resetProposalExport(e.status===409?"Export is stale. Refresh and regenerate.":e.message);}
    finally{proposalBusy=false;if(seq===generation)renderProposal();}
  };
}

const amendmentLabels={new:"New",removed:"Removed",review_required:"Modified or unverified · review required",
  eligible_for_reconfirmation:"Eligible for reconfirmation (not approved)",not_previously_approved:"Not previously approved"};
function authorizedAmendment(account,key){
  const row=account?.studies.find(item=>item.key===key);
  const separator=key.indexOf(":");
  if(separator<1 || typeof row?.next_version!=="string" || !row.next_version ||
    row.next_version===key.slice(separator+1))return null;
  return account.studies.some(item=>item.key===key.slice(0,separator+1)+row.next_version) ? row.next_version : null;
}
function resetAmendment(){
  $("amend-results").hidden=true;
  $("amend-rows").replaceChildren();
  $("amend-counts").replaceChildren();
  const next=current ? authorizedAmendment(actor,$("study").value) : null;
  $("amend-preview").disabled=!next;
  $("amend-state").textContent=next ? "Adjacent authorized version: "+next : "No adjacent version is available in this workspace.";
}
$("amend-preview").onclick=async()=>{
  const next=authorizedAmendment(actor,$("study").value), seq=generation, base=current;
  if(!base || !next)return;
  resetAmendment(); $("amend-preview").disabled=true; $("amend-state").textContent="Comparing versions…";
  try{
    const result=await api(base+"/proposal-amendment/"+encodeURIComponent(next));
    if(seq!==generation || base!==current || next!==authorizedAmendment(actor,$("study").value))return;
    if(result.approvals_transferred!==0 || result.clinical_signoff!==false)
      throw new Error("Invalid read-only amendment preview");
    const entries=Object.entries(result.statuses);
    if(entries.some(([,state])=>!Object.hasOwn(amendmentLabels,state)))throw new Error("Unknown amendment status");
    const counts=Object.fromEntries(Object.keys(amendmentLabels).map(state=>[state,0]));
    for(const [,state] of entries)counts[state]++;
    $("amend-rows").replaceChildren(...entries.slice(0,100).map(([id,state])=>part("li",id+" · "+amendmentLabels[state])));
    $("amend-counts").replaceChildren(...Object.entries(amendmentLabels).map(([state,label])=>part("li",label+": "+counts[state])));
    $("amend-summary").textContent="0 approvals transferred. No clinical sign-off."+
      (entries.length>100?" Showing the first 100 activities.":"");
    $("amend-state").textContent="Compared against version "+next+".";
    $("amend-results").hidden=false;
  }catch(e){if(seq===generation)$("amend-state").textContent="Preview unavailable: "+e.message;}
  finally{if(seq===generation)$("amend-preview").disabled=false;}
};
