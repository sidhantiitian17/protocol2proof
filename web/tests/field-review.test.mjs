import test from 'node:test';import assert from 'node:assert/strict';import {reviewPacket,propertyOptions,priorityRows} from '../logic.js';import {endpoint} from '../logic.js';
const h='a'.repeat(64), scope={study:'synthetic',version:'1'}, ref={pointer:'fields.xlsx#Fields!3',source_sha256:h}, row={obligation_id:'A',obligation_sha256:h,channel:'EDC',state:'ambiguous',evidence:['/activity/1'],missing:['AUTHORIZED_REVIEW']}, c={form_oid:'F',field_oid:'X',component_sha256:h,property_id:'PROP',property_evidence:['/prop/1'],importable:false,evidence:[ref]},p={schema:'protocol2proof.field-dictionary-evidence.v1',scope:'dictionary_only',importable:false,sme_accepted:false,form_oid:'F',field_oid:'X',component_sha256:h,evidence:[ref],targets:[],source_list:{state:'not_resolved'}};
test('bind exact candidate, source, field and study to review packet without fabricating approval',()=>{
 const out=reviewPacket(scope,row,c,p);assert.equal(out.status,'pending_review');assert.equal(out.importable,false);assert.equal(out.study,'synthetic');assert.equal(out.property.id,'PROP');assert.deepEqual(out.dictionary.evidence,[ref]);assert.equal(out.clinical_validation,'not_established');
 for(const bad of [{field_oid:'Z'},{component_sha256:'b'.repeat(64)},{sme_accepted:true},{scope:'authorized_mapping'},{evidence:[]}])assert.throws(()=>reviewPacket(scope,row,c,{...p,...bad}));
 assert.throws(()=>reviewPacket(scope,{...row,evidence:[]},c,p));
});
test('only reviewable property suggestions display; high-priority filter is explicit',()=>{
 assert.deepEqual(propertyOptions({...row,property_field_candidates:[c,{...c,importable:true}]}),[c]);
 assert.deepEqual(priorityRows([row,{state:'candidate'},{state:'unresolved'}],true),[row,{state:'unresolved'}]);
 assert.equal(endpoint('field-evidence','s','1',{form_oid:'S&A',field_oid:'X/Y'}),'/api/field-evidence?study=s&version=1&form_oid=S%26A&field_oid=X%2FY');
});
