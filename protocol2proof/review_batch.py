"""Build a private, blinded pilot: representative occurrences, never propagated labels."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

from . import clinical_edge_eval as edge
from .blind_validation import digest
from .form_review import _require

# Cluster only for sampling; counts and decisions always refer to actual occurrences.
# Unavailable arm/population evidence must not be inferred from activity names.
_SCOPE = ('design_id','timeline_id','encounter_id','activity_id','concept_id','route','condition',
          'condition_scopes','source','domain','test_code','specimen','unit',
          'target_day','window_before','window_after','timing_description',
          'arm','arm_id','population','population_id','cohort','cohort_id')


def _stratum(ob):
    conditional=bool(ob.get('condition') or ob.get('condition_scopes'))
    return (str(ob.get('route') or 'unspecified'), 'conditional' if conditional else 'no-recorded-condition')


def pilot(pack, pin, budget, seed):
    """Freeze up to budget exemplars per study/version, distributing across source strata."""
    edge._tasks(pack,pin)
    obs=pack['obligations']
    _require('pilot' not in pack and len({o['id'] for o in obs})==len(obs),
             'Require full source pack and unique obligation IDs')
    _require(type(budget) is int and budget>0 and isinstance(seed,str) and seed.strip(),
             'Require positive exemplar budget and precommitted seed')
    clusters=defaultdict(list)
    for ob in obs:
        signature=digest({k:ob.get(k) for k in _SCOPE})
        clusters[signature].append(ob)
    strata=defaultdict(list)
    for signature,group in clusters.items():
        chosen=min(group,key=lambda ob:digest([seed,pin,ob['id']]))
        strata[_stratum(chosen)].append((signature,chosen,len(group)))
    # Richer source patterns first within each stratum; deterministic ties only.
    for bucket in strata.values():
        bucket.sort(key=lambda x:(-x[2],digest([seed,pin,x[0]])))
    ordered=sorted(strata,key=lambda s:(s[1]!='conditional',len(strata[s]),s))
    chosen=[]
    for i in range(max(map(len,strata.values()),default=0)):
        for s in ordered:
            if len(chosen)<budget and i<len(strata[s]):
                chosen.append(strata[s][i][1])
        if len(chosen)>=budget: break
    families=len(edge.FAMILIES)
    covered=Counter(map(_stratum,chosen))
    totals=Counter(map(_stratum,obs))
    audit={'parent_sha256':pin,'sampling_version':1,'seed':seed,'requested_occurrences':budget,
           'source_occurrences':len(obs),'distinct_sampling_clusters':len(clusters),
           'selected_occurrences':len(chosen),'selected_tasks':families*len(chosen),
           'unselected_tasks':families*(len(obs)-len(chosen)),
           'independent_ballot_entries':2*families*len(chosen),'labelled_tasks':0,
           'selection':'Purposive review pilot; no prevalence estimate, inherited labels or clinical approval.',
           'strata':[{'route':s[0],'condition_status':s[1],'source_occurrences':totals[s],
                      'selected_occurrences':covered[s]} for s in ordered]}
    return dict(pack, obligations=sorted(chosen,key=lambda ob:ob['id']),pilot=audit)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pack',required=True,type=Path)
    p.add_argument('--pack-pin',required=True)
    p.add_argument('--budget',required=True,type=int)
    p.add_argument('--seed',required=True)
    p.add_argument('--emit',choices=('pack','intake'),default='pack')
    args=p.parse_args(argv)
    out=pilot(json.loads(args.pack.read_bytes()),args.pack_pin,args.budget,args.seed)
    if args.emit=='intake': out=intake_template(out,digest(out))
    print('canonical SHA256:',digest(out),file=sys.stderr)
    print(json.dumps(out,ensure_ascii=False))



_TARGET = {'field':('form_oid','field_oid'), 'vendor':('dta_id','vendor_code'),
           'sdtm':('mapping_id','domain','variable','where','origin','method'),
           'dmp':('item_id','threshold_reference'), 'report':('report_id','dmp_item_id')}
_OCCURRENCE = ('design_id','timeline_id','instance_id','activity_id','concept_id','encounter_id')


def intake_template(pack, pin):
    """Blank requests only. Must never be interpreted as a reference standard."""
    edge._tasks(pack,pin)
    _require('pilot' in pack,'Intake requires a pinned pilot')
    rows=[]
    for ob in pack['obligations']:
        occ={'obligation_id':ob['id'], **{k:ob.get(k) for k in _OCCURRENCE}}
        for f,fields in _TARGET.items():
            rows.append({'occurrence':occ,'family':f,'requested_target_fields':list(fields),'external_evidence':None})
    return {'schema':'private-redacted-sponsor-intake/1','pilot_sha256':pin,'study_id':pack['study_id'],
            'version':pack['version'],'protocol_source_sha256':pack['source_sha256'],'requests':rows,
            'clinical_signoff':False}


def check_intake(pack,pin,request,claim,registry):
    """Cross-check an exact redacted sponsor record against independent custodian-pinned bytes.

    Registry is a separate input; never populate it from a submitted request. Successful
    lookup is not a signed assertion, semantic validation, ballot or expert approval.
    """
    from hashlib import sha256
    from .crosswalk import _unique_keys
    _require(request in intake_template(pack,pin)['requests'],'Not an unaltered intake request')
    if claim is None:
        return {'status':'missing_source','clinical_signoff':False}
    _require(isinstance(claim,dict) and set(claim)=={'source','sha256','authority','revision','row_id'}
             and all(isinstance(v,str) and v.strip() for v in claim.values()),'Invalid source pointer')
    entry=registry.get(claim['source'])
    _require(isinstance(entry,dict) and all(entry.get(k)==claim[k] for k in ('sha256','authority','revision')),
             'Not a custodian-pinned source')
    raw=entry.get('raw')
    _require(isinstance(raw,bytes) and len(raw)<=4*1024*1024 and sha256(raw).hexdigest()==claim['sha256'],
             'Source bytes not pinned')
    rows=json.loads(raw,object_pairs_hook=_unique_keys)
    _require(isinstance(rows,list) and all(isinstance(r,dict) for r in rows),'Invalid metadata bundle')
    hits=[r for r in rows if r.get('row_id')==claim['row_id']]
    _require(len(hits)==1,'Expected one registered row')
    r=hits[0]; family=request['family']
    _require(set(r)=={'row_id','study_id','version','source_sha256','family','occurrence','scope','target'}
             and r['study_id']==pack['study_id'] and r['version']==pack['version']
             and r['source_sha256']==pack['source_sha256'] and r['family']==family
             and r['occurrence']==request['occurrence'],'Record outside pinned family or occurrence')
    _require(isinstance(r['scope'],dict) and set(r['scope'])=={'form_oid','arm','population','condition'}
             and isinstance(r['target'],dict) and set(r['target'])==set(_TARGET[family]),'Unexpected metadata fields')
    values=list(r['scope'].values())+list(r['target'].values())
    _require(all(v is None or (isinstance(v,str) and 0<len(v.strip())<=512) for v in values),'Invalid metadata value')
    missing=[group+'.'+k for group in ('scope','target') for k,v in r[group].items() if v is None]
    return {'status':'incomplete_source' if missing else 'source_record_located','missing':missing,
            'clinical_signoff':False,'source_sha256':claim['sha256'],'row_id':claim['row_id']}


if __name__=='__main__': main()
