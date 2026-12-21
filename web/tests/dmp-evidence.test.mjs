import test from 'node:test';
import assert from 'node:assert/strict';
import * as L from '../logic.js';
test('DMP review exposes only source-bound metadata and keeps decisions pending',()=>{
 const good={value:'Example role',pointer:'D.xlsx#DMP_Items!E2',workbook_sha256:'b'.repeat(64)};
 const packet={status:'requires_study_evidence',item_metadata:{responsible_role:good,unbound:{...good,workbook_sha256:null}},
   report_metadata:{visit_filter:{...good,value:'Source visits'}},required_evidence:['CITE_STUDY_APPLICABILITY','CONFIRM_REPORT_FILTER']};
 const result=L.dmpReviewEvidence(packet);
 assert.equal(result.fields.length,2);assert.equal(result.fields[0].label,'Item: responsible role');
 assert.equal(result.fields[0].value,'Example role');assert.equal(result.fields[0].source,good.pointer);
 assert.equal(result.fields[1].label,'Report: visit filter');assert.match(result.missing.join(' '),/study applicability/i);
 assert.deepEqual(L.dmpReviewEvidence({...packet,status:'approved'}),{fields:[],missing:[]});
});
