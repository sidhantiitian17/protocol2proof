import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {protocolType} from '../draft-impact.js';import {worksheetSummary} from '../draft-values.js';
test('a protocol is sent with the type its name shows',()=>{
 assert.equal(protocolType('a.JSON'),'application/json');assert.equal(protocolType('My plan.v2.pdf'),'application/pdf');
 assert.match(protocolType('b.docx'),/wordprocessingml/);assert.equal(protocolType('old.doc'),null);assert.equal(protocolType('x'),null);
});
test('a worksheet summary counts by sheet',()=>{
 assert.equal(worksheetSummary({ready:3,reviewer:'Pat',counts:{Variables:2,'Test cases':1}}),'3 new answers from Pat (Variables: 2, Test cases: 1).');
 assert.equal(worksheetSummary({ready:0,reviewer:'Pat',counts:{}}),'Nothing new to save from Pat.');
});
test('both pages offer the same document and worksheet controls',async()=>{
 for(const page of ['studio.html','index.html']){const html=await readFile(new URL('../'+page,import.meta.url),'utf8');
  for(const id of ['draft-file','draft-read','draft-sheet-get','draft-sheet-file','draft-sheet-check','draft-sheet-save','draft-sheet-result'])assert.equal(html.split(`id="${id}"`).length,2,page+' '+id)}
});
