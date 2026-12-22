import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const read=(path)=>readFile(new URL('../'+path,import.meta.url),'utf8').catch(()=>'');
test('review desk exposes labeled controls, keyboard destination, and live status',async()=>{
 const html=await read('index.html');
 for (const pattern of [/<html lang="en">/,/<main id="desk"/,/<label for="search"/,/<label for="version"/,/role="status"/,/id="inspector-title" tabindex="-1"/,/href="#desk"/])assert.match(html,pattern);
});
test('study reader restricts fetch to same-origin study records and safely renders text',async()=>{
 const js=await read('app.js');assert.match(js,/endpoint\('study'/); assert.match(js,/textContent/);assert.doesNotMatch(js,/innerHTML|insertAdjacentHTML|document\.write|method:\s*['"](?:POST|PUT|PATCH|DELETE)/);
});
