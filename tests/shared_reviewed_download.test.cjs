"use strict";
const test=require("node:test"), assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const source=fs.readFileSync("protocol2proof/shared_web/shared.js","utf8");
const SNAP="a".repeat(64), GEN="b".repeat(64);
function harness(fetch) {
  const ids=new Map();
  const el=id=>{if(!ids.has(id))ids.set(id,{hidden:true,removeAttribute(key){delete this[key];}});return ids.get(id);};
  const ctx=vm.createContext({document:{getElementById:el},fetch,URLSearchParams});
  vm.runInContext(source,ctx);
  vm.runInContext('current="/shared/test/1"; proposalData={proposals:[{state:"approved"}]};',ctx);
  return {el,ctx};
}
const response=(body, ok=true, status=200)=>({ok,status,json:async()=>body});
test("downloads stay absent until both pins and use exact approved generation for each format",async()=>{
  const calls=[];
  const {el}=harness(async path=>{calls.push(path);return response(path.endsWith("/decision-snapshot")?{sha256:SNAP}:{generation_sha256:GEN});});
  assert.equal(el("proposal-download").hidden,true);
  await el("proposal-generate").onclick();
  assert.deepEqual(calls,["/shared/test/1/decision-snapshot","/shared/test/1/approved-artifacts?snapshot_sha256="+SNAP+"&preview=true"]);
  assert.equal(el("proposal-download").href,"/shared/test/1/approved-artifacts?snapshot_sha256="+SNAP+"&generation_sha256="+GEN);
  assert.equal(el("proposal-download-xlsx").href,el("proposal-download").href+"&format=xlsx");
});
test("stale preview and stale click clear both links; route change beats in-flight generation",async()=>{
  let stale=false, release;
  const {el,ctx}=harness(async path=>{
    if(path.endsWith("/decision-snapshot"))return response({sha256:SNAP});
    if(stale)return response({detail:"Stale"},false,409);
    return response({generation_sha256:GEN});
  });
  await el("proposal-generate").onclick(); stale=true;
  await el("proposal-download-xlsx").onclick({preventDefault(){}});
  for(const id of ["proposal-download","proposal-download-xlsx"]){
    assert.equal(el(id).hidden,true);assert.equal(el(id).href,undefined);
  }
  await el("proposal-generate").onclick();
  assert.match(el("proposal-export-state").textContent,/stale/i);
  ctx.fetch=async path=>path.endsWith("/decision-snapshot")?response({sha256:SNAP}):new Promise(r=>{release=r;});
  const inFlight=el("proposal-generate").onclick();
  for(let attempt=0;!release && attempt<10;attempt++)await new Promise(setImmediate);
  assert.equal(typeof release,"function");
  vm.runInContext('generation++; resetProposalExport("New scope");',ctx);
  release(response({generation_sha256:GEN}));
  await inFlight;
  assert.equal(el("proposal-download").hidden,true);
  assert.equal(el("proposal-export-state").textContent,"New scope");
});
test("explicit form selection never defaults or accepts a value outside the server subset",()=>{
  const {ctx}=harness(async()=>response({}));
  const record='({can_approve:true,selection_required:true,forms:["A","B"],approvable_forms:["A","B"]})';
  for(const bad of ['[]','["A","A"]','["NEW:X"]','["OTHER"]'])assert.equal(vm.runInContext('proposalCanApprove('+record+','+bad+')',ctx),false);
  assert.equal(vm.runInContext('proposalCanApprove('+record+',["B"])',ctx),true);
  assert.equal(vm.runInContext('JSON.stringify(chosenProposalForms('+record+',["B"]))',ctx),'["B"]');
});
