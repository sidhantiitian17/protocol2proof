import test from 'node:test';
import assert from 'node:assert/strict';
import * as logic from '../logic.js';

const row={family:'sdtm',row_id:'T',expected_token:'token',classification:'New',blockers:['UNMAPPED_CODE']};
const choice=(decision,classification)=>({reviewer:'QA',reason:'Compound missing',decision,classification});
test('blocked draft can be rejected but not accepted or reclassified, even if request is constructed independently',()=>{
 assert.throws(()=>logic.makeDecision('build',row,choice('accept')),/evidence/i);
 assert.throws(()=>logic.makeDecision('build',row,choice('reclassify','Modified')),/evidence/i);
 assert.equal(logic.makeDecision('build',row,choice('reject')).decision,'reject');
});
test('missing blocker metadata is not affirmative evidence; unsubstantiated Reused is refused',()=>{
 const fresh={...row,blockers:[]}, missing={...row};delete missing.blockers;
 assert.throws(()=>logic.makeDecision('build',missing,choice('accept')),/evidence/i);
 assert.throws(()=>logic.makeDecision('build',fresh,choice('reclassify','Reused')),/reuse/i);
 assert.equal(logic.makeDecision('build',fresh,choice('accept')).decision,'accept');
 assert.equal(logic.makeDecision('build',{...fresh,classification:'Reused'},choice('reclassify','Reused')).classification,'Reused');
});
test('visible options match backend: incomplete or blocked evidence disables approval, not rejection',()=>{
 for(const x of [row, {...row,blockers:null}]){
  const allowed=logic.draftChoices(x);assert.deepEqual(allowed.decisions,['reject']);assert.deepEqual(allowed.classifications,[]);
 }
 assert.deepEqual(logic.draftChoices({...row,blockers:[]}).classifications,['New','Modified']);
});
test('editing an input clears the visible result and invalidates a pending response before resubmission',()=>{
 const field=new EventTarget();let text='old evidence';const result=logic.watchResultInputs([[field,'input']],()=>{text=''});
 const oldRun=result.begin();assert.equal(result.current(oldRun),true);
 field.dispatchEvent(new Event('input'));assert.equal(text,'');assert.equal(result.current(oldRun),false);
 const newRun=result.begin();assert.equal(result.current(newRun),true);assert.equal(result.current(oldRun),false);
});
test('different refusal reasons do not falsely claim a changed row or that no earlier decision exists',()=>{
 assert.match(logic.conflictText('BLOCKED_EVIDENCE'),/evidence/i);
 assert.match(logic.conflictText('DUPLICATE_DECISION'),/already recorded/i);
 assert.match(logic.conflictText('STALE_TOKEN'),/changed/i);
 assert.doesNotMatch(logic.conflictText('FUTURE_CODE'),/was not applied|changed/i);
});
