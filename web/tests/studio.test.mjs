import test from 'node:test';import assert from 'node:assert/strict';
import {nextStep,versionLabel,firstStudy} from '../studio.js';import {matches,startAt} from '../draft-lineage.js';import {bodyOf,visitValues} from '../draft-whatif.js';import {previousVersion,tally} from '../draft-impact.js';import {forRole} from '../study-draft.js';import {shareText} from '../draft-compare.js';
const item=(state,bulk_ok,extra={})=>({state,bulk_ok,classification:'Reused',...extra});
test('the next step is one clear action',()=>{
 assert.equal(nextStep([item('suggested',true),item('suggested',false)],null).step,'strong');assert.equal(nextStep([item('approved',true),item('stale',false)],null).step,'review');assert.equal(nextStep([item('approved',true)],null).step,'download');
 assert.equal(nextStep([item('approved',true),item('suggested',false,{kind:'design'})],{items:['forms']}).step,'others');
});
test('a role sees its own items; new forms can be separated from reused ones',()=>{
 const medical={items:['new_forms','quality']};assert.equal(forRole(item('suggested',true),medical),false);assert.equal(forRole({classification:'New'},medical),true);assert.equal(forRole({kind:'quality'},medical),true);assert.equal(forRole({kind:'design'},null),true);
});
test('a study that can be drafted opens first, and what-ifs read as what-ifs',()=>{
 const list=[{id:'a',source:'synthetic'},{id:'b',source:'kit'},{id:'c',source:'kit'}];assert.equal(firstStudy(list,null).id,'b');assert.equal(firstStudy(list,'c').id,'c');assert.equal(firstStudy(list,'gone').id,'b');
 assert.equal(versionLabel('1.0-W2'),'1.0 what-if 2');assert.equal(previousVersion(['1.0','1.0-W1','2.0'],'2.0'),'1.0');assert.equal(previousVersion(['1.0','1.0-W1'],'1.0-W1'),'1.0');
});
test('search needs every word and starts at an endpoint',()=>{
 const list=[{id:'Form:A',kind:'Form',label:'Grip strength'},{id:'Endpoint:E',kind:'Endpoint',label:'Change in grip'}];assert.deepEqual(matches(list,'grip strength').map(e=>e.id),['Form:A']);assert.deepEqual(matches(list,' '),[]);assert.equal(startAt(list),'Endpoint:E');assert.equal(startAt([]),null);
});
test('what-if values keep blanks blank',()=>{
 const get=v=>k=>v[k];assert.deepEqual(bodyOf('visit',get({id:'V',day:'29',before:'',after:'3'})),{kind:'visit',id:'V',day:29,before:null,after:3});assert.deepEqual(bodyOf('participants',get({count:'90'})),{kind:'participants',count:90});
 assert.deepEqual(visitValues({columns:['USDM Encounter ID','TargetDay','WindowBefore(days)','WindowAfter(days)'],rows:[['V',29,2,3]]},'V'),{day:29,before:2,after:3});
});
test('counts name elements once',()=>{assert.equal(tally([{change:'modified',what:'A'},{change:'modified',what:'A'},{change:'unchanged',what:'B'}]),'0 added, 0 removed, 1 modified, 1 unchanged');assert.equal(shareText({shared:['a'],left:['b'],right:[]}),'1 of 2 shared')});
