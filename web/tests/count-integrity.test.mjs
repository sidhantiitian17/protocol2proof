import {test} from 'node:test';
import assert from 'node:assert/strict';
import {warningSummary,summaries,families} from '../logic.js';
test('inherited and repeated warnings count once, retaining both reporting surfaces',()=>{
 const w=warningSummary({study:{warnings:['S','S']},artifacts:{warnings:['S','A','A']}});
 assert.deepEqual(w,{count:2,supplied:2,entries:[{warning:'S',sources:['Study ledger','Combined artifact output']},{warning:'A',sources:['Combined artifact output']}]});
});
test('missing warning sources do not masquerade as zero warnings',()=>{
 assert.equal(warningSummary({}).count,null); assert.equal(warningSummary({study:{warnings:[]}}).supplied,1); assert.equal(warningSummary({artifacts:{warnings:[]}}).count,0);
});
test('partial family subtotal is not an artifact total; explicit empty eight-family output is zero',()=>{
 assert.equal(summaries({artifacts:{ecrf:[{id:'x'}]}}).artifacts,null);
 const all=Object.fromEntries(families.map(([k])=>[k,[]]));
 assert.equal(summaries({artifacts:all}).artifacts,0);
 all.ecrf.push({id:'x'});assert.equal(summaries({artifacts:all}).artifacts,1);
});
