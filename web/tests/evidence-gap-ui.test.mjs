import test from 'node:test';import assert from 'node:assert/strict';import * as logic from '../logic.js';
const pin='d'.repeat(64), build={study:{study_id:'EXAMPLE',version:'1'},source_binding:{protocol_sha256:pin}};
const report={schema:'evidence-gaps/1',study_id:'EXAMPLE',version:'1',protocol_sha256:pin,importable:false,clinical_signoff:false,review_only:true,occurrence_count:2,
 by_family:Object.fromEntries(logic.families.map(([k])=>[k,{unknown_route:1,outside_declared_route:1}])),requests:[]};
test('gap preview requires current source and reconciles every family before presenting counts',()=>{
 assert.equal(logic.gapPreview(report,build).length,8);
 assert.throws(()=>logic.gapPreview({...report,version:'2'},build));assert.throws(()=>logic.gapPreview({...report,protocol_sha256:'a'.repeat(64)},build));
 assert.throws(()=>logic.gapPreview({...report,by_family:{...report.by_family,sdtm:{}}},build));
 assert.throws(()=>logic.gapPreview({...report,by_family:{...report.by_family,sdtm:{verified:2}}},build));
 assert.equal(logic.endpoint('evidence-gaps','my study','1'),'/api/evidence-gaps?study=my+study&version=1');
});
