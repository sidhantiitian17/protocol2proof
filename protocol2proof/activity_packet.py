"""Freeze a neutral, private activity→form review packet; never reads reference labels."""
import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
from .recall_dev import _Kit, _design, canonical, digest, StudyScope

_SCOPES = ("library_only", "new_only", "mixed", "no_crf", "undetermined")
_SECTION = "/study/versions/0/studyDesigns/0"
_EXT = "https://nest3.0/usdm-ext/"


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def _named(rows):
    result = {}
    for i, row in enumerate(rows):
        key = row["id"]
        if not _text(key) or key in result:
            raise ValueError("invalid or duplicate source ID")
        result[key] = (row, i)
    return result


def _extension(row, name, path):
    found = [(entry, f"{path}/extensionAttributes/{i}/valueString")
             for i, entry in enumerate(row.get("extensionAttributes", [])) if entry.get("url") == _EXT + name]
    if not found:
        return {"status": "not_declared", "value": None, "source_refs": []}
    refs = [p for _, p in found]
    if len(found) != 1 or not _text(found[0][0].get("valueString")):
        return {"status": "ambiguous_or_invalid", "value": None, "source_refs": refs}
    return {"status": "protocol_declared", "value": found[0][0]["valueString"], "source_refs": refs}


def _project(scope, doc, cohort):
    design = _design(scope, doc)
    version = doc["study"]["versions"][0]
    concepts = _named(version.get("biomedicalConcepts", []))
    activities = _named(design["activities"])
    encounters = _named(design["encounters"])
    conditions = _named(version.get("conditions", []))
    links = defaultdict(list)
    inst_for = defaultdict(set)
    for tl, j in _named(design["scheduleTimelines"]).values():
        for inst, i in _named(tl.get("instances", [])).values():
            path = f"{_SECTION}/scheduleTimelines/{j}/instances/{i}"
            aidset = set(inst.get("activityIds", []))
            if not aidset.issubset(activities):
                raise ValueError("unknown source activity")
            eid = inst.get("encounterId")
            if eid is not None and eid not in encounters:
                raise ValueError("unknown source encounter")
            for aid in aidset:
                inst_for[aid].add(inst["id"])
                e, ei = encounters[eid] if eid is not None else ({}, None)
                links[aid].append({
                    "encounter_id": eid, "encounter_name": e.get("name"),
                    "encounter_source_ref": f"{_SECTION}/encounters/{ei}" if ei is not None else None,
                    "schedule_source_ref": path,
                    "instance_type": inst.get("instanceType"),
                })
    out = []
    for aid, (row, i) in sorted(activities.items()):
        path = f"{_SECTION}/activities/{i}"
        concepts_used = []
        for cid in row.get("biomedicalConceptIds", []):
            if cid not in concepts:
                raise ValueError("unknown source concept")
            c, ci = concepts[cid]
            p = f"/study/versions/0/biomedicalConcepts/{ci}"
            concepts_used.append(dict(name=c.get("name"), source_ref=p, concept_id=cid,
                                      target_sdtm_domain=_extension(c, "targetSdtmDomain", p)))
        scoped_conditions = []
        for condition, ci in conditions.values():
            if set(condition.get("appliesToIds", [])) & ({aid} | inst_for[aid]):
                scoped_conditions.append({"text":condition.get("text"),"source_ref":f"/study/versions/0/conditions/{ci}"})
        out.append(dict(key=digest(canonical([scope.study, scope.version, design["id"], aid])),
                        study=scope.study, version=scope.version, cohort=cohort, design_id=design["id"],
                        source_activity_id=aid, source_ref=path, name=row["name"], label=row.get("label"),
                        description=row.get("description"), route=_extension(row,"dataSource",path),
                        target_sdtm_domain=_extension(row,"targetSdtmDomain",path),
                        category=_extension(row,"category",path), m11_section=_extension(row,"m11Section",path),
                        encounters=links[aid], concepts=concepts_used, conditions=scoped_conditions))
    return out


def make_packet(baseline, amendments, forms, *, prior_exposure):
    """Select all activities in each explicitly provided scope; freeze exact source content digests."""
    if not baseline or len({s.study for s, _ in baseline}) != len(baseline):
        raise ValueError("use exactly one baseline version per study")
    if not prior_exposure or not all(_text(v) for v in prior_exposure):
        raise ValueError("record prior developer exposure explicitly")
    all_scopes = set()
    records, manifest = [], []
    for cohort, items in (("baseline", baseline), ("amendment", amendments)):
        for scope, doc in sorted(items, key=lambda pair: (pair[0].study, pair[0].version)):
            if scope in all_scopes or (cohort == "amendment" and scope.study not in {s.study for s, _ in baseline}):
                raise ValueError("duplicate scope or amendment without baseline")
            all_scopes.add(scope)
            rows = _project(scope, doc, cohort)
            records.extend(rows)
            manifest.append(dict(study=scope.study,version=scope.version,cohort=cohort,
                                 source_sha256=digest(canonical(doc)),activities=len(rows)))
    catalogue = [{"id":oid, "title":r["name"], "catalogue_sdtm_domain":r.get("domain"),
                  "catalogue_is_log_capability":r["is_log"], "questions":r.get("questions", []),
                  "description":r.get("description"),"source_refs":r.get("evidence", [])}
                 for oid, r in sorted(forms.items())]
    return dict(schema="private-activity-review/1", selection="all activities, one baseline version per study; amendments separate",
                scope="unlabelled source-only packet; not pristine unseen for developers; no model proposals",
                prior_exposure=prior_exposure, clinical_approval=False, reviewer_status="pending",
                source_manifest=manifest, catalogue_sha256=digest(canonical(catalogue)), catalogue=catalogue,
                baseline_activity_count=sum(m["activities"] for m in manifest if m["cohort"]=="baseline"),
                amendment_activity_count=sum(m["activities"] for m in manifest if m["cohort"]=="amendment"),
                reviewer_decisions=list(_SCOPES),
                reviewer_instructions=[
                    "Assess one activity independently. See its original cited source privately if the projection is insufficient.",
                    "Select all applicable existing catalogue forms. For a novel form, use a distinct local title, not an official OID.",
                    "Catalogue LOGS capability and target SDTM domain are not study-use approvals. If evidence is inadequate, select undetermined.",
                    "Record cited reasons. Submit independent reviews separately; do not exchange your answers before both reviews are frozen.",
                ],
                activities=records)


def review_template(packet):
    return dict(schema="private-activity-review-response/1", packet_sha256=digest(canonical(packet)),
                reviewer_id=None, signed_at=None, attests_independent_review=False,
                answers=[dict(key=row["key"],decision=None,library_forms=[],new_form_titles=[],
                              evidence=[],rationale=None) for row in packet["activities"]])


def _citation_keys(row):
    out = {row["source_ref"]}
    for key in ("route","target_sdtm_domain","category","m11_section"):
        out.update(row[key]["source_refs"])
    for enc in row["encounters"]:
        out.update(ref for ref in (enc["encounter_source_ref"], enc["schedule_source_ref"]) if ref)
    for c in row["concepts"]:
        out.add(c["source_ref"])
        out.update(c["target_sdtm_domain"]["source_refs"])
    out.update(c["source_ref"] for c in row["conditions"])
    return out


def _review(packet, response):
    if (response.get("schema") != "private-activity-review-response/1"
            or response.get("packet_sha256") != digest(canonical(packet))
            or response.get("attests_independent_review") is not True or not _text(response.get("reviewer_id"))
            or not _text(response.get("signed_at"))):
        raise ValueError("review must attest independence and bind to the frozen packet")
    try:
        stamp = datetime.fromisoformat(response["signed_at"])
        if stamp.utcoffset() is None: raise ValueError("time zone required")
    except ValueError as err:
        raise ValueError("signed_at must have an ISO-8601 timezone") from err
    choices = {}
    by_key = {r["key"]:r for r in packet["activities"]}
    forms = {r["id"]:set(r["source_refs"]) for r in packet["catalogue"]}
    for a in response["answers"]:
        key = a.get("key")
        decision = a.get("decision")
        if key not in by_key or key in choices or decision not in _SCOPES or not _text(a.get("rationale")):
            raise ValueError("one cited decision per packet row")
        lib, new, citations = (a.get(k,[]) for k in ("library_forms","new_form_titles","evidence"))
        if any(not isinstance(v,list) or not all(_text(t) for t in v) or len(v)!=len(set(v))
               for v in (lib,new,citations)):
            raise ValueError("review lists must carry unique, nonblank text")
        if bool(lib) != (decision in ("library_only","mixed")) or bool(new) != (decision in ("new_only","mixed")):
            raise ValueError("choices disagree with decision")
        source = _citation_keys(by_key[key])
        generic = set(citations)
        if not generic & source or not set(lib) <= set(forms):
            raise ValueError("source citation and known catalogue choices required")
        if any(not generic & forms[k] for k in lib):
            raise ValueError("each chosen catalogue form requires evidence")
        catalogue = set().union(*(forms[k] for k in lib))
        if generic - source - catalogue:
            raise ValueError("unknown evidence reference for this choice")
        choices[key] = (decision,tuple(sorted(lib)),tuple(sorted(new)))
    if set(choices)!=set(by_key):
        raise ValueError("incomplete review")
    return response["reviewer_id"].strip().casefold(), choices


def compare_reviews(packet, first, second):
    """Check two independently attested responses; do not resolve disagreements or confer approval."""
    rid1, a = _review(packet,first)
    rid2, b = _review(packet,second)
    if rid1==rid2: raise ValueError("two distinct reviewers required")
    agreement = sum(a[k]==b[k] for k in a)
    return dict(packet_sha256=digest(canonical(packet)), reviews_received=2, total=len(a), agreed=agreement,
                needs_adjudication=len(a)-agreement, agreed_undetermined=sum(a[k]==b[k] and a[k][0]=="undetermined" for k in a),
                clinical_approval=False, disagreement_keys=sorted(k for k in a if a[k]!=b[k]))


def _scope(value):
    match = re.fullmatch(r"([A-Z]{2,12}-[0-9]{2,8})@([0-9]+\.[0-9]+)",value)
    if not match: raise argparse.ArgumentTypeError("use STUDY-ID@VERSION")
    return StudyScope(*match.groups())


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    build=sub.add_parser("build");build.add_argument("kit",type=Path)
    build.add_argument("--baseline",type=_scope,action="append",required=True)
    build.add_argument("--amendment",type=_scope,action="append",default=[])
    build.add_argument("--prior-exposure",action="append",required=True)
    build.add_argument("--output-dir",type=Path,required=True)
    cmp=sub.add_parser("compare")
    cmp.add_argument("packet",type=Path);cmp.add_argument("first",type=Path);cmp.add_argument("second",type=Path)
    cmp.add_argument("--packet-sha256",required=True)
    args=ap.parse_args()
    if args.command=="compare":
        p=json.loads(args.packet.read_bytes())
        if digest(canonical(p))!=args.packet_sha256:ap.error("packet does not match its frozen digest")
        print(json.dumps(compare_reviews(p,json.loads(args.first.read_bytes()),json.loads(args.second.read_bytes()))))
        return
    kit=_Kit(args.kit)
    p=make_packet([(s,kit.source(s)) for s in args.baseline], [(s,kit.source(s)) for s in args.amendment],
                  kit.library(),prior_exposure=args.prior_exposure)
    args.output_dir.mkdir(mode=0o700)
    files={"activity-packet.json":p,"blank-response.json":review_template(p),
           "manifest.json":{"schema":"private-activity-review-manifest/1",
                            "packet_sha256":digest(canonical(p)),"source_manifest":p["source_manifest"],
                            "catalogue_sha256":p["catalogue_sha256"],"prior_exposure":p["prior_exposure"],
                            "baseline_activity_count":p["baseline_activity_count"],
                            "amendment_activity_count":p["amendment_activity_count"], "review_status":"pending"}}
    for name,v in files.items():
        (args.output_dir/name).write_bytes(canonical(v))
    print(json.dumps({"packet_sha256":digest(canonical(p)),"manifest_sha256":digest(canonical(files["manifest.json"])),
                      "baseline_activities":p["baseline_activity_count"],"amendment_activities":p["amendment_activity_count"]}))


if __name__=="__main__":
    main()
