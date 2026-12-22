import test from 'node:test';
import assert from 'node:assert/strict';
import {citedRows,linkPaths,rowLinks,traceGuide,counts,ordered,overview,reviewOrder,sourceNode,summary,trace} from '../graph-model.js';

const edges=[
 ['visit','a'],['visit','other'],['endpoint','a'],['endpoint','plan'],['plan','report'],
 ['a','form'],['b','form'],['form','question'],['form','check'],['question','variable'],
 ['other','other-form'],['other-form','other-field'],['other-field','variable']
].map(([from,to])=>({from,to}));

test('a trace does not switch direction at a shared visit, form or variable',()=>{
 assert.deepEqual(trace(edges,'a'),new Set(['a','visit','endpoint','form','question','check','variable']));
 assert.deepEqual(trace(edges,'question'),new Set(['visit','endpoint','a','b','form','question','variable']));
 assert.deepEqual(trace(edges,'report'),new Set(['endpoint','plan','report']));
 assert.deepEqual(trace(edges,'isolated'),new Set(['isolated']));
});
test('linked rows rise in source order without changing the graph',()=>{
 const rows=['a','b','c','d'].map(id=>({id}));
 assert.deepEqual(ordered(rows,new Set(['d','b'])).map(n=>n.id),['b','d','a','c']);
 assert.deepEqual(ordered(rows,null).map(n=>n.id),['a','b','c','d']);
});
test('counts include empty families and the text equivalent uses names',()=>{
 const rows=[{kind:'activity',label:'Blood draw'},{kind:'form',label:'Lab'},{kind:'field'},{kind:'field'}];
 assert.deepEqual(counts(rows),{activity:1,form:1,field:2,check:0,sdtm:0,vendor:0,dmp:0,report:0});
 assert.deepEqual(summary(rows),['Activities · Blood draw','Forms · Lab','eCRF fields · 2']);
 assert.equal(overview(counts(rows),1),'1 activity became 1 form, 2 fields and 0 checks. 1 decision needs you.');
});
test('focus keeps every pending decision, exact matches first',()=>{
 const items=[{state:'suggested',kind:'transfer'},{state:'approved'},{state:'stale',kind:'quality'},
  {state:'suggested',bulk_ok:true},{state:'rejected'}];
 assert.deepEqual(reviewOrder(items,'medical'),[items[3],items[2],items[0]]);
 assert.deepEqual(reviewOrder(items,'manager'),[items[3],items[0],items[2]]);
});
test('numbered sources use identities within their own family and avoid ambiguous rows',()=>{
 const nodes=[{kind:'visit',id:'visit:A',label:'Week 1'},{kind:'form',id:'form:A'},
  {kind:'check',id:'check:B'},{kind:'activity',id:'activity:A%2FB'},{kind:'vendor',id:'vendor:T:Iron',label:'Iron'}];
 assert.equal(sourceNode({kind:'Schedule',source:'A'},nodes),nodes[1]);
 assert.equal(sourceNode({kind:'Edit check',title:'B',source:'A'},nodes),nodes[2]);
 assert.equal(sourceNode({kind:'Protocol: Activities',source:'A/B'},nodes),nodes[3]);
 assert.equal(sourceNode({kind:'Vendor test',source:'T',title:'Iron'},nodes),nodes[4]);
 assert.equal(sourceNode({kind:'Schedule',source:'Collation',title:'Schedule entries at Week 1'},[...nodes,nodes[0]]),null);
 assert.equal(sourceNode({kind:'Count',source:'A'},nodes),null);
});

test('only numbered citations highlight rows, with no expansion to neighbours',()=>{
 const nodes=[{kind:'visit',id:'visit:V'},{kind:'activity',id:'activity:A'},{kind:'form',id:'form:F'}];
 const passages=[{kind:'Protocol: Visits',source:'V'},{kind:'Decision',source:'A'},
  {kind:'Schedule',source:'F'},{kind:'Count',source:'A'}];
 const cited=(...groups)=>citedRows({passages,sentences:groups.map(sources=>({sources}))},nodes);
 assert.deepEqual(cited([2,2],[3,4,99]),new Set(['activity:A','form:F']));
 assert.equal(cited([0,4,99]),null);
 assert.equal(cited(),null);
 assert.equal(citedRows(null,nodes),null);
});
test('filter direct edges before collapsing duplicate output families',()=>{
 const nodes=new Map([['a','activity'],['f','form'],['x','field'],['y','field'],['s','sdtm']].map(([id,kind])=>[id,{kind}]));
 const links=[{from:'a',to:'f'},{from:'f',to:'x'},{from:'f',to:'y'},{from:'x',to:'s'}];
 assert.deepEqual(rowLinks(links,nodes,null).get('f'),new Set(['group:field']));
 assert.deepEqual(rowLinks(links,nodes,new Set(['a','f','y','s'])),
  new Map([['a',new Set(['f'])],['f',new Set(['group:field'])]]));
});
test('one faint path spans adjacent gutters only, preview and trace use visible endpoints',()=>{
 const pairs=new Map([['a',['f','vendor','hidden']],['f',['fields']],['fields',['sdtm']]]);
 const points=new Map([['a',1],['f',2],['fields',3],['vendor',3],['sdtm',3]].map(([id,column],i)=>
  [id,{column,top:50,x:column*100,end:column*100+56,y:70+i*20}]));
 const first='M156 70 C178 70 178 90 200 90', second='M256 90 C278 90 278 110 300 110';
 const skip='M156 70 h7 V44 H293 V130 H300',inside='M356 110 h7 V150 H356';
 assert.deepEqual(linkPaths(pairs,points,false),{faint:first+second,strong:''});
 assert.deepEqual(linkPaths(pairs,points,false,'a'),{faint:second,strong:first+skip});
 assert.deepEqual(linkPaths(pairs,points,true),{faint:'',strong:first+skip+second+inside});
 points.delete('f');
 assert.equal(linkPaths(pairs,points,false).faint,'');
});
test('the guide describes only other rows in the trace with correct plurals',()=>{
 const node={kind:'activity',label:'HbA1c'};
 const rows=['visit','visit','form','field','check','check','sdtm'].map(kind=>({kind}));
 assert.equal(traceGuide(node,rows),'HbA1c is collected at 2 visits, feeds 1 form and reaches 1 field, 2 checks and 1 SDTM variable.');
 assert.equal(traceGuide(node,[{kind:'endpoint'}]),'HbA1c supports 1 endpoint.');
 assert.equal(traceGuide({kind:'endpoint',label:'Response'},[node,node]),'Response links to 2 activities.');
 assert.equal(traceGuide(node,[]),'HbA1c has no explicit links.');
});
