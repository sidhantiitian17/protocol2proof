export function queueSummary(items,open,focus){
 const chosen=items.filter(i=>focus==='medical'?!i.kind:focus==='outputs'?Boolean(i.kind):focus==='monitor'?i.state==='stale':focus==='stats'?['quality','design'].includes(String(i.kind||'').toLowerCase()):focus==='lead'?['stale','suggested'].includes(i.state):true);
 const count=s=>chosen.filter(i=>i.state===s).length;
 return {todo:count('suggested')+count('stale'),approved:count('approved'),rejected:count('rejected'),total:chosen.length,all:items.length,blocked:open.filter(i=>i['Blocks reviewed export']==='Yes').length};
}
