"""Owner-local, blinded adjudication of proposed artifact cells (not a recall oracle)."""
import argparse
from collections import Counter, defaultdict
import json
from math import sqrt
from pathlib import Path

from . import clinical_edge_eval as edge, demo
from .blind_validation import digest
from .form_review import _require, _text
from .private_pilot import ATTEST, load, write_private

OUTCOMES = ('matched_reference', 'emitted_unreferenced', 'abstained')
RESPONSES = ('correct', 'acceptable_alternative', 'incorrect', 'not_determinable')
BANDS = ('low', 'medium', 'high', 'unknown')
FAMILIES = ('collation', 'crf_to_sdtm', 'dta', 'edit_checks')
SOURCE_FIELDS = ('concept', 'activity_name', 'description', 'visit_label', 'condition', 'unit', 'specimen')
FRAME_KEYS = {'sourcePack','obligation','artifactFamily','cellKey','proposedCell','confidenceBand','outcomeClass'}


def issue(sources, frame, n, seed):
    """Independent hashes for source-only clinical-edge packs; label/strata never enter ballots."""
    _require(type(n) is int and 60 <= n <= 100 and _text(seed),'Freeze size 60–100 and nonempty seed')
    inventory = {}
    for pin, pack in sources.items():
        edge._tasks(pack, pin)
        for o in pack['obligations']:
            key = pin, o['id']
            _require(key not in inventory and isinstance(o['evidence'],list) and o['evidence']
                     and all(_text(v) for v in o['evidence']), 'Duplicate or uncited source obligation')
            inventory[key] = o
    buckets = defaultdict(list)
    seen = set()
    for row in frame:
        _require(isinstance(row,dict) and set(row)==FRAME_KEYS,'Unexpected or missing frame fields')
        pin,oid,f,key = (row[k] for k in ('sourcePack','obligation','artifactFamily','cellKey'))
        band,cls = row['confidenceBand'],row['outcomeClass']
        _require(all(_text(x) for x in (pin,oid,f,key)) and (pin,oid) in inventory and f in FAMILIES
                 and band in BANDS and cls in OUTCOMES,'Invalid source binding or stratum')
        value = row['proposedCell']
        _require((value is None if cls=='abstained' else _text(value)), 'Proposed cell inconsistent with outcome')
        ident = (pin,oid,f,key)
        _require(ident not in seen,'Duplicate source cell')
        seen.add(ident)
        ob = inventory[pin,oid]
        public = {'item':digest([seed,*ident]),'family':f,'cell':key,'proposal':value,
                  'study':sources[pin]['study_id'],'version':sources[pin]['version'],
                  'source_sha256':sources[pin]['source_sha256'],'evidence':ob['evidence'],
                  'context':{k:ob.get(k) for k in SOURCE_FIELDS}}
        buckets[f,band,cls].append(public)
    _require(len(seen)>=n,'Insufficient eligible items; do not duplicate or synthesize live rows')
    # Round-robin over observed joint strata. Predeclare preference for unreferenced cases.
    order = sorted(buckets,key=lambda s:(s[2]!='emitted_unreferenced',len(buckets[s]),digest([seed,*s])))
    for bucket in buckets.values():
        bucket.sort(key=lambda r:r['item'])
    selected,used = [],Counter()
    for idx in range(max(map(len,buckets.values()))):
        for s in order:
            if idx<len(buckets[s]) and len(selected)<n:
                selected.append(buckets[s][idx]); used[s]+=1
        if len(selected)==n: break
    # Re-order independently so reviewers cannot infer strata from round-robin ordering.
    selected.sort(key=lambda r:digest(['display',seed,r['item']]))
    packet={'schema':'blind-cell-packet/1','responses':list(RESPONSES),'items':selected}
    audit={'schema':'cell-sampling-audit/1','frame_sha256':digest(sorted(frame,key=digest)),
           'source_pack_pins':sorted(sources),'seed':seed,'pack_sha256':digest(packet),
           'excluded':len(seen)-n,'selected':n,'strata':[{'family':f,'band':b,'outcome':c,
           'available':len(buckets[f,b,c]),'selected':used[f,b,c]} for f,b,c in order],
           'selected_strata':{r['item']:{'family':f,'band':b,'outcome':c}
                              for f,b,c in order for r in buckets[f,b,c][:used[f,b,c]]},
           'absent_outcomes':sorted(set(OUTCOMES)-{s[2] for s in buckets}),
           'warning':'Purposive allocation across observed strata; no population or precision claim.'}
    return packet,audit


def ballot(pack, alias):
    _require(_text(alias),'Rater alias required')
    return {'pack_sha256':digest(pack),'reviewer':alias,'attestation':dict.fromkeys(ATTEST,False),
            'rows':[{'item':r['item'],'response':None,'evidence':[],'reason':''} for r in pack['items']]}


def _votes(rows, items, expected):
    answers={}
    for r in rows:
        key=r.get('item')
        _require(key in expected and key not in answers and r.get('response') in RESPONSES and
                 _text(r.get('reason')) and isinstance(r.get('evidence'),list) and r['evidence']
                 and all(c in items[key]['evidence'] for c in r['evidence']),'Invalid or uncited ballot row')
        answers[key]=r['response']
    _require(answers.keys()==expected,'Missing decisions or non-disputed adjudication')
    return answers


def proportion(x,n):
    if not n: return {'count':x,'n':n,'fraction':None,'wilson95':None}
    p=x/n; z=1.959963984540054
    d=1+z*z/n; center=(p+z*z/(2*n))/d; half=z*sqrt((p*(1-p)+z*z/(4*n))/n)/d
    return {'count':x,'n':n,'fraction':p,'wilson95':[max(0.,center-half),min(1.,center+half)]}


def metrics(left,right,final):
    n=len(final)
    _require(n==len(left)==len(right) and n>0,'Invalid statistic denominator')
    hits=sum(x==y for x,y in zip(left,right))
    ca,cb=Counter(left),Counter(right)
    pe_num=sum(ca[c]*cb[c] for c in RESPONSES)
    restriction='fewer_than_10' if n<10 else 'degenerate_marginals' if pe_num==n*n else None
    k=None if restriction else (hits*n-pe_num)/(n*n-pe_num)
    counts=Counter(final); good=sum(counts[x] for x in RESPONSES[:2])
    return {'n':n,'agreement':hits/n,'raw_agreement':proportion(hits,n),'kappa':k,'kappa_unavailable':restriction,
            'decision_counts':{k:counts[k] for k in RESPONSES},
            'acceptable_among_determinate':proportion(good,n-counts['not_determinable']),
            'acceptable_among_selected':proportion(good,n)}


def evaluate(pack,pin,ballots,pins,judgment,jpin,*,synthetic=False):
    _require(digest(pack)==pin and pack['schema']=='blind-cell-packet/1' and len(ballots)==len(pins)==2 and
             judgment.get('pack_sha256')==pin and digest(judgment)==jpin,'Packet or judgment changed')
    aliases=[b.get('reviewer') for b in ballots]+[judgment.get('adjudicator')]
    _require(all(_text(x) for x in aliases) and len({x.strip().casefold() for x in aliases})==3,
             'Two distinct raters and separate adjudicator required')
    items={r['item']:r for r in pack['items']}
    _require(len(items)==len(pack['items']) and items,'Duplicate or empty packet')
    votes=[]
    for b,h in zip(ballots,pins):
        att=b.get('attestation',{})
        _require(digest(b)==h and b.get('pack_sha256')==pin and set(att)==set(ATTEST)
                 and all(v is True for v in att.values()),'Changed ballot or missing self-attestation')
        votes.append(_votes(b['rows'],items,items.keys()))
    left,right=votes; disputes={key for key in items if left[key]!=right[key]}
    third=_votes(judgment['decisions'],items,disputes)
    by_family=defaultdict(list)
    for key,r in items.items():
        by_family[r['family']].append((left[key],right[key],third.get(key,left[key])))
    return {'schema':'adjudicated-cells/1','evaluation_mode':'synthetic' if synthetic else 'self_attested_private',
            'pack_sha256':pin,'ballot_pins':pins,'judgment_sha256':jpin,'selected':len(items),
            'disagreements':len(disputes),'by_family':{f:metrics(*zip(*lst)) for f,lst in by_family.items()},
            'rows':[{'item':key,'decision':third.get(key,left[key]),
                     'resolution':'third_adjudication' if key in disputes else 'rater_agreement'}
                    for key in items],
            'expert_verified':0,'clinical_signoff':False,
            'limitations':'Wilson intervals are descriptive IID approximations, not cluster-adjusted or population intervals. '
                          'Study/visit dependence, purposive sampling, ambiguity and self-attested identities limit interpretation.'}


def demo_inputs():
    sources, frame={},[]
    for s in range(6):
        raw=json.dumps(demo.protocol(study_id='SYNTH-PRACTICE-'+str(s))).encode()
        p=edge.prepare(raw,demo.library()); h=digest(p); sources[h]=p
        for j,o in enumerate(p['obligations']):
            for k,f in enumerate(FAMILIES):
                outcome=OUTCOMES[(k+j+s)%3]
                frame.append({'sourcePack':h,'obligation':o['id'],'artifactFamily':f,'cellKey':'Draft value',
                              'proposedCell':None if outcome=='abstained' else o['concept'],
                              'confidenceBand':BANDS[(s+j)%4],'outcomeClass':outcome})
    return sources,frame


def demo_votes(pack):
    """Explicitly simulated ballots, not reviewer signatures or medical labels."""
    bs=[ballot(pack,'simulation-A'),ballot(pack,'simulation-B')]
    j={'pack_sha256':digest(pack),'adjudicator':'simulation-C','decisions':[]}
    for b in bs: b['attestation']=dict.fromkeys(ATTEST,True)
    for i,src in enumerate(pack['items']):
        for k,b in enumerate(bs):
            b['rows'][i].update(response=RESPONSES[(i+(k if i%5==0 else 0))%4],reason='Invented workflow-control response.',
                                evidence=src['evidence'][:1])
        if i%5==0: j['decisions'].append(dict(bs[0]['rows'][i]))
    return bs,j


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest='mode',required=True)
    for name in ('issue','evaluate','demo'):
        sub=subs.add_parser(name); sub.add_argument('--out',required=True,type=Path)
        if name=='issue':
            for k in ('sources','frame','seed'): sub.add_argument('--'+k,required=True)
            sub.add_argument('--size',type=int,required=True); sub.add_argument('--reviewers',nargs=2,required=True)
        if name=='evaluate':
            for k in ('pack','pack-pin','judgment','judgment-pin'): sub.add_argument('--'+k,required=True)
            for k in ('ballots','ballot-pins'): sub.add_argument('--'+k,nargs=2,required=True)
    a=parser.parse_args(argv)
    if a.mode=='evaluate':
        result=evaluate(load(a.pack),a.pack_pin,list(map(load,a.ballots)),a.ballot_pins,load(a.judgment),a.judgment_pin)
        files={'result.json':result}
    else:
        demo_mode=a.mode=='demo'
        sources,frame=demo_inputs() if demo_mode else (load(a.sources),load(a.frame))
        pack,audit=issue(sources,frame,60 if demo_mode else a.size,'software-demo' if demo_mode else a.seed)
        if demo_mode: bs,j=demo_votes(pack)
        else:
            _require(len({x.strip().casefold() for x in a.reviewers})==2,'Distinct aliases required')
            bs=[ballot(pack,x) for x in a.reviewers]
            j={'pack_sha256':digest(pack),'adjudicator':'','decisions':[]}
        files={'private-sampling-audit.json':audit,'blind-packet.json':pack,'ballot-A.json':bs[0],
               'ballot-B.json':bs[1],'judgment.json':j}
        if demo_mode: files['synthetic-result.json']=evaluate(pack,digest(pack),bs,list(map(digest,bs)),j,digest(j),synthetic=True)
    a.out.mkdir(mode=0o700,exist_ok=False)
    for name,value in files.items(): write_private(a.out,name,value)
    print(json.dumps({name:digest(v) for name,v in files.items()},sort_keys=True))

if __name__=='__main__': main()
