"""Source-bound protocol scheduling facts; not sponsor usage or patient eligibility.

The input is one authorized version document. The graph and its source digest
are produced locally; never accept a caller-supplied graph as an authority.
"""
from collections import defaultdict
import hashlib
import json

from .ingest import _index, _refs, load_protocol
from .scope_schema import unsupported_applicability


def _lookup(index, key):
    return index.get(key, ({}, None)) if isinstance(key, str) else ({}, None)


def _fact(value, *refs):
    return {'id': value, 'pointers': list(refs)}


def build_occurrence_graph(payload, *, study_identifier=None):
    ledger = load_protocol(payload, study_identifier=study_identifier)
    vp = '/study/versions/0'
    v = payload['study']['versions'][0]
    source = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'),
                                       ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    designs = _index(v,'studyDesigns',vp)
    concepts = _index(v,'biomedicalConcepts',vp)
    conditions = _index(v,'conditions',vp)
    paths = defaultdict(set)

    def register(idx):
        for ident, (_, ptr) in idx.items():
            paths[ident].add(ptr)

    register(concepts)
    register(conditions)
    register(designs)
    catalog = {}
    for did,(design, dp) in designs.items():
        idx = {name:_index(design,name,dp) for name in
               ('activities','encounters','epochs','arms','studyCells','scheduleTimelines')}
        for items in idx.values():
            register(items)
        pop = design.get('population')
        context = {}
        if isinstance(pop,dict) and isinstance(pop.get('id'),str):
            context['population'] = _fact(pop['id'],dp+'/population/id')
            paths[pop['id']].add(dp+'/population')
            cohorts=_index(pop,'cohorts',dp+'/population')
            register(cohorts)
            context['cohorts']=[_fact(k,p+'/id') for k,(_,p) in cohorts.items()]
        tls={}
        for tid,(timeline,tp) in idx['scheduleTimelines'].items():
            inst=_index(timeline,'instances',tp)
            times=_index(timeline,'timings',tp)
            register(inst)
            register(times)
            tls[tid]=(inst,times,tp)
        catalog[did]=(idx,tls,context)

    results={}
    for ob in ledger['obligations']:
        did,tid,iid,aid,cid,eid=(ob[k] for k in ('design_id','timeline_id','instance_id',
                                                 'activity_id','concept_id','encounter_id'))
        idx,tls,context=catalog[did]
        row={k:ob[k] for k in ('id','design_id','timeline_id','instance_id','activity_id','concept_id','encounter_id')}
        facts={}
        row.update(facts=facts,design_context=context,conditions=[],sequence=None,
                   relative_timing=[],epoch_arm_context=[],unresolved_scope=[])
        results[row['id']]=row
        if tid not in tls:
            continue
        inst,times,tp=tls[tid]
        i,ip=inst[iid]
        a,ap=_lookup(idx['activities'],aid)
        _,ep=_lookup(idx['encounters'],eid)
        _,cp=_lookup(concepts,cid)
        # Extra qualifiers on an instance, activity or encounter are restrictions
        # until their semantics are implemented. Do not ignore a caller's arm,
        # cohort or population relation merely because its ID exists in design.
        for obj,path in ((i,ip),(a,ap),(_lookup(idx['encounters'],eid)[0],ep)):
            for field in obj:
                if unsupported_applicability(field) and not (obj is i and field=='epochId'):
                    row['unresolved_scope'].append(path+'/'+field)
        if not ap or not ep or (cid is not None and not cp):
            continue
        targets={x:p for x,p in ((aid,ap),(cid,cp),(iid,ip),(eid,ep)) if x}
        # ID collisions across dimensions are ambiguous for untyped Condition links.
        facts.update(design_id=_fact(did,designs[did][1]+'/id'),timeline_id=_fact(tid,tp+'/id'),
                     instance_id=_fact(iid,ip+'/id'),activity_id=_fact(aid,ip+'/activityIds/'+str(i['activityIds'].index(aid)),ap+'/id'),
                     encounter_id=_fact(eid,ip+'/encounterId',ep+'/id'))
        if cid:
            facts['concept_id']=_fact(cid,ap+'/biomedicalConceptIds/'+str(a['biomedicalConceptIds'].index(cid)),cp+'/id')
        epoch=i.get('epochId')
        _,xp=_lookup(idx['epochs'],epoch)
        if epoch is not None and not xp:
            row['unresolved_scope'].append(ip+'/epochId')
        if xp:
            facts['epoch_id']=_fact(epoch,ip+'/epochId',xp+'/id')
            for cell,zp in idx['studyCells'].values():
                arm=cell.get('armId')
                _,arp=_lookup(idx['arms'],arm)
                if cell.get('epochId')==epoch and arp:
                    row['epoch_arm_context'].append(_fact(arm,zp+'/armId',zp+'/epochId',arp+'/id'))
        nxt=i.get('defaultConditionId')
        _,np=_lookup(inst,nxt)
        if np and nxt!=iid:
            row['sequence']=_fact(nxt,ip+'/defaultConditionId',np+'/id')
        elif nxt is not None:
            row['unresolved_scope'].append(ip+'/defaultConditionId')
        for timing,yp in times.values():
            if timing.get('relativeFromScheduledInstanceId')!=iid:
                continue
            anchor=timing.get('relativeToScheduledInstanceId')
            _,anchor_path=_lookup(inst,anchor)
            if anchor_path:
                row['relative_timing'].append(dict(id=timing['id'],anchor_id=anchor,
                    pointers=[yp,ip+'/id',anchor_path+'/id']))
        for k,(condition,kp) in conditions.items():
            target_refs=_refs(condition,'appliesToIds',kp)
            cc=_refs(condition,'contextIds',kp)
            hits=[(n,x) for n,x in enumerate(target_refs) if x in targets]
            if not hits:
                continue
            # Unknown/ambiguous context or target scope is evidence for review,
            # not a reason to silently drop a competing predicate.
            current={**targets,did:designs[did][1],tid:tp}
            if xp:
                current[epoch]=xp
            bound=all(paths[x]=={targets[x]} for _,x in hits) and all(
                x in current and paths[x]=={current[x]} for x in cc)
            text=condition.get('text')
            refs=[kp+'/id']+[kp+'/appliesToIds/'+str(n) for n,x in hits]+[targets[x]+'/id' for _,x in hits]
            if isinstance(text,str): refs.append(kp+'/text')
            refs += [kp+'/contextIds/'+str(n) for n in range(len(cc))]
            row['conditions'].append(dict(id=k,text=text,pointers=refs,
                bound=bool(bound and isinstance(text,str) and text.strip())))
        if len(row['conditions'])==1 and row['conditions'][0]['bound']:
            c=row['conditions'][0]
            facts['condition_id']=_fact(c['id'],*c['pointers'])
    return dict(study_id=ledger["study_id"],study_identity=ledger["study_identity"],version=ledger['version'],source_sha256=source,occurrences=results)


def check_occurrence_scope(graph, obligation_id, scope, source_sha256):
    """Conjunctive exact match of source facts; false means abstain, not ineligible.

    No arm, cohort, population or sponsor form is implied by membership of a design.
    A condition_id match means the protocol links a predicate, not that it is true.
    """
    if not scope or not isinstance(scope,dict) or not source_sha256 or graph.get('source_sha256')!=source_sha256:
        return False
    row=graph['occurrences'].get(obligation_id,{})
    if row.get('unresolved_scope'): return False
    facts=row.get('facts',{})
    return all(isinstance(v,str) and v and k in facts and v==facts[k]['id'] for k,v in scope.items())
