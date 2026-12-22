import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {matching,countText} from '../draft-map.js';import {proposed} from '../draft-values.js';import {modelNote} from '../draft-ask.js';
const list=[{id:'Form:QG',kind:'Form',label:'Grip Strength'},{id:'Field:QG.A',kind:'Field',label:'Grip result'},{id:'Visit:ENC-01',kind:'Visit',label:'Week 4'}];
test('every word must match the kind, code or name',()=>{
 assert.deepEqual(matching(list,'grip form').map(e=>e.id),['Form:QG']);assert.equal(matching(list,'grip').length,2);assert.deepEqual(matching(list,'  '),[]);assert.equal(matching(list,'grip',1).length,1);
 assert.equal(countText({kind:'Form',total:3}),'Form (3)');
});
test('only empty cells with a proposal are offered',()=>assert.deepEqual(proposed([{key:'a',proposal:'QS',value:''},{key:'b',proposal:'QS',value:'MK'},{key:'c',proposal:'',value:''}]).map(v=>v.key),['a']));
test('a model is named only when it runs on this device',()=>{
 assert.match(modelNote({model:'tiny',host:'127.0.0.1'}),/tiny on this device.*Nothing leaves/);assert.match(modelNote({model:'tiny',host:'x.example'}),/Local search only/);assert.match(modelNote({problem:'Ignored.'}),/^Ignored\. Local search only/);
});
test('the map never parses text as HTML and both pages carry its parts',async()=>{
 assert.doesNotMatch(await readFile(new URL('../draft-map.js',import.meta.url),'utf8'),/innerHTML|insertAdjacentHTML/);
 for(const page of ['studio.html','index.html']){const html=await readFile(new URL('../'+page,import.meta.url),'utf8');for(const id of ['draft-map-panel','draft-map-find','draft-map-found','draft-map-view','draft-package','draft-package-reviewed'])assert.equal(html.split(`id="${id}"`).length,2,page+' '+id)}
});
