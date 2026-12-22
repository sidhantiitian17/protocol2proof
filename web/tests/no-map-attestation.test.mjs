import test from 'node:test';
import assert from 'node:assert/strict';
import {canAttestCrosswalk,crosswalkAttestation} from '../logic.js';
const row={state:'documented_no_map',review_status:'documented_no_map',reason:'Collection only.',review_key:'f'.repeat(64),channel:'EDC',target:null,obligation_id:'o',component_id:'c',mapping_id:'m',decision_id:'d',
 usage_fields:{form_oid:'F',field_oid:'I',cdash_variable:'VSORRES',scheduled:true,log:false,anchor:{design_id:'D',timeline_id:'T',instance_id:'I',encounter_id:'V',condition:null,condition_scopes:[]}}};
test('exact collection-only occurrence sends a local attestation only',()=>{
 assert.equal(canAttestCrosswalk(row),true);
 assert.deepEqual(crosswalkAttestation('build',row,' Reviewer ',' Collection only '),{build_id:'build',review_key:row.review_key,reviewer:'Reviewer',reason:'Collection only',attest:true});
});
test('no-map without matching identity and scoped usage stays unavailable',()=>{
 const u=row.usage_fields;
 for(const change of [{usage_fields:undefined},{usage_fields:{}},{review_key:'unbound'},{mapping_id:''},{target:'QS.QSORRES'},{channel:'vendor'},{reason:''},{local_attestation:{}},{state:'ambiguous'},{usage_fields:{...u,anchor:{}}},{usage_fields:{...u,field_oid:null}},{usage_fields:{...u,anchor:{...u.anchor,encounter_id:null}}},{usage_fields:{...u,log:false,scheduled:false}}]){
  const bad={...row,...change};assert.equal(canAttestCrosswalk(bad),false);assert.throws(()=>crosswalkAttestation('build',bad,'R','test'));
 }
});
