"""Offline blinded review of catalogue-edge applicability; never clinical sign-off."""
import argparse
from collections import Counter, defaultdict
import json
import re
from pathlib import Path
import sys

from . import form_review
from .ingest import load_protocol
from .blind_validation import digest
from .form_review import _require, _text

# Whitelist source metadata. Never put compiler predictions or adjudication in a ballot.
FAMILIES = {
    'field': ('collection', ('form_oid','field_oid','form_name','question','concept','unit','specimen')),
    'vendor': ('vendor_tests', ('id','dta_id','vendor_code','concept','source','domain','specimen','unit')),
    'sdtm': ('sdtm', ('id','domain','variable','where','label','origin_method_text')),
    'dmp': ('dmp', ('id','report_id','review_text','threshold_text','domain','concept')),
    'report': ('reports', ('id','label','concept')),
}


# Only source-level attributes. Reviewer decisions, candidate scores and imported
# link approvals are deliberately not part of the blind dictionary.
SOURCE_SCOPE = ('study_id','study_version','version','encounter_id','encounter_ids',
                'activity_id','concept_id','timeline_id','instance_id','design_id','visit_label',
                'target_day','condition','test_code','specimen','unit','domain','source','where',
                'origin','method','threshold_text','origin_method_text','source_cells',
                'population','population_id','population_ids','arm','arm_id','arm_ids','cohort','cohort_id','cohort_ids',
                'epoch','epoch_id','epoch_ids','condition_id','acquisition_role')
OB_SCOPE = ('instance_id','domain','test_code','route','condition_scopes','route_evidence',
            'description_evidence','target_day','window_before','window_after','timing_description')


def prepare(raw, lib):
    import hashlib
    study=load_protocol(json.loads(raw))
    obs=sorted(({k:o.get(k) for k in (*form_review.OB_FIELDS,*OB_SCOPE)}
                for o in study['obligations']),key=lambda x:x['id'])
    _require(obs and len({o['id'] for o in obs})==len(obs),'Empty or duplicate obligation identity')
    base={'obligations':obs,'study_id':study['study_id'],'version':study['version'],
          'source_sha256':hashlib.sha256(raw).hexdigest(),'library_sha256':digest(lib),
          'source_warnings':study.get('warnings',[])}
    targets = {}
    for family,(table,fields) in FAMILIES.items():
        result = {}
        for item in lib.get(table,[]):
            refs = item.get('evidence')
            _require(isinstance(refs,list) and refs and all(_text(x) for x in refs),'Uncited library target')
            target = {k:item.get(k) for k in fields}
            target.update({k:item[k] for k in SOURCE_SCOPE if k in item})
            target['evidence'] = sorted(set(refs))
            key = family+':'+digest(target)
            _require(key not in result,'Duplicate target source identity')
            result[key] = {**target,'key':key}
        targets[family]=result
    return {k:base[k] for k in ('obligations','study_id','version','source_sha256','library_sha256')} | {
        'schema':'clinical-edge-pack/2','targets':targets,'source_warnings':base['source_warnings']}


def _tasks(pack,pin):
    _require(digest(pack)==pin and pack['schema']=='clinical-edge-pack/2','Pack identity mismatch')
    return {(o['id'],f): o for o in pack['obligations'] for f in FAMILIES}


def ballot(pack,pin,reviewer):
    _require(_text(reviewer),'Reviewer alias required')
    return {'schema':'clinical-edge-ballot/2','pack_sha256':pin,'reviewer':reviewer,
            'rows':[{'obligation':k,'family':f,'disposition':None,'choices':{},'evidence':[],'reason':''}
                    for k,f in _tasks(pack,pin)]}


def _rows(rows,tasks,pack):
    out={}
    for r in rows:
        key=r['obligation'],r['family']
        _require(key in tasks and key not in out,'Unknown or duplicate task')
        refs=r.get('evidence'); choices=r.get('choices'); state=r.get('disposition')
        _require(isinstance(refs,list) and refs and all(x in tasks[key]['evidence'] for x in refs)
                 and _text(r.get('reason')),'Missing protocol evidence or rationale')
        _require(isinstance(choices,dict) and state in ('classified','none_applicable','unknown')
                 and bool(choices)==(state=='classified'),'Incomplete task disposition')
        for k,c in choices.items():
            t=pack['targets'][key[1]].get(k); cites=c.get('evidence')
            _require(t and c.get('state') in form_review.STATES and isinstance(cites,list) and cites
                     and all(s in t['evidence'] for s in cites),'Invalid target, state or target evidence')
        out[key]=r
    return out


def _answer(r):
    return r['disposition'],{k:v['state'] for k,v in r['choices'].items()}


def settle(pack,pin,a,ap,b,bp,adjudicator,decisions):
    tasks=_tasks(pack,pin)
    ids=[a['reviewer'],b['reviewer'],adjudicator]
    _require(all(_text(x) for x in ids) and len({x.strip().casefold() for x in ids})==3,
             'Two distinct reviewer aliases and separate adjudicator required')
    votes=[]
    for ballot_,external in ((a,ap),(b,bp)):
        _require(ballot_.get('schema')=='clinical-edge-ballot/2' and ballot_.get('pack_sha256')==pin
                 and digest(ballot_)==external,'Ballot or pack changed')
        v=_rows(ballot_['rows'],tasks,pack)
        _require(v.keys()==tasks.keys(),'Every frozen task must be assessed')
        votes.append(v)
    a_,b_=votes
    conflicts={k for k in tasks if _answer(a_[k])!=_answer(b_[k])}
    fixed=_rows(decisions,tasks,pack)
    _require(fixed.keys()==conflicts,'Require explicit resolution for exactly the disagreements')
    return {'schema':'clinical-edge-reference/2','pack_sha256':pin,'ballot_sha256':[ap,bp],
            'reviewers':ids[:2],'adjudicator':adjudicator,'disagreements':len(conflicts),
            'rows':[fixed.get(k,a_[k]) for k in sorted(tasks)],'clinical_signoff':False,
            'assurance':'Digests and distinct aliases do not authenticate reviewer identity, qualifications or independence.'}


def predictions(pack,build):
    # Compound source identity: do not collapse different value-level predicates or registrations.
    specs={'field':('ecrf',('form_oid','field_oid'),('form_oid','field_oid')),
           'vendor':('dta',('vendor_test_id','vendor_code'),('id','vendor_code')),
           'sdtm':('sdtm',('mapping_id','target_where'),('id','where')),
           'dmp':('dmp',('item_id',),('id',)), 'report':('reports',('report_id',),('id',))}
    result={f:set() for f in FAMILIES}
    for f,(table,rowfields,sourcefields) in specs.items():
        idx=defaultdict(list)
        for k,t in pack['targets'][f].items():
            idx[tuple(t[n] for n in sourcefields)].append((k,t['evidence']))
        for r in build['artifacts'].get(table,[]):
            ids=tuple(r.get(n) for n in rowfields)
            if not ids[0]: continue
            # Draft-generated fields have no sponsor target; they are not reuse predictions.
            if f=='field' and not r.get('library_id'): continue
            hits=[k for k,refs in idx.get(ids,[]) if set(refs).intersection(r.get('evidence',[]))]
            # Unresolved claimed target is counted (never silently discarded or considered a match).
            key=hits[0] if len(hits)==1 else 'unresolved:'+digest([f,ids])
            result[f].update((oid,key) for oid in r['obligation_ids'])
    return result


def score(pack,pin,reference,refpin,predicted):
    tasks=_tasks(pack,pin)
    _require(digest(reference)==refpin and reference.get('pack_sha256')==pin and
             reference.get('schema')=='clinical-edge-reference/2','Reference or pack changed')
    ids=reference.get('reviewers'); pins=reference.get('ballot_sha256')
    _require(isinstance(ids,list) and len(ids)==2 and
             all(_text(x) for x in [*ids,reference.get('adjudicator')]) and
             len({x.strip().casefold() for x in [*ids,reference['adjudicator']]})==3 and
             isinstance(pins,list) and len(pins)==2 and all(isinstance(x,str) and
             re.fullmatch('[0-9a-f]{64}',x) for x in pins) and len(set(pins))==2 and
             type(reference.get('disagreements')) is int and 0<=reference['disagreements']<=len(tasks) and
             reference.get('clinical_signoff') is False and _text(reference.get('assurance')),
             'Incomplete adjudication provenance; digest alone does not establish review')
    labels=_rows(reference['rows'],tasks,pack)
    _require(labels.keys()==tasks.keys() and predicted.keys()==FAMILIES.keys(),'Incomplete scoring scope')
    result={}
    for f in FAMILIES:
        rows={o:r for (o,g),r in labels.items() if g==f}
        required={(o,k) for o,r in rows.items() for k,c in r['choices'].items() if c['state']=='required'}
        counts=Counter()
        for o,k in predicted[f]:
            _require(o in rows,'Prediction outside frozen obligation scope')
            r=rows[o]
            state=r['choices'].get(k,{}).get('state')
            if k not in pack['targets'][f] and r['disposition']!='none_applicable': state='unassessed'
            counts[state or ('excluded' if r['disposition']=='none_applicable' else 'unassessed')]+=1
        tp=counts['required']; good=tp+counts['optional']; judged=good+counts['excluded']
        result[f]={'tasks':len(rows),'unknown_tasks':sum(r['disposition']=='unknown' for r in rows.values()),
                   'required_edges':len(required),'matched_required':tp,'missed_required':len(required)-tp,
                   'emitted':len(predicted[f]),'excluded_emitted':counts['excluded'],
                   'optional_emitted':counts['optional'],'unjudged_emitted':len(predicted[f])-judged,
                   'required_recall':tp/len(required) if required else None,
                   'selective_precision':good/judged if judged else None,
                   'emitted_judgment_coverage':judged/len(predicted[f]) if predicted[f] else None}
    return {'families':result,'reference_sha256':refpin,'pack_sha256':pin,'clinical_signoff':False,
            'assurance':'Externally supplied reference digest and provenance structure checked; reviewer identity, independence and ballot custody not authenticated.'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest='op',required=True)
    options={'pack':'protocol library','ballot':'pack pack-pin reviewer',
             'settle':'pack pack-pin first first-pin second second-pin adjudicator decisions',
             'score':'protocol library pack-pin reference reference-pin'}
    for name,args in options.items():
        sub=subs.add_parser(name)
        for arg in args.split(): sub.add_argument('--'+arg,required=True)
    a=parser.parse_args(argv)
    def read(name): return json.loads(Path(getattr(a,name)).read_bytes())
    if a.op in ('pack','score'):
        raw=Path(a.protocol).read_bytes(); lib=read('library'); p=prepare(raw,lib)
        if a.op=='pack': out=p
        else:
            from .service import compile_study
            _tasks(p,a.pack_pin)
            out=score(p,a.pack_pin,read('reference'),a.reference_pin,predictions(p,compile_study(json.loads(raw),lib)))
    elif a.op=='ballot': out=ballot(read('pack'),a.pack_pin,a.reviewer)
    else: out=settle(read('pack'),a.pack_pin,read('first'),a.first_pin,read('second'),a.second_pin,
                     a.adjudicator,read('decisions'))
    print('canonical SHA256:',digest(out),file=sys.stderr)
    print(json.dumps(out,ensure_ascii=False))

if __name__=='__main__': main()
