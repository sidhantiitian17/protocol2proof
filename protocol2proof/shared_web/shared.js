"use strict";
const $ = id => document.getElementById(id);
let csrf = "", actor, queue, current = "", generation = 0;
async function api(path, method="GET", body) {
  const opt = {method, credentials:"same-origin", cache:"no-store", headers:{}};
  if (method==="POST") { opt.headers["X-P2P-CSRF"]=csrf; if (body!==undefined) {opt.headers["Content-Type"]="application/json"; opt.body=JSON.stringify(body);} }
  const r=await fetch(path,opt);
  if (!r.ok) throw new Error((await r.json()).detail || "Request failed");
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
  current=""; $("decision").hidden=true; $("row").replaceChildren(); $("evidence").textContent="Loading…"; $("history").replaceChildren();
  $("answer").hidden=true; $("answer").textContent=""; $("task-list").replaceChildren(); $("chain").replaceChildren();
  for(const id of ["export","trace","crosswalk","compare","source","persona-view","lineage"]) $(id).removeAttribute("href");
  const scope=$("study").value.split(":").map(encodeURIComponent).join("/");
  const base="/shared/"+scope;
  const [q, events]=await Promise.all([api(base+"/queue"),api(base+"/history")]);
  if(seq!==generation) return;
  current=base; queue=q;
  $("row").replaceChildren(...q.rows.map((r,i)=>new Option(r.family+" · "+r.row_id,String(i))));
  $("lineage").href=base+"/lineage?expected_sha256="+encodeURIComponent(q.source_binding.protocol_sha256);
  $("persona").onchange=()=>{$("persona-view").href=base+"/personas/"+encodeURIComponent($("persona").value);}; $("persona").onchange();
  $("crosswalk").href=base+"/crosswalk"; $("trace").href=base+"/cell-trace?protocol_sha256="+encodeURIComponent(q.source_binding.protocol_sha256);
  $("compare-study").onchange=()=>{$("compare").href=base+"/comparison/"+$("compare-study").value.split(":").map(encodeURIComponent).join("/")}; $("compare-study").onchange();
  $("export").href=base+"/export.xlsx";
  $("history").replaceChildren(...events.map(e=>{ const el=document.createElement("li"); el.textContent=e.reviewer+" · "+e.decision+" · "+e.row_id+": "+e.reason; return el; }));
  if(!events.length) $("history").textContent="No decisions yet.";
  renderRow();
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
