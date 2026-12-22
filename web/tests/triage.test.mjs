import test from 'node:test';import assert from 'node:assert/strict';import * as L from '../logic.js';
const obligations=[{id:'opaque-ob-7',activity_name:'Intake diary',visit_label:'Day seven'}];
const rows=Array.from({length:517},(_,i)=>({review_key:'row-'+i,obligation_id:i===7?'opaque-ob-7':'ob-'+i,reason:i%2?'Repeated fixture mismatch':'Missing decision',state:i===7?'evidence_checked':i===9?'ambiguous':'unresolved',channel:i%2?'EDC':'vendor'}));
test('517-row input bounds page length, clamps stale page, preserves totals and source order',()=>{
 let result=L.triagePage(rows,obligations,{page:999});assert.equal(result.total,517);assert.equal(result.page,26);assert.equal(result.items.length,17);assert.equal(result.items[0].row.review_key,'row-500');
 assert.equal(L.triagePage(rows,obligations,{}).items.length,20);
});
test('search uses human activity, visit, source reason and channel/state together without promoting a candidate',()=>{
 const query=L.triagePage(rows,obligations,{search:'day SEVEN',status:'evidence_checked',channel:'EDC'});assert.equal(query.total,1);assert.match(query.items[0].label,/Intake diary.*Day seven/);
 assert.equal(L.triagePage(rows,obligations,{search:'fixture mismatch',status:'ambiguous',channel:'vendor'}).total,0);
 const unknown=L.triagePage([{review_key:'u',state:'new_unrecognized',reason:'prior match'}],[],{status:'needs_review'});assert.equal(unknown.total,1);
});
test('viewing or deferring a blocked candidate never produces an attestation request',()=>{
 const r=rows[9];const view=L.triagePage([r],[],{status:'needs_review'});assert.equal(view.items[0].row,r);assert.equal(L.canAttestCrosswalk(r),false);assert.throws(()=>L.crosswalkAttestation('build',view.items[0].row,'Test','Review'));
 assert.equal(L.endpoint('dmp-candidates','lantern','1'),'/api/dmp-candidates?study=lantern&version=1');
});
