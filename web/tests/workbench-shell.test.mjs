import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const read=path=>readFile(new URL('../'+path,import.meta.url),'utf8').catch(()=>'');
test('review controls require attributed inputs, plus study, persona, comparison, source and export',async()=>{
 const html=await read('index.html');
 for(const id of ['study-picker','persona','decision','reviewer','reason','question','other-study','other-version'])assert.match(html,new RegExp('<label for="'+id+'"'));
 for(const id of ['decision-status','lookup-status','comparison-status'])assert.match(html,new RegExp('id="'+id+'" role="status"'));
 assert.match(html,/id="export"/);assert.match(html,/Draft workbook/);
});
test('new workflow safely renders data and only posts to the bound decision endpoint',async()=>{
 const js=await read('workbench.js');assert.match(js,/request\('decision'/);assert.match(js,/409/);
 assert.doesNotMatch(js,/innerHTML|insertAdjacentHTML|document\.write|https?:\/\//);
});
