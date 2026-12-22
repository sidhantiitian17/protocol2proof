import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {changedValues,parseFields,fieldLines} from '../draft-values.js';
test('only changed or confirmed values are sent',()=>{
 const items=[{key:'a',basis:'1',value:'x',state:'filled'},{key:'b',basis:'2',value:'y',state:'confirm'},{key:'c',basis:'3',value:'',state:'open'},{key:'d',basis:'4',value:'z',state:'filled'}];
 assert.deepEqual(changedValues(items,k=>({a:'x ',b:'y',c:'',d:''})[k]),[{key:'b',basis:'2',value:'y'},{key:'d',basis:'4',value:''}]);
});
test('field lines survive a round trip',()=>{
 const fields=parseFields('Length | Number\n\nSide | choice | Left; Right\nNotes',['text','number','choice']);
 assert.deepEqual(fields,[['Length','number',[]],['Side','choice',['Left','Right']],['Notes','text',[]]]);assert.deepEqual(parseFields(fieldLines(fields),['text','number','choice']),fields);
});
test('supplied text is never parsed as HTML',async()=>assert.doesNotMatch(await readFile(new URL('../draft-values.js',import.meta.url),'utf8'),/innerHTML|insertAdjacentHTML/));
