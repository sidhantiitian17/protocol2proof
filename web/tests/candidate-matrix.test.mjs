import test from 'node:test';import assert from 'node:assert/strict';import {matrixPreview,endpoint} from '../logic.js';
const data={schema:'candidate-matrix/1',review_only:true,clinical_signoff:false,importable:false,rows:[{form_oid:'F',encounter_id:'LOGS',review_state:'pending',clinical_signoff:false,witnesses:[{activity_id:'a',identity_basis:'title match',usage_basis:'unconfirmed',evidence:['ptr']}],evidence:['ptr']}]};
test('only review hypotheses with traceable pending witnesses display',()=>{
 assert.equal(matrixPreview(data).length,1);assert.throws(()=>matrixPreview({...data,importable:true}));
 assert.throws(()=>matrixPreview({...data,rows:[{...data.rows[0],clinical_signoff:true}]}));
 assert.throws(()=>matrixPreview({...data,rows:[{...data.rows[0],witnesses:[]}]}));
 assert.match(endpoint('candidate-matrix','a b','1',{download:'true'}),/^\/api\/candidate-matrix\?study=a\+b&version=1&download=true$/);
});
