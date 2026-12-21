"""Offline, source-only form appraisal. Digest pins bind bytes, not expert identities."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from .blind_validation import digest
from .ingest import load_protocol

OB_FIELDS = ("id","activity_id","activity_name","concept_id","concept","encounter_id","visit_label",
             "description","source","condition","unit","specimen","evidence","design_id","timeline_id")
STATES = {"required","optional","excluded","unknown"}


def _require(test,message):
    if not test:
        raise ValueError(message)


def _text(value):
    return isinstance(value,str) and bool(value.strip())


def prepare(source,library):
    """No compiler, matcher, reference labels or crosswalk proposals enter the pack."""
    study=load_protocol(json.loads(source))
    obs=[{k:o.get(k) for k in OB_FIELDS} for o in study["obligations"]]
    _require(obs and len({o["id"] for o in obs})==len(obs),"Missing or duplicate obligation")
    forms={}
    for field in library.get("collection",[]):
        oid=field.get("form_oid")
        if not _text(oid):
            continue
        group=forms.setdefault(oid,{"form_oid":oid,"names":set(),"fields":[]})
        if _text(field.get("form_name")):
            group["names"].add(field["form_name"])
        group["fields"].append({k:field.get(k) for k in ("field_oid","question","evidence")})
    _require(forms,"Empty form dictionary")
    for v in forms.values():
        v["names"]=sorted(v["names"])
    return {"schema":"p2p-form-pack-1","study_id":study["study_id"],"version":study["version"],
            "source_sha256":hashlib.sha256(source).hexdigest(),"library_sha256":digest(library),
            "obligations":sorted(obs,key=lambda x:x["id"]),"forms":[forms[k] for k in sorted(forms)],
            "source_warnings":study.get("warnings",[]),
            "scope":"All parsed protocol obligations; visit/log collation, missing source obligations, and non-catalogue forms are not independently validated."}


def blank_ballot(pack,pin,reviewer):
    _require(digest(pack)==pin and pack.get("schema")=="p2p-form-pack-1","Pack identity mismatch")
    _require(_text(reviewer),"Reviewer identifier required")
    return {"schema":"p2p-form-ballot-1","pack_sha256":pin,"reviewer":reviewer,
            "rows":[{"obligation_id":o["id"],"disposition":None,"choices":{},"evidence":[],"reason":""} for o in pack["obligations"]]}


def _check_rows(rows,obs,forms,*,complete):
    _require(isinstance(rows,list),"Rows required")
    out={}
    for r in rows:
        oid=r.get("obligation_id") if isinstance(r,dict) else None
        _require(oid in obs and oid not in out,"Unknown or duplicate obligation")
        state=r.get("disposition"); choices=r.get("choices"); refs=r.get("evidence")
        _require(state in ("classified","no_form","unknown") and isinstance(choices,dict)
                 and _text(r.get("reason")),"Missing explicit disposition or rationale")
        _require((state=="classified")==bool(choices),"Classified rows need choices; other dispositions must not name a form")
        _require(all(k in forms and v in STATES for k,v in choices.items()),"Unknown form or label")
        _require(isinstance(refs,list) and refs and all(_text(k) and k in obs[oid]["evidence"] for k in refs),
                 "Evidence must cite this obligation in the frozen pack")
        out[oid]=r
    _require(not complete or out.keys()==obs.keys(),"Each frozen obligation needs a decision")
    return out


def _answer(r):
    return r["disposition"],r["choices"]


def _paired(pack,pin,first,first_pin,second,second_pin,adjudicator):
    _require(pack.get("schema")=="p2p-form-pack-1" and digest(pack)==pin,"Pack identity mismatch")
    reviewers=[first.get("reviewer"),second.get("reviewer"),adjudicator]
    _require(all(_text(r) for r in reviewers) and len({r.strip().casefold() for r in reviewers})==3,
             "Require two distinct reviewer labels and a separate adjudicator label")
    obs={o["id"]:o for o in pack["obligations"]}; forms={f["form_oid"] for f in pack["forms"]}
    votes=[]
    for ballot,bpin in ((first,first_pin),(second,second_pin)):
        _require(ballot.get("schema")=="p2p-form-ballot-1" and ballot.get("pack_sha256")==pin and digest(ballot)==bpin,
                 "Ballot does not match external pin or pack")
        votes.append(_check_rows(ballot.get("rows"),obs,forms,complete=True))
    a,b=votes
    return obs,forms,a,b,{k for k in obs if _answer(a[k])!=_answer(b[k])}


def disputes(pack,pin,first,first_pin,second,second_pin,adjudicator):
    obs,_,a,b,conflicts=_paired(pack,pin,first,first_pin,second,second_pin,adjudicator)
    return {"pack_sha256":pin,"ballot_sha256":[first_pin,second_pin],"total_obligations":len(obs),
            "disputes":[{"obligation":obs[k],"first":a[k],"second":b[k],
                         "blank_resolution":{"obligation_id":k,"disposition":None,"choices":{},"evidence":[],"reason":""}}
                        for k in sorted(conflicts)]}


def adjudicate(pack,pin,first,first_pin,second,second_pin,adjudicator,decisions):
    obs,forms,a,b,conflicts=_paired(pack,pin,first,first_pin,second,second_pin,adjudicator)
    reviewers=[first["reviewer"],second["reviewer"]]
    resolutions=_check_rows(decisions,obs,forms,complete=False)
    _require(resolutions.keys()==conflicts,"Exactly the disputed obligations require reasoned adjudication")
    final=[resolutions.get(k,a[k]) for k in sorted(obs)]
    counts=Counter(row["disposition"] for row in final)
    return {"schema":"p2p-form-reference-1","pack_sha256":pin,"study_id":pack["study_id"],"version":pack["version"],
            "ballot_sha256":[first_pin,second_pin],"reviewers":reviewers[:2],"adjudicator":adjudicator,
            "labels":final,"conflict_ids":sorted(conflicts),"clinical_signoff":False,
            "identity_assurance":"self-declared labels; independence and timing require external custody",
            "denominators":{"obligations":len(obs),**{k:counts[k] for k in ("classified","no_form","unknown")},"conflicts":len(conflicts)}}


def score(source,library,reference,ref_pin,pack_pin):
    """Evaluate exact required form/obligation pairs. Unmentioned forms are unassessed."""
    from .service import compile_study
    pack=prepare(source,library)
    _require(reference.get("schema")=="p2p-form-reference-1" and digest(reference)==ref_pin
             and digest(pack)==pack_pin==reference.get("pack_sha256") and
             (pack["study_id"],pack["version"])==(reference.get("study_id"),reference.get("version")),
             "Source, catalogue, scope, or reference changed")
    obs={o["id"]:o for o in pack["obligations"]}
    labels=_check_rows(reference["labels"],obs,{f["form_oid"] for f in pack["forms"]},complete=True)
    build=compile_study(json.loads(source),library)
    emitted={(oid,row["form_oid"]) for row in build["artifacts"]["ecrf"] if row.get("form_oid") for oid in row["obligation_ids"]}
    expected={(k,form) for k,row in labels.items() for form,v in row["choices"].items() if v=="required"}
    def classify(k,form):
        r=labels.get(k)
        if r is None: return "unassessed"
        if r["disposition"]=="no_form": return "excluded"
        return r["choices"].get(form,"unassessed")
    types=Counter(classify(*edge) for edge in emitted)
    tp=len(emitted & expected)
    return {"pack_sha256":pack_pin,"reference_sha256":ref_pin,"reference_required":len(expected),"emitted":len(emitted),
            "required_correct":tp,"required_missing":len(expected)-tp,"excluded_emitted":types["excluded"],
            "unknown_or_unassessed_emitted":types["unknown"]+types["unassessed"],"optional_emitted":types["optional"],
            "unknown_obligations":sum(r["disposition"]=="unknown" for r in labels.values()),
            "required_recall":tp/len(expected) if expected else None,
            "known_precision":tp/(tp+types["excluded"]) if tp+types["excluded"] else None,
            "clinical_signoff":False,"scope":"Form/obligation only; not field-level or study completeness."}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    ops=parser.add_subparsers(dest="op",required=True)
    for name,opts in {"pack":"protocol library","ballot":"pack pack-pin reviewer",
                      "disputes":"pack pack-pin first first-pin second second-pin adjudicator",
                      "settle":"pack pack-pin first first-pin second second-pin adjudicator decisions",
                      "score":"protocol library reference reference-pin pack-pin"}.items():
        sub=ops.add_parser(name)
        for opt in opts.split(): sub.add_argument("--"+opt,required=True)
    a=parser.parse_args(argv)
    def read(key): return json.loads(Path(getattr(a,key)).read_bytes())
    if a.op=="pack": result=prepare(Path(a.protocol).read_bytes(),read("library"))
    elif a.op=="ballot": result=blank_ballot(read("pack"),a.pack_pin,a.reviewer)
    elif a.op=="disputes": result=disputes(read("pack"),a.pack_pin,read("first"),a.first_pin,read("second"),a.second_pin,a.adjudicator)
    elif a.op=="settle": result=adjudicate(read("pack"),a.pack_pin,read("first"),a.first_pin,read("second"),a.second_pin,a.adjudicator,read("decisions"))
    else: result=score(Path(a.protocol).read_bytes(),read("library"),read("reference"),a.reference_pin,a.pack_pin)
    import sys
    print("canonical SHA256:",digest(result),file=sys.stderr)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
