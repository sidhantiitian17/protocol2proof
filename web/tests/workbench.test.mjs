import {test} from 'node:test';
import assert from 'node:assert/strict';
import {endpoint,makeDecision,comparisonStats,studyChoices} from '../logic.js';
test('endpoints keep study/version and query inside a fixed local API allowlist',()=>{
 assert.equal(endpoint('question','A/B','V 2',{q:'Visit & window'}),'/api/question?study=A%2FB&version=V+2&q=Visit+%26+window');
 assert.throws(()=>endpoint('https://other.invalid','A','B'));
 assert.throws(()=>endpoint('question','','1'));
});
test('decision requires a real queue token and build, explicit reviewer, reason, and choice',()=>{
 const bind={family:'ecrf',row_id:'X',expected_token:'T',blockers:[]};
 const intent={decision:'accept',reviewer:' Reviewer ',reason:' Confirmed against excerpt '};
 assert.deepEqual(makeDecision('build',bind,intent),{build_id:'build',family:'ecrf',row_id:'X',expected_token:'T',decision:'accept',reviewer:'Reviewer',reason:'Confirmed against excerpt'});
 assert.throws(()=>makeDecision('build',{},intent)); assert.throws(()=>makeDecision('build',bind,{...intent,reason:' '}));assert.throws(()=>makeDecision('build',bind,{...intent,decision:''}));
});
test('study choices only describe available versions and never invent external studies',()=>{
 assert.deepEqual(studyChoices({studies:[{id:'a',versions:['v2']},{id:'b',versions:[]},{id:'c'}]}).map(x=>x.id),['a']);
 assert.deepEqual(studyChoices({}),[]);
});
test('semantic comparisons distinguish omitted results from observed zero matches',()=>{
 assert.deepEqual(comparisonStats({cross_study:{shared:[],only_before:[{}],only_after:[{}]}}),{shared:0,only_before:1,only_after:1});
 assert.equal(comparisonStats({}),null);
});
test('carry-forward only names the immediately following registered version',async()=>{
 const {nextVersion}=await import('../logic.js'); assert.equal(nextVersion(['base','amended','final'],'base'),'amended');assert.equal(nextVersion(['base','amended'],'amended'),null); assert.equal(nextVersion(['a'],'unknown'),null);
});
