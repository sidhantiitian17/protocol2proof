import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {changeText,evidenceText,matchText,rowLabel} from '../graph-model.js';

const read=name=>readFileSync(new URL('../'+name,import.meta.url),'utf8');
const html=read('home.html'), js=read('home.js'), css=read('home.css');
test('all controls have a unique destination and the home links to Studio',()=>{
 const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
 assert.equal(new Set(ids).size,ids.length);
 for(const [,id] of js.matchAll(/\$\('([\w-]+)'\)/g))if(id!=='reviewer')assert.ok(ids.includes(id),id);
 for(const text of ['aria-label="Study"','aria-label="Version"','aria-label="Ask about this study"',
  'aria-live="polite"','href="/workspace"','<svg','<aside','<details','type="module"','not for clinical use'])
  assert.ok(html.includes(text),text);
 assert.match(js,/Trace summary/);
 assert.match(css,/prefers-reduced-motion:no-preference/);
 assert.match(css,/max-width:899px/);
});
test('protocol text stays inert, no remote assets or browser persistence',()=>{
 assert.doesNotMatch([html,js,css,read('graph-model.js')].join('\n'),
  /innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|localStorage|sessionStorage|https?:\/\/|\son\w+\s*=/i);
 assert.match(js,/document\.createElement/);
 assert.match(js,/textContent/);
 assert.match(js,/dep_hash:i\.dep_hash/);
 assert.match(js,/mine!==refreshId/);
});

test('endpoint levels are short and optional',()=>{
 const endpoint={kind:'endpoint',label:'Change from baseline'};
 assert.equal(rowLabel(endpoint),endpoint.label);
 assert.equal(rowLabel({...endpoint,detail:{Level:'Primary Endpoint'}}),'Primary · Change from baseline');
 assert.equal(rowLabel({...endpoint,detail:{Level:'Secondary'}}),'Secondary · Change from baseline');
});
test('evidence and scores read as sentences, including zero and missing scores',()=>{
 assert.equal(evidenceText({kind:'Fields the protocol needs',text:'Result, Unit'}),'The protocol needs these fields: Result, Unit.');
 assert.equal(evidenceText({kind:'Protocol names the form',text:'Diary.'}),'The protocol names this form: Diary.');
 assert.equal(evidenceText({kind:'Library form',text:'Diary: Records daily symptoms.'}),'Records daily symptoms.');
 assert.equal(matchText({match_score:null}),'Matched by type of activity, so check it carefully.');
 assert.match(matchText({match_score:0}),/ 0% /);
 assert.match(matchText({match_score:0.856}),/ 86% /);
 assert.match(matchText({match_score:1,tier:'NAME'}),/Every word/);
});
test('changes name known activities and visits and hide missing identifiers',()=>{
 const nodes=new Map([['activity:ACT-20',{label:'Glucose'}],['visit:ENC-7',{label:'Screening'}]]);
 assert.equal(changeText('ACT-20, ACT-2 at ENC-7',nodes),'Glucose, Unlisted activity at Screening');
 assert.equal(changeText('Day 10',nodes),'Day 10');
 assert.equal(changeText('IN-1',nodes),'Inclusion criterion 1');
});
test('home reuses two paths and provides accessible status and decision controls',()=>{
 assert.equal(html.match(/<path /g).length,2);
 assert.match(html,/<link rel="icon" href="data:,">/);
 assert.match(html,/<progress .*aria-labelledby="progress"/);
 assert.match(js,/aria-describedby',error.id/);
 assert.match(js,/aria-invalid','true'/);
 assert.match(js,/Next decision/);
 assert.match(js,/Change decision/);
});
test('home offers the study package, a change preview and a study comparison',()=>{
 for(const id of ['package','try','versus'])assert.match(html,new RegExp('id="'+id+'"'));
 assert.match(js,/\/package\.zip/);
 assert.match(js,/Nothing is saved/);
 assert.match(js,/\/what-if\/package\.zip/);
 assert.match(js,/URL\.revokeObjectURL/);
});
