"""Private review of frozen form × visit/LOGS comparison cells. No clinical approvals."""
import argparse
import json
from pathlib import Path

from . import candidate_adjudication as adjudication, clinical_edge_eval as edge
from .blind_validation import digest
from .form_review import _require, _text
from .private_pilot import load, write_private
from .selection_metrics import score_manifest

SCOPE = ('id','design_id','timeline_id','instance_id','activity_id','concept_id','encounter_id',
         'activity_name','concept','visit_label','condition','condition_scopes','description',
         'unit','specimen','target_day','source_scope','evidence')


def coordinate(study,version,form,axis):
    """Collision-safe scoring ID. LOGS is not a synonym for an encounter."""
    return digest([study,version,form,axis])


def _rebuild_trace(source, trace, protocol_bytes, library):
    """Exact producer parity; this verifies provenance, not whether a clinical mapping is right."""
    from hashlib import sha256
    from .candidate_matrix import build_candidate_decision_trace
    from .crosswalk import _unique_keys
    from .ingest import load_protocol
    _require(isinstance(protocol_bytes,bytes) and isinstance(library,dict)
             and sha256(protocol_bytes).hexdigest()==source['source_sha256']
             and digest(library)==source['library_sha256'],'Original pinned protocol and library required')
    doc=json.loads(protocol_bytes,object_pairs_hook=_unique_keys)
    _require(digest(edge.prepare(protocol_bytes,library))==digest(source),'Source metadata does not reconstruct the full review pack')
    expected=build_candidate_decision_trace(load_protocol(doc),library)
    _require(digest(expected)==digest(trace),'Trace differs from authoritative replay on pinned source material')


def index_trace(source,comparison,coords,trace,pins,*,protocol_bytes=None,library=None):
    """Source binding adapter. Neither an unmatched cell nor a trace is a verdict."""
    _require(pins==list(map(digest,(source,comparison,coords,trace))),'Trace/index input pin mismatch')
    edge._tasks(source,pins[0]); score_manifest(comparison,pins[1])
    study,version=source['study_id'],source['version']
    _require(len(comparison['studies'])==1 and (study,version)==(comparison['studies'][0]['study'],comparison['studies'][0]['version'])
             and (study,version)==(trace['study_id'],trace['version']) and trace['schema']=='candidate-decision-trace/1'
             and trace['review_only'] is True and trace['clinical_signoff'] is False,'Trace study or scope mismatch')
    obs={o['id']:o for o in source['obligations']}
    pool={}
    for r in coords:
        _require(isinstance(r,dict) and set(r)=={'form_oid','axis'} and all(_text(v) for v in r.values()),'Invalid coordinate')
        coord=r['form_oid'],r['axis']
        _require(coord not in pool,'Duplicate coordinate')
        pool[coord]=set()
    universe={coordinate(study,version,*key) for key in pool}
    _require(universe==set(comparison['studies'][0]['universe']),'Source coordinates differ from comparison universe')
    emitted=set(comparison['studies'][0]['emitted'])
    fieldrefs={}
    for target in source['targets']['field'].values():
        fieldrefs.setdefault(target.get('form_oid'),[]).append(set(target['evidence']))
    def cited_form(form,refs):
        return (isinstance(refs,list) and bool(refs) and all(_text(v) for v in refs)
                and any(set(refs)<=r for r in fieldrefs.get(form,[])))
    # A condensed blinded edge pack intentionally drops datatype cells and source properties.
    # Never infer a cross-field match from a union of citations; replay against the raw inputs.
    replay=(protocol_bytes is not None or library is not None or
            any(w.get('trace_kind')=='independent_identity_diagnostic'
                for row in trace['rows'] for w in row['witnesses']))
    if replay:
        _rebuild_trace(source,trace,protocol_bytes,library)
    seen=set()
    for row in trace['rows']:
        key=row['form_oid'],row['encounter_id']
        _require(key not in seen and key in pool and coordinate(study,version,*key) not in emitted and row['clinical_signoff'] is False and row['witnesses'],
                 'Out-of-scope or duplicate refusal')
        seen.add(key)
        for w in row['witnesses']:
            o=obs.get(w['obligation_id'])
            _require(o is not None and all(k in w and w[k]==o.get(k)
                    for k in ('design_id','timeline_id','instance_id','activity_id','concept_id','condition'))
                    and 'condition_scopes' in w and (w['condition_scopes'] or [])==(o.get('condition_scopes') or [])
                    and w['source_encounter_id']==o.get('encounter_id')
                    and (key[1]=='LOGS' or key[1]==o.get('encounter_id')),'Mismatched occurrence, timeline, condition or visit')
            if w.get('trace_kind')=='independent_identity_diagnostic':
                # Rebuilt trace binds every field/property pointer, reason and source occurrence.
                _require(replay and w.get('clinical_signoff') is False and w.get('source_evidence')
                         and w.get('catalogue_evidence') and w.get('reason_code'),
                         'Incomplete independently reconstructed diagnostic')
                pool[key].add(o['id'])
                continue
            sr=w.get('source_evidence'); cr=w.get('catalogue_evidence')
            contenders=w.get('contenders'); reason=w.get('reason_code')
            _require(isinstance(sr,list) and all(_text(v) for v in sr) and o.get('evidence')
                     and set(o['evidence'])<=set(sr) and cited_form(key[0],cr),
                     'Refusal lacks attributable protocol or exact form catalogue sources')
            _require(_text(w.get('reason')) and isinstance(contenders,list)
                     and all(isinstance(c,dict) and cited_form(c.get('form_oid'),c.get('catalogue_evidence')) for c in contenders)
                     and any(c['form_oid']==key[0] and set(c['catalogue_evidence'])==set(cr) for c in contenders),
                     'Refusal must name cited contenders including this exact form')
            distinct={c['form_oid'] for c in contenders}
            _require((reason=='AMBIGUOUS_FORM_IDENTITY' and len(distinct)>=2)
                     or (reason=='LOG_USAGE_NOT_EVIDENCED' and key[1]=='LOGS' and distinct=={key[0]}),
                     'Unsupported reason, incomplete tie, or log refusal on non-log axis')
            pool[key].add(o['id'])
    return {'source_pack_sha256':pins[0],'comparison_sha256':pins[1],'coordinates_sha256':pins[2],
            'trace_sha256':pins[3],'study':study,'version':version,
            'cells':[{'form_oid':f,'axis':v,'cell_id':coordinate(study,version,f,v),'candidates':sorted(ids)}
                     for (f,v),ids in pool.items()]}


def issue(source,comparison,index,pins,assigned):
    _require(isinstance(pins,list) and len(pins)==3 and pins==list(map(digest,(source,comparison,index))),
             'Source, comparison or coordinate index differs from frozen pins')
    edge._tasks(source,pins[0]); score_manifest(comparison,pins[1])
    _require(len(comparison['studies'])==1 and index['source_pack_sha256']==pins[0],'Expected single pinned study')
    if 'comparison_sha256' in index:
        _require(index['comparison_sha256']==pins[1],'Index refers to different comparison')
    s=comparison['studies'][0]; study,version=s['study'],s['version']
    _require((study,version)==(source['study_id'],source['version'])==(index['study'],index['version']),
             'Study/version mismatch')
    obs={o['id']:o for o in source['obligations']}
    _require(len(obs)==len(source['obligations']),'Duplicate source obligation')
    forms={}
    for t in source['targets']['field'].values():
        forms.setdefault(t.get('form_oid'),set()).update(t['evidence'])
    visit_context={}
    for ob in sorted(obs.values(),key=lambda x:x['id']):
        visit=ob.get('encounter_id')
        if visit is not None:
            _require(visit!='LOGS','Reserved LOGS sentinel collides with source encounter')
            visit_context.setdefault(visit,[]).append({k:ob[k] for k in SCOPE if k in ob})
    links={}
    coords={}; lookup={}; references=set(s['reference']); called=set(s['emitted'])
    for row in index['cells']:
        cid,form,axis,ids=(row[k] for k in ('cell_id','form_oid','axis','candidates'))
        _require(all(_text(k) for k in (cid,form,axis)) and cid==coordinate(study,version,form,axis) and
                 cid not in lookup and (form,axis) not in coords,'Duplicate or unbound exact cell')
        _require(isinstance(ids,list) and all(_text(i) and i in obs for i in ids) and len(ids)==len(set(ids)),
                 'Unknown or repeated occurrence')
        candidates=[{k:obs[i][k] for k in SCOPE if k in obs[i]} for i in sorted(ids)]
        _require(not ids or forms.get(form),'Cannot link a candidate to an uncited catalogue form')
        links[cid]=sorted(ids)
        for o in candidates:
            _require(axis=='LOGS' or axis==o['encounter_id'],'Candidate belongs to another visit')
            _require(o['evidence'] and all(_text(x) for x in o['evidence']),'Uncited occurrence')
        # The source file itself remains reviewable when no local occurrence is linked.
        # This document-level locator is not support for coordinate-specific applicability.
        refs={f"protocol:sha256:{source['source_sha256']}"}
        cat=sorted(forms.get(form,()))
        refs.update(cat)
        neutral=visit_context.get(axis,[]) if axis!='LOGS' else []
        for o in neutral: refs.update(o['evidence'])
        item=digest(['blind-collation-cell',pins,cid])
        lookup[cid]={'item':item,'family':'collation','study':study,'version':version,'form_oid':form,
                     'axis':axis,'axis_kind':'log' if axis=='LOGS' else 'encounter',
                     'source_sha256':source['source_sha256'],'library_sha256':source['library_sha256'],
                     'occurrences':neutral,'context_role':'visit_context_only_not_form_applicability','catalogue_evidence':cat,'evidence':sorted(refs),
                     'question':'Is collection of this form on the stated visit or log axis supported?'}
        coords[form,axis]=cid
    universe=set(s['universe'])
    _require(lookup.keys()==universe,'The frozen index must enumerate the entire comparison universe')
    _require(isinstance(assigned,list) and assigned and all(_text(i) for i in assigned)
             and set(assigned)<=universe and len(set(assigned))==len(assigned),'Invalid or duplicate assignments')
    frozen_assignment=sorted(assigned)
    pack={'schema':'blind-cell-packet/1','responses':list(adjudication.RESPONSES),
          'items':sorted((lookup[i] for i in frozen_assignment),key=lambda r:r['item'])}
    audit={'schema':'exact-cell-registration/1','pins':pins,'assignment_sha256':digest(frozen_assignment),
           'pack_sha256':digest(pack),'reference_only_count':len(references-called),
           'universe_count':len(universe),'assigned':len(assigned),'cells':[
               {'cell_id':i,'item':lookup[i]['item'],'reference_only':i in references-called,'state':'unjudged',
                'operator_candidate_ids':links[i],'link_authority':'pinned_operator_hypothesis_not_adjudication'}
               for i in frozen_assignment]}
    return pack,audit


def settle(source,comparison,index,pins,assigned,pack_pin,ballots,ballot_pins,judgment,judgment_pin):
    pack,audit=issue(source,comparison,index,pins,assigned)
    r=adjudication.evaluate(pack,pack_pin,ballots,ballot_pins,judgment,judgment_pin)
    if r['disagreements']:
        _require(judgment.get('independently_reviewed_disputes') is True,
                 'Third reviewer must explicitly attest review of disputed items')
    decisions={row['item']:row['decision'] for row in r['rows']}
    s=comparison['studies'][0]; missed=set(s['reference'])-set(s['emitted'])
    counts={'unjudged':len(missed),'self_attested_insufficiency':0,'other_reviewed':0}
    for row in audit['cells']:
        if not row['reference_only']: continue
        counts['unjudged']-=1
        counts['self_attested_insufficiency' if decisions[row['item']]=='not_determinable' else 'other_reviewed']+=1
    return {**r,'schema':'exact-cell-adjudication/1','registration_sha256':digest(audit),
            'miss_status':counts,'reference_recall':{'numerator':len(set(s['reference'])&set(s['emitted'])),
                                                     'denominator':len(s['reference'])},
            'limits':'Independent work is self-attested, not authenticated. Insufficiency is a review judgment, not recall credit.'}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['issue','settle'])
    for k in ('source','comparison','index','assignment','assignment-pin','out'): p.add_argument('--'+k,required=True)
    p.add_argument('--pins',nargs=3,required=True,metavar=('SOURCE','COMPARISON','INDEX'))
    p.add_argument('--reviewers',nargs=2)
    p.add_argument('--pack-pin'); p.add_argument('--ballots',nargs=2); p.add_argument('--ballot-pins',nargs=2)
    p.add_argument('--judgment'); p.add_argument('--judgment-pin')
    a=p.parse_args(argv); docs=[load(k) for k in (a.source,a.comparison,a.index)]; assignment=load(a.assignment)
    _require(digest(assignment)==a.assignment_pin,'Assignment differs from registered order and IDs')
    if a.mode=='issue':
        _require(a.reviewers and len({x.strip().casefold() for x in a.reviewers})==2,'Distinct reviewer aliases required')
        pack,audit=issue(*docs,a.pins,assignment)
        files={'blind-packet.json':pack,'operator-registration.json':audit,
               'judgment-template.json':{'pack_sha256':digest(pack),'adjudicator':'','independently_reviewed_disputes':False,'decisions':[]}}
        for k,name in zip(('A','B'),a.reviewers): files['ballot-'+k+'.json']=adjudication.ballot(pack,name)
    else:
        _require(all((a.pack_pin,a.ballots,a.ballot_pins,a.judgment,a.judgment_pin)), 'Missing settlement pins/ballots')
        files={'private-result.json':settle(*docs,a.pins,assignment,a.pack_pin,list(map(load,a.ballots)),
                                            a.ballot_pins,load(a.judgment),a.judgment_pin)}
    out=Path(a.out); out.mkdir(mode=0o700,exist_ok=False)
    for name,value in files.items(): write_private(out,name,value)
    print(json.dumps({name:digest(value) for name,value in files.items()},sort_keys=True))


if __name__=='__main__': main()
