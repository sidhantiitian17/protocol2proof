import test from 'node:test';
import assert from 'node:assert/strict';
import {endpoint} from '../logic.js';
import {readFile} from 'node:fs/promises';
test('hypothetical preview stays in the selected study and names the no-save boundary',async()=>{
 assert.equal(endpoint('what-if','lantern','2'),'/api/what-if?study=lantern&version=2');
 const html=await readFile(new URL('../index.html',import.meta.url),'utf8');
 assert.match(html,/id="whatif-form"/);assert.match(html,/No source or review decision is changed/);
});
