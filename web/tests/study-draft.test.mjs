import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {filterItems,shownForms,scoreText} from '../study-draft.js';
import {previousVersion,changeText,countText,byTeam} from '../draft-impact.js';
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
test('a change reads as a sentence and only the first version has nothing before it',()=>{
 assert.equal(previousVersion(['1.0','2.0'],'2.0'),'1.0');assert.equal(previousVersion(['1.0','2.0'],'1.0'),null);
 assert.equal(changeText({change:'changed',aspect:'visits',before:'Week 8',after:''}),'No longer at: Week 8.');
 assert.equal(changeText({change:'changed',aspect:'value',before:'',after:'60'}),'Value: “blank” became “60”');assert.equal(changeText({change:'added',before:'',after:'day: 8'}),'Added. day: 8');
 assert.equal(countText({added:1,changed:0,removed:2}),'1 added, 2 removed');assert.deepEqual(byTeam([{team:'A',n:1},{team:'B',n:2},{team:'A',n:3}]).map(([t,r])=>[t,r.length]),[['A',2],['B',1]]);
});
test('protocol text is never parsed as HTML, and every element the script uses exists',async()=>{
 const js=(await Promise.all(['../study-draft.js','../draft-impact.js'].map(f=>readFile(new URL(f,import.meta.url),'utf8')))).join('\n'),html=await readFile(new URL('../index.html',import.meta.url),'utf8');
 assert.doesNotMatch(js,/innerHTML|insertAdjacentHTML|document\.write/);for(const [,id] of js.matchAll(/\$\('([\w-]+)'\)/g))assert.ok(html.includes(`id="draft-${id}"`),id);
});
test('amendment evidence is displayed separately from current-version authority',async()=>{
 const {amendmentHint}=await import('../study-draft.js');
 assert.equal(amendmentHint({amendment_review:'no_prior_decision'}),'');
 assert.match(amendmentHint({amendment_review:'eligible_for_reconfirmation',prior_version:'1'}),/unchanged.*new decision/i);
 assert.match(amendmentHint({amendment_review:'inputs_changed',prior_version:'1',amendment_changed:['conditions']}),/conditions.*new decision/i);
});
