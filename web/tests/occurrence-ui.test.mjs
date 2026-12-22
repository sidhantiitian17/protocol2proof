import test from 'node:test';import assert from 'node:assert/strict';
import {scopeCard,sponsorLinks} from '../logic.js';
const h='a'.repeat(64),scope={study:'lantern',version:'1'}, row={id:'A',facts:{epoch_id:{id:'E',pointers:['/epochs/0/id']}}};
const packet={row,protocol_sha256:h,review_only:true,clinical_signoff:false,sponsor_form_usage:false};
test('card binds exact document and selected occurrence, never implies population',()=>{
 assert.equal(scopeCard(packet,'A',h).epoch_id,'E');assert.equal(scopeCard(packet,'A',h).encounter_id,null);
 assert.equal(scopeCard({...packet,row:{...row,facts:{epoch_id:{id:'E',pointers:[]}}}},'A',h).epoch_id,null);
 assert.throws(()=>scopeCard(packet,'B',h));assert.throws(()=>scopeCard(packet,'A','b'.repeat(64)));
});
test('download links bound to active study/version/build only',()=>{
 assert.equal(sponsorLinks(scope,null),null);for(const url of Object.values(sponsorLinks(scope,h))){const u=new URL(url,'http://localhost');assert.equal(u.searchParams.get('build_id'),h);assert.equal(u.searchParams.get('study'),'lantern');}
});
