const test=require("node:test"), assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const nodes=new Map(), node=id=>{if(!nodes.has(id))nodes.set(id,{hidden:true,replaceChildren(){},append(){}});return nodes.get(id);};
const ctx=vm.createContext({document:{getElementById:node,createElement:node},URLSearchParams});
vm.runInContext(fs.readFileSync("protocol2proof/shared_web/shared.js","utf8"),ctx);
test("amendment preview only targets the authorized server-declared adjacent version",()=>{
  assert.equal(vm.runInContext('authorizedAmendment({studies:[{key:"x:1",next_version:"2"},{key:"x:2"}]},"x:1")',ctx),"2");
  for(const scope of ['{studies:[{key:"x:1",next_version:"2"},{key:"y:2"}]}','{studies:[{key:"x:1",next_version:"1"},{key:"x:2"}]}','{studies:[{key:"x:1"},{key:"x:3"}]}'])
    assert.equal(vm.runInContext('authorizedAmendment('+scope+',"x:1")',ctx),null);
});
test("a late comparison cannot overwrite a newly selected version",async()=>{
  let respond;
  ctx.fetch=()=>new Promise(r=>{respond=r;});
  vm.runInContext('actor={studies:[{key:"x:1",next_version:"2"},{key:"x:2"}]};current="/shared/x/1";',ctx);
  node("study").value="x:1";
  const old=node("amend-preview").onclick();
  assert.equal(typeof respond,"function");
  vm.runInContext('generation++; resetAmendment();',ctx);
  respond({ok:true,json:async()=>({statuses:{A:"new"},approvals_transferred:0,clinical_signoff:false})});
  await old;
  assert.equal(node("amend-results").hidden,true);
});
