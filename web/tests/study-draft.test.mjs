import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {filterItems,shownForms,scoreText} from '../study-draft.js';
const items=['suggested','approved','rejected','stale'].map(state=>({state}));
test('items that need a person are the default list',()=>{
 assert.deepEqual(filterItems(items,'todo').map(i=>i.state),['suggested','stale']);assert.equal(filterItems(items,'all').length,4);assert.deepEqual(filterItems(items,'approved'),[items[1]]);
});
test('an approved row shows the reviewer choice, not the suggestion',()=>{
 assert.deepEqual(shownForms({state:'approved',forms:['A'],decision:{forms:['B']}}),['B']);assert.deepEqual(shownForms({state:'stale',forms:['A'],decision:{forms:['B']}}),['A']);
});
test('a missing score is explained and never shown as zero',()=>{
 assert.equal(scoreText({match_score:null,score_basis:'no score: type only'}),'no score: type only');assert.equal(scoreText({match_score:0.33,score_basis:'x'}),'33% · x');
});
test('protocol text is never parsed as HTML, and every element the script uses exists',async()=>{
 const js=await readFile(new URL('../study-draft.js',import.meta.url),'utf8'),html=await readFile(new URL('../index.html',import.meta.url),'utf8');
 assert.doesNotMatch(js,/innerHTML|insertAdjacentHTML|document\.write/);for(const [,id] of js.matchAll(/\$\('([\w-]+)'\)/g))assert.ok(html.includes(`id="draft-${id}"`),id);
});
test('amendment evidence is displayed separately from current-version authority',async()=>{
 const {amendmentHint}=await import('../study-draft.js');
 assert.equal(amendmentHint({amendment_review:'no_prior_decision'}),'');
 assert.match(amendmentHint({amendment_review:'eligible_for_reconfirmation',prior_version:'1'}),/unchanged.*new decision/i);
 assert.match(amendmentHint({amendment_review:'inputs_changed',prior_version:'1',amendment_changed:['conditions']}),/conditions.*new decision/i);
});
