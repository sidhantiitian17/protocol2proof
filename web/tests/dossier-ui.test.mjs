import test from 'node:test';import assert from 'node:assert/strict';import * as L from '../logic.js';
test('candidate dossier is read-only: require exact preparation scope and a faithful known page size',()=>{
 const p={scope:'candidate_preparation_only',rows:[{state:'candidate'},{state:'unresolved'}],total:57,offset:20,limit:2};
 assert.deepEqual(L.preparationPage(p),{rows:p.rows,total:57,start:21,end:22,previous:18,next:22});
 assert.throws(()=>L.preparationPage({...p,scope:'approved'}));assert.throws(()=>L.preparationPage({...p,total:2}));
 assert.deepEqual(L.preparationPage({...p,total:0,offset:0,rows:[]}),{rows:[],total:0,start:0,end:0,previous:null,next:null});
 assert.equal(L.endpoint('crosswalk-preparation','A','1',{offset:20,limit:20}),'/api/crosswalk-preparation?study=A&version=1&offset=20&limit=20');
});
test('metadata targets stay proposals, abstain on unknown or on absent pointer/digest rather than certify an acquisition',()=>{
 const a={kind:'form_item',component_id:'Q1',metadata:{question:'Toy score'},unconfirmed:['REVIEW_REQUIRED'],evidence:[{pointer:'/dict/1',source_sha256:'a'.repeat(64)}],targets:[{target:'Q.X',basis:'dictionary_metadata_only'}]};
 const v=L.preparationHint(a);assert.equal(v.type,'Form item proposal');assert.equal(v.targets[0].label,'Dictionary hint only');assert.equal(v.references.length,1);
 const unknown=L.preparationHint({kind:'mystery',evidence:[{pointer:'/unbound'}],targets:[{target:'Q.X',basis:'unrecognized'}]});
 assert.equal(unknown.type,'Unclassified proposal');assert.deepEqual(unknown.references,[]);assert.deepEqual(unknown.targets,[]);
});
test('prior aggregate review goes stale on an upstream decision, not a clinical failure',()=>{
 assert.match(L.draftStateLabel({state:'stale',stale_reason:'UPSTREAM_REVIEW_CHANGED'}),/upstream review changed/i);
 assert.match(L.blockerSummary(['UPSTREAM_REVIEW_RECLASSIFIED']),/upstream.+reclassified/i);
 assert.doesNotMatch(L.blockerSummary(['UPSTREAM_REVIEW_STALE']),/clinical failure|approved/i);
});
