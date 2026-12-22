import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const web=new URL('../',import.meta.url);
test('local-only engineering tools remain explicitly scoped and accessible', async()=>{
 const h=await readFile(new URL('index.html',web),'utf8');
 for(const s of ['Local engineering desk','engineering-status','engineering-file','engineering-persona','engineering-question','engineering-lineage','engineering-dmp','No file is saved','Independent clinical review'])assert.ok(h.includes(s),s);
 const a=await readFile(new URL('app.js',web),'utf8');
 assert.ok(a.includes('setEngineeringScope(scope,null)'));assert.ok(a.includes('setEngineeringScope(scope,payload)'));
});
test('no remote URL, storage or HTML injection sink in desk; cap before send',async()=>{
 const js=await readFile(new URL('engineering-desk.js',web),'utf8');
 assert.doesNotMatch(js,/innerHTML|outerHTML|localStorage|sessionStorage|insertAdjacentHTML|https?:\/\//);
 assert.match(js,/file\.size/);assert.match(js,/AbortController/);
});

test('fixture bundles appear only for Lantern Workbook 1 and never claim sponsor validation',async()=>{
 const h=await readFile(new URL('index.html',web),'utf8'), js=await readFile(new URL('engineering-desk.js',web),'utf8');
 assert.match(h,/id="engineering-deliveries" hidden/);
 for(const kind of ['sponsor','define'])assert.ok(h.includes('/api/demo/sponsor-delivery/'+kind));
 assert.ok(h.includes('No actual sponsor approval'));assert.ok(h.includes('XSD validation is not run'));
 assert.ok(js.includes("el('deliveries').hidden=!isFictionalWorkbook"));
});
