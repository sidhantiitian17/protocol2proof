import test from 'node:test';import assert from 'node:assert/strict';import {readFileSync} from 'node:fs';
const load=n=>readFileSync(new URL('../'+n,import.meta.url),'utf8');
test('Studio preserves all existing scoped controls without duplicate identities',()=>{const studio=load('studio.html'),ids=x=>[...x.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids(studio)).size,ids(studio).length);for(const id of ids(load('index.html')))assert.ok(ids(studio).includes(id),id);assert.match(studio,/not authorization/);assert.match(studio,/href="\/evidence"/)});
test('tab controls and panels are paired and safe',()=>{const s=load('studio.html');for(const [,id] of s.matchAll(/role="tab" aria-controls="([^"]+)"/g))assert.ok(s.includes('id="'+id+'"'));assert.doesNotMatch(load('studio.js'),/innerHTML|localStorage|fetch\(/);assert.match(load('studio.js'),/ArrowRight/)});
test('queue summaries separate local dispositions, focus and blocking issues',async()=>{
 const {queueSummary}=await import('../studio-queue.js');
 const q=queueSummary([{state:'stale'},{state:'approved'},{kind:'transfer',state:'rejected'}],[{'Blocks reviewed export':'Yes'},{'Blocks reviewed export':'No'}],'outputs');
 assert.deepEqual(q,{todo:0,approved:0,rejected:1,total:1,all:3,blocked:1});
});
