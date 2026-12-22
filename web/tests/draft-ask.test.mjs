import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {modelNote,cite} from '../draft-ask.js';
import {qualityCount} from '../study-draft.js';
test('the page says where a question goes before it is asked',()=>{
 assert.match(modelNote({model:'tiny',host:'model.example',problem:''}),/tiny at model\.example.*sent there/);assert.match(modelNote({model:null,host:null,problem:''}),/No language model/);assert.equal(modelNote({model:null,host:null,problem:'Set both.'}),'Set both.');
});
test('sentences carry their source numbers',()=>assert.equal(cite({text:'Three forms.',sources:[1,3]}),'Three forms. [1][3]'));
test('automatic check totals',()=>assert.deepEqual(qualityCount([{Result:'Pass'},{Result:'Pass'},{Result:'Fix'},{Result:'Nothing to check'}]),[['Fix',1],['Look at',0],['Pass',2]]));
test('model text is never parsed as HTML',async()=>assert.doesNotMatch(await readFile(new URL('../draft-ask.js',import.meta.url),'utf8'),/innerHTML|insertAdjacentHTML/));
