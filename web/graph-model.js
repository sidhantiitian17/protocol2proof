export const families = {
 field:'eCRF fields', check:'Edit checks', sdtm:'SDTM variables',
 vendor:'Vendor tests', dmp:'Data management plan', report:'Reports'
};
export const columns = [
 ['Protocol','visit','endpoint'], ['Activities','activity'], ['Forms','form'], ['Outputs',...Object.keys(families)]
];
export const needsDecision = item => ['suggested','stale'].includes(item.state);
const focus = {
 manager:['form','field','check','vendor'], medical:['endpoint','activity','field'],
 monitor:['visit','check','report'], statistician:['endpoint','sdtm','report'],
 lead:['visit','activity','dmp','report']
};
export const relevant = (role,kind) => focus[role]?.includes(kind) ?? false;

export function reviewOrder(items,role){
 const priority = {manager:['transfer','checks'],medical:['quality'],monitor:['checks','transfer'],
                   statistician:['design','quality'],lead:['design','transfer','quality']};
 const rank = i => i.bulk_ok ? 0 : priority[role]?.includes(i.kind) ? 1 : i.kind ? 4 : i.classification==='New' ? 3 : 2;
 return items.filter(needsDecision).sort((a,b)=>rank(a)-rank(b));
}

// Walk each direction independently. A shared form must never pull in sibling activities.
export function trace(edges,id){
 const up = new Map(), down = new Map();
 function link(map,a,b){
  if(!map.has(a))map.set(a,[]);
  map.get(a).push(b);
 }
 for(const e of edges){
  link(up,e.to,e.from);
  link(down,e.from,e.to);
 }
 function walk(map){
  const seen = new Set([id]);
  for(const key of seen)for(const next of map.get(key)||[])seen.add(next);
  return seen;
 }
 return new Set([...walk(up),...walk(down)]);
}

export function ordered(rows,linked){
 return linked ? [...rows.filter(n=>linked.has(n.id)),...rows.filter(n=>!linked.has(n.id))] : rows;
}
export function counts(rows){
 const totals = Object.fromEntries(Object.keys(families).map(k=>[k,0]));
 for(const n of rows)totals[n.kind]=(totals[n.kind]||0)+1;
 return totals;
}
const number = (n,one,many=one+'s') => n+' '+(n===1?one:many);
export function overview(t,left){
 return `${number(t.activity,'activity','activities')} became ${number(t.form,'form')}, ${number(t.field,'field')} and ${number(t.check,'check')}. `+
  (left ? number(left,'decision needs you.','decisions need you.') : 'All decisions recorded.');
}
export function summary(rows){
 const parts = [];
 for(const kind of ['visit','endpoint','activity','form']){
  const names = rows.filter(n=>n.kind===kind).map(n=>n.label);
  if(names.length)parts.push(({visit:'Visits',endpoint:'Endpoints',activity:'Activities',form:'Forms'})[kind]+' · '+names.join(', '));
 }
 const totals = counts(rows);
 for(const [kind,title] of Object.entries(families))if(totals[kind])parts.push(title+' · '+totals[kind]);
 return parts;
}

export function sourceNode(p,nodes){
 const kinds = {'Protocol: Visits':'visit','Protocol: Activities':'activity','Protocol: Endpoints':'endpoint',
  'Endpoint links':'endpoint',Decision:'activity','eCRF fields':'form',Schedule:'form',
  'Edit check':'check','Data management plan':'dmp','Vendor test':'vendor','Open item':'activity'};
 const kind=kinds[p.kind];
 if(!kind)return null;
 const value=p.kind==='Edit check'?p.title:p.source;
 const matches=nodes.filter(n=>{
  if(n.kind!==kind)return false;
  if(p.kind==='Schedule'&&value==='Collation')return false;
  if(kind==='vendor')return decodeURIComponent(n.id.split(':')[1])===value && n.label===p.title;
  return decodeURIComponent(n.id.slice(kind.length+1))===value;
 });
 if(p.kind==='Schedule'&&value==='Collation'){
  const visits=nodes.filter(n=>n.kind==='visit'&&'Schedule entries at '+n.label===p.title);
  return visits.length===1?visits[0]:null;
 }
 return matches.length===1?matches[0]:null;
}

export function citedRows(answer,nodes){
 const cited=new Set(answer?.sentences?.flatMap(s=>s.sources));
 const ids=new Set();
 for(const n of cited){
  const passage=answer.passages?.[n-1];
  const row=passage&&sourceNode(passage,nodes);
  if(row)ids.add(row.id);
 }
 return ids.size?ids:null;
}

// Filter individual outputs before collapsing them to their visible family.
export function rowLinks(edges,nodes,linked){
 const anchor=id=>{
  const kind=nodes.get(id).kind;
  return families[kind]?'group:'+kind:id;
 };
 const pairs=new Map();
 for(const {from,to} of edges){
  if(linked&&(!linked.has(from)||!linked.has(to)))continue;
  const a=anchor(from), b=anchor(to);
  if(!pairs.has(a))pairs.set(a,new Set());
  pairs.get(a).add(b);
 }
 return pairs;
}

export function linkPaths(pairs,points,active,preview){
 let faint='',strong='';
 for(const [from,targets] of pairs){
  const a=points.get(from);
  if(!a)continue;
  for(const to of targets){
   const b=points.get(to);
   if(!b)continue;
   const highlight=active||preview===from||preview===to;
   const gap=b.column-a.column;
   if(!highlight&&gap!==1)continue;
   const mid=(a.end+b.x)/2;
   let d='M'+a.end+' '+a.y;
   if(!gap)d+=' h7 V'+b.y+' H'+b.end;
   else if(gap>1)d+=' h7 V'+(a.top-6)+' H'+(b.x-7)+' V'+b.y+' H'+b.x;
   else d+=' C'+mid+' '+a.y+' '+mid+' '+b.y+' '+b.x+' '+b.y;
   if(highlight)strong+=d;
   else faint+=d;
  }
 }
 return {faint,strong};
}

export function rowLabel(n){
 const level=n.kind==='endpoint'&&n.detail?.Level?.replace(/ endpoint$/i,'');
 return level?level+' · '+n.label:n.label;
}

const join=parts=>parts.length>1?parts.slice(0,-1).join(', ')+' and '+parts.at(-1):parts[0];
export function traceGuide(node,others){
 const t=counts(others);
 const names={visit:'visit',endpoint:'endpoint',activity:'activity',form:'form',field:'field',
  check:'check',sdtm:'SDTM variable',vendor:'vendor test',dmp:'data management plan item',report:'report'};
 const count=k=>number(t[k],names[k],k==='activity'?'activities':names[k]+'s');
 const label=node.label.length>60||/[.!?]$/.test(node.label)?'This '+names[node.kind]:node.label;
 if(node.kind==='activity'&&others.length){
  const actions=[];
  if(t.visit)actions.push('is collected at '+count('visit'));
  if(t.endpoint)actions.push('supports '+count('endpoint'));
  if(t.form)actions.push('feeds '+count('form'));
  const outputs=Object.keys(families).filter(k=>t[k]).map(count);
  if(outputs.length)actions.push('reaches '+join(outputs));
  return label+' '+join(actions)+'.';
 }
 const parts=Object.keys(names).filter(k=>t[k]).map(count);
 return label+(parts.length?' links to '+join(parts):' has no explicit links')+'.';
}

export function evidenceText(e){
 const prefix={'Fields the protocol needs':'The protocol needs these fields: ',
  'Protocol names the form':'The protocol names this form: '};
 const text=e.kind==='Library form'?e.text.replace(/^.*?:\s*/,''):(prefix[e.kind]||'')+e.text;
 return /[.!?]$/.test(text)?text:text+'.';
}
export function matchText(item){
 if(item.match_score==null)return 'Matched by type of activity, so check it carefully.';
 if(item.tier==='NAME')return 'Every word of the form name appears in the activity.';
 return 'The closest library form includes '+Math.round(item.match_score*100)+'% of the required fields.';
}

export function changeText(value,nodes){
 const types={ACT:'activity',ENC:'visit',VIS:'visit',EP:'endpoint',OBJ:'objective',COND:'condition'};
 return value.replace(/\b(IN|EX)-(\d+)\b/g,(_,type,n)=>(type==='IN'?'Inclusion':'Exclusion')+' criterion '+n)
 .replace(/\b(ACT|ENC|VIS|EP|OBJ|COND)-[\w-]+\b/g,(id,prefix)=>{
  const kind=types[prefix];
  return nodes.get(kind+':'+id)?.label||'Unlisted '+kind;
 });
}
