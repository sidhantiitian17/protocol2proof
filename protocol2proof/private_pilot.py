"""Local-only review pilot. No reviewer records are sent to the web API."""
import argparse
import json
import os
from pathlib import Path
from . import clinical_edge_eval as edge
from .blind_validation import digest
from .crosswalk import _unique_keys
from .form_review import _require
from .review_batch import pilot
from .occurrence_scope import build_occurrence_graph
from .service import compile_study

ATTEST=('blinded','worked_independently','reviewed_source_material')

def issue(raw,lib,plan,reviewers):
    _require(len(reviewers)==2 and all(isinstance(a,str) and a.strip() for a in reviewers)
             and len({a.strip().casefold() for a in reviewers})==2,'Two distinct aliases required')
    parent=edge.prepare(raw,lib)
    graph=build_occurrence_graph(json.loads(raw))
    for ob in parent['obligations']:
        # Design context is not an occurrence-specific eligibility assertion.
        scope=graph['occurrences'][ob['id']]
        ob['source_scope']={k:scope[k] for k in ('design_context','facts','conditions','epoch_arm_context','unresolved_scope')}
    pack=pilot(parent,digest(parent),plan['budget'],plan['seed'])
    return pack,[dict(edge.ballot(pack,digest(pack),r),attestation=dict.fromkeys(ATTEST,False))
                 for r in reviewers]

def evaluate(raw,lib,plan,pin,ballots,ballot_pins,judgment,judgment_pin):
    _require(len(ballots)==len(ballot_pins)==2,'Two pinned ballots required')
    pack,_=issue(raw,lib,plan,[b.get('reviewer') for b in ballots])
    _require(digest(pack)==pin and judgment.get('pilot_sha256')==pin
             and digest(judgment)==judgment_pin,'Source, pilot or adjudication changed')
    for b in ballots:
        att=b.get('attestation')
        _require(isinstance(att,dict) and set(att)==set(ATTEST) and all(v is True for v in att.values()),
                 'Reviewer must affirm independent blinded source review')
    ref=edge.settle(pack,pin,ballots[0],ballot_pins[0],ballots[1],ballot_pins[1],
                    judgment['adjudicator'],judgment['decisions'])
    pred=edge.predictions(pack,compile_study(json.loads(raw),lib))
    ids={o['id'] for o in pack['obligations']}
    scoped={f:{(o,k) for o,k in rows if o in ids} for f,rows in pred.items()}
    scores=edge.score(pack,pin,ref,digest(ref),scoped)
    unknown=sum(r['disposition']=='unknown' for r in ref['rows'])
    return {'schema':'private-pilot-result/1','study_id':pack['study_id'],'version':pack['version'],
            'pilot_sha256':pin,'source_sha256':pack['source_sha256'],'library_sha256':pack['library_sha256'],
            'ballot_sha256':ballot_pins,'adjudication_sha256':judgment_pin,'disagreements':ref['disagreements'],
            'denominators':{'selected':len(ref['rows']),'unselected':pack['pilot']['unselected_tasks'],
                            'resolved':len(ref['rows'])-unknown,'unknown':unknown,'independently_expert_verified':0},
            'reference':ref,'scores':scores,'clinical_signoff':False,
            'limitations':'Self-attestation is not expert credential verification. Purposive pilot; no population estimate.'}

def load(path):
    return json.loads(Path(path).read_bytes(),object_pairs_hook=_unique_keys)

def write_private(out,name,value):
    with os.fdopen(os.open(out/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as h:
        json.dump(value,h,ensure_ascii=False,indent=2)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_subparsers(dest='mode',required=True)
    pin=modes.add_parser('pin',help='Canonical SHA-256 for a private JSON document')
    pin.add_argument('file')
    for m in ('issue','evaluate'):
        sub=modes.add_parser(m)
        for k in ('protocol','library','seed','out'):
            sub.add_argument('--'+k,required=True)
        sub.add_argument('--budget',type=int,required=True)
        if m=='issue':
            sub.add_argument('--reviewers',nargs=2,required=True)
        else:
            sub.add_argument('--ballots',nargs=2,required=True)
            sub.add_argument('--ballot-pins',nargs=2,required=True)
            for k in ('pack-pin','judgment','judgment-pin'): sub.add_argument('--'+k,required=True)
    a=p.parse_args(argv)
    if a.mode=='pin':
        print(digest(load(a.file)))
        return
    raw=Path(a.protocol).read_bytes(); lib=load(a.library)
    plan={'budget':a.budget,'seed':a.seed}
    if a.mode=='issue':
        pack,ballots=issue(raw,lib,plan,a.reviewers)
        files={'source-pack.json':pack,'ballot-A.json':ballots[0],'ballot-B.json':ballots[1],
               'judgment-template.json':{'pilot_sha256':digest(pack),'adjudicator':'','decisions':[]}}
    else:
        files={'private-result.json':evaluate(raw,lib,plan,a.pack_pin,[load(b) for b in a.ballots],
                                              a.ballot_pins,load(a.judgment),a.judgment_pin)}
    out=Path(a.out); out.mkdir(mode=0o700,exist_ok=False)
    for name,value in files.items(): write_private(out,name,value)
    print(json.dumps({name:digest(value) for name,value in files.items()},sort_keys=True))

if __name__=='__main__': main()
