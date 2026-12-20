import test from 'node:test';
import assert from 'node:assert/strict';
import {families, rowsFor, summaries, findRows, pretty, evidenceFor} from '../logic.js';

const demo = {
 study:{study_id:'FAKE-001',version:1,obligations:[{id:'O1',description:'Visit schedule',review_state:'pending',evidence:[{page:5,quote:'Sample only'}]},{id:'O2',description:'Diary entry',review_state:'stale'}]},
 artifacts:{ecrf:[{id:'X1',obligation_ids:['O1']}],dta:[]}
};
test('all eight categories are addressable without silently inserting rows',()=>{
 assert.deepEqual(families.map(x=>x[0]),['ecrf','cdash','collation','dta','edit_checks','dmp','reports','sdtm']);
 assert.deepEqual(rowsFor(demo,'ecrf'),demo.artifacts.ecrf);
 assert.deepEqual(rowsFor(demo,'dta'),[]);
 assert.equal(rowsFor(demo,'sdtm'),null);
});
test('summary counts distinguish absent families from zero rows',()=>{
 assert.deepEqual(summaries(demo),{obligations:2,artifacts:null,available:2});
 assert.deepEqual(summaries({}),{obligations:null,artifacts:null,available:0});
});
test('filter considers identifier, meaningful nested fields, and review state',()=>{
 assert.deepEqual(findRows(demo.study.obligations,'schedule','pending'),[demo.study.obligations[0]]);
 assert.deepEqual(findRows(demo.study.obligations,'o2','stale'),[demo.study.obligations[1]]);
 assert.deepEqual(findRows(demo.study.obligations,'','approved'),[]);
});
test('evidence preserves source fields and never invents a citation',()=>{
 assert.deepEqual(evidenceFor(demo.study.obligations[0]),[{page:5,quote:'Sample only'}]);
 assert.deepEqual(evidenceFor({evidence:{pointer:'FAKE source'}}),[{pointer:'FAKE source'}]);
 assert.deepEqual(evidenceFor({id:'O1'}),[]);
 assert.equal(pretty(false),'false'); assert.equal(pretty(0),'0');
});
test('real compiler keys get human-readable titles rather than opaque record IDs',async()=>{
 const {titleOf}=await import('../logic.js');
 assert.equal(titleOf({id:'O-01',activity_name:'Study interview',visit_label:'Baseline'}),'Study interview');
 assert.equal(titleOf({id:'artifact-02',question:'Date of interview?'}),'Date of interview?');
 assert.equal(titleOf({id:'DTA-01',concept:'Interview date'}),'Interview date');
});
test('amendment view lists exactly returned changes and review decisions',async()=>{
 const {impactRows}=await import('../logic.js');
 const comparison={added:[{family:'dta',id:'A',changed_fields:[]}],modified:[{family:'ecrf',id:'M',changed_fields:['target_day']}],removed:[],unchanged:[{id:'U'}],approvals:[{family:'ecrf',row_id:'M',status:'stale',reason:'timing changed'}]};
 assert.deepEqual(impactRows(comparison),[
  {group:'Added',id:'A',family:'dta',detail:'No fields listed'},
  {group:'Modified',id:'M',family:'ecrf',detail:'target_day'},
  {group:'Review',id:'M',family:'ecrf',detail:'stale: timing changed'}]);
 assert.deepEqual(impactRows(null),[]);
});
