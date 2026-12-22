import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {editPayload, comparisonText} from '../draft-preview.js';

test('scope is a server pin; only typed operation fields are sent',()=>{
  assert.deepEqual(editPayload('a'.repeat(64),'b'.repeat(64),'participants',{count:'74',data:'not sent'}),{source_sha256:'a'.repeat(64),basis_sha256:'b'.repeat(64),edit:{kind:'participants',count:74}});
  for(const invalid of ['',null,'2.5','1e3'])assert.throws(()=>editPayload('pin','basis','participants',{count:invalid}));
  assert.throws(()=>editPayload('pin','basis','create',{count:1}));
});
test('comparison explicitly counts ambiguity, not equivalence',()=>{
  assert.match(comparisonText({part:'Forms',shared:['A'],left:[],right:[],ambiguous:['B','C']}),/2 unresolved/);
});
test('all preview controls exist and source text never becomes active markup',async()=>{
  const js=await readFile(new URL('../draft-preview.js',import.meta.url),'utf8'),html=await readFile(new URL('../index.html',import.meta.url),'utf8');
  assert.doesNotMatch(js,/innerHTML|insertAdjacentHTML/);
  for(const [,id] of js.matchAll(/\$\('([\w-]+)'\)/g))assert.ok(html.includes('id="draft-'+id+'"'),id);
});
