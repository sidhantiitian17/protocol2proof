import test from 'node:test';
import assert from 'node:assert/strict';
import * as logic from '../logic.js';

test('identity refusal overrides a structurally clean build; counts cannot imply a completed M11 evaluation',()=>{
 const r=logic.reviewReadiness({verification:{ok:true},readiness:{status:'draft_review_required',unresolved_rows:0,blockers:['HUMAN_REVIEW_REQUIRED']},source_binding:{scope:'conflicting_companion',blockers:['IDENTITY_MISMATCH']},reconciliation:{readiness:'review_required',counts:{matches:0},issues:[{code:'IDENTITY_MISMATCH'}]}});
 assert.equal(r.structure,'Passed structural checks only');assert.equal(r.coverage,'Not evaluated: companion identity conflict');
 assert.equal(r.clinical,'Not clinically validated');assert.equal(r.unresolved,0);assert.ok(r.blockers.includes('IDENTITY_MISMATCH'));
});
test('missing readings do not become healthy zero and unsafe row never reads as accepted',()=>{
 const r=logic.reviewReadiness({});assert.equal(r.unresolved,null);assert.equal(r.coverage,'Not supplied');
 assert.equal(logic.draftStateLabel({state:'accepted',blockers:['MISSING_SOURCE']}),'Blocked draft · prior local decision exists');
 assert.equal(logic.draftStateLabel({state:'accepted',blockers:[]}),'Locally accepted draft');
});

test('crosswalk attestation is restricted to evidence-checked row with actual identity, reviewer and reason; no duplicate or clinical signoff',()=>{
 const r={review_key:'key',state:'evidence_checked',review_status:'evidence_checked'};
 assert.deepEqual(logic.crosswalkAttestation('build',r,' Demo SME ',' Fixture evidence '),{build_id:'build',review_key:'key',reviewer:'Demo SME',reason:'Fixture evidence',attest:true});
 for(const fail of [{...r,state:'unmapped'}, {...r,review_status:'sme_accepted_local_attestation'}, {...r,local_attestation:{seq:1}}, {...r,review_key:null}])assert.throws(()=>logic.crosswalkAttestation('build',fail,'Reviewer','Reason'));
 assert.throws(()=>logic.crosswalkAttestation('build',r,' ','Reason'));
 assert.equal(logic.endpoint('crosswalk','orbit','1'),'/api/crosswalk?study=orbit&version=1');
 assert.equal(logic.endpoint('crosswalk-review','orbit','1'),'/api/crosswalk-review?study=orbit&version=1');
});
