"""Freeze one source-only diagnostic answer per packet activity. No reviewer or gold inputs."""
import argparse
from collections import Counter
import json
import os
import re
from pathlib import Path

from .nomination_compat import CONCEPT_WITHOUT_FIELDS, diagnostic_activity_report, read_recipe
from .no_bc_diagnostic import load_routes
from .recall_dev import StudyScope, _Kit, _design, canonical, digest


def freeze_answers(packet, prepared):
    manifest = {(r["study"],r["version"]):r for r in packet["source_manifest"]}
    if len(manifest) != len(packet["source_manifest"]) or set(prepared) != set(manifest):
        raise ValueError("source scopes differ from packet")
    src = {}
    for sv, (design_id, source_sha, rows) in prepared.items():
        if source_sha != manifest[sv]["source_sha256"] or len(rows) != manifest[sv]["activities"]:
            raise ValueError("source revision/row count differs from packet")
        for r in rows:
            aid = r["activity_id"]
            ident = (*sv, design_id, aid)
            if (ident in src or (r["study"],r["version"]) != sv or r["clinical_signoff"] is not False
                    or r["qualified"] is not False):
                raise ValueError("ambiguous or incorrectly scoped diagnostic activity")
            src[ident] = r["emitted_forms"]
    catalogue = {r["id"] for r in packet["catalogue"]}
    out, keys = [], set()
    for r in packet["activities"]:
        ident = (r["study"],r["version"],r["design_id"],r["source_activity_id"])
        if r["key"] != digest(canonical(list(ident))) or r["key"] in keys or ident not in src:
            raise ValueError("missing/duplicate or changed source identity")
        keys.add(r["key"])
        nominees = src.pop(ident)
        if not isinstance(nominees,list) or len(nominees) != len(set(nominees)):
            raise ValueError("malformed decision")
        marker = "NEW:" + ident[-1]
        if set(nominees) - catalogue - {marker}:
            raise ValueError("unknown form or placeholder bound to another activity")
        lib = sorted(set(nominees) & catalogue)
        new = marker in nominees
        role = ("mixed" if new and lib else "new_only" if new else "library_only" if lib else "undetermined")
        out.append(dict(key=r["key"], decision=role, library_forms=lib, new_form_titles=[]))
    if src:
        raise ValueError("source decisions outside packet")
    return dict(schema="blind-activity-prediction/1",packet_sha256=digest(canonical(packet)),
                prediction_origin="source_only_attested",answers=out)


_RULES = {
    ("CITED","historical own/new form hypothesis"):"cited_new",
    ("CITED","historical protocol name overlap"):"cited_name",
    ("CITED","historical same-section exposure mention"):"cited_section",
    ("NAME","historical containment of form-name words"):"name_contains",
    ("CLASS","non-identical protocol and catalogue names"):"class_name_conflict",
    ("CLASS","intervention verb proposal"):"class_intervention",
    ("CLASS","procedure-keyword proposal (not automatic)"):"class_procedure",
    ("PENDING","several form names match"):"pending_tie",
    ("PENDING","configured background section"):"pending_background",
    ("PENDING","no decisive candidate"):"pending_unresolved",
    ("PENDING",CONCEPT_WITHOUT_FIELDS):"pending_unresolved",
}


def _rule(tier, why):
    if tier == "BC":
        for prefix, name in (("BC fields ","bc_fields"),("no library form covers BC fields","bc_new"),
                             ("declared laboratory tests ->","bc_lab"),
                             ("named laboratory tests ","bc_lab"),("lesion bundle ","bc_bundle")):
            if why.startswith(prefix): return name
    try: return _RULES[(tier,why)]
    except KeyError as err: raise ValueError("unregistered tier/rule attribution") from err


def attribution(packet, prepared, prediction, profile):
    """Bind source selection rule and tier to a frozen answer, with no target labels."""
    if profile not in ("no-bc-plus","no-bc-auto") or freeze_answers(packet,prepared) != prediction:
        raise ValueError("prediction not bound to this source run")
    indexed={digest(canonical([*scope, design, row["activity_id"]])):row
             for scope,(design,_sha,rows) in prepared.items() for row in rows}
    return dict(schema="blind-activity-provenance/1", packet_sha256=prediction["packet_sha256"],
                prediction_sha256=digest(canonical(prediction)), profile=profile,
                rows=[dict(key=a["key"],tier=indexed[a["key"]]["tier"],
                           rule=_rule(indexed[a["key"]]["tier"],indexed[a["key"]]["why"]),
                           decision_sha256=digest(canonical(a))) for a in prediction["answers"]])


def verify_catalogue(packet, forms, expected_sha):
    """Match both the reviewer-visible projection and all matcher-used metadata (incl keywords)."""
    full = digest(canonical(forms))
    public = [{"id":oid, "title":r["name"], "catalogue_sdtm_domain":r.get("domain"),
               "catalogue_is_log_capability":r["is_log"], "questions":r.get("questions", []),
               "description":r.get("description"),"source_refs":r.get("evidence", [])}
              for oid,r in sorted(forms.items())]
    if full != expected_sha or packet["catalogue"] != public or packet["catalogue_sha256"] != digest(canonical(public)):
        raise ValueError("mismatched frozen catalogue")
    return full


def _save_exclusive(path,data):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        try: f.write(data)
        except BaseException:
            path.unlink(missing_ok=True)
            raise


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("kit",type=Path);ap.add_argument("packet",type=Path);ap.add_argument("--packet-sha256",required=True)
    for k in ("recipe","routes"):
        ap.add_argument("--"+k,type=Path,required=True);ap.add_argument("--"+k+"-sha256",required=True)
    ap.add_argument("--profile",choices=("no-bc-auto","no-bc-plus"),required=True)
    ap.add_argument("--catalogue-sha256",required=True,help="normalized full catalogue hash, separately pinned before review")
    ap.add_argument("--candidate-revision",required=True,help="declared full source Git commit")
    ap.add_argument("--sidecar",type=Path,required=True,help="new private rule-audit path; do not send to reviewers")
    ap.add_argument("--out",type=Path,required=True,help="new private JSON file; do not send to reviewers")
    a=ap.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}",a.candidate_revision):ap.error("full lowercase Git commit required")
    if a.sidecar.resolve()==a.out.resolve():ap.error("outputs must be distinct")
    packetbytes=a.packet.read_bytes()
    if digest(packetbytes)!=a.packet_sha256:ap.error("packet pin mismatch")
    packet=json.loads(packetbytes)
    if canonical(packet)!=packetbytes:ap.error("canonical frozen packet required")
    with a.recipe.open("rb") as f: recipe=read_recipe(f.read(65537),a.recipe_sha256)
    with a.routes.open("rb") as f: routes=load_routes(f.read(65537),a.routes_sha256)
    kit=_Kit(a.kit);forms=kit.library();prepared={};tiers=Counter()
    verify_catalogue(packet,forms,a.catalogue_sha256)
    for m in packet["source_manifest"]:
        sv=(m["study"],m["version"]);scope=StudyScope(*sv);doc=kit.source(scope)
        decisions,_=diagnostic_activity_report(doc,forms,recipe,scope=scope,routes=routes,include_class=a.profile=="no-bc-plus")
        prepared[sv]=(_design(scope,doc)["id"],digest(canonical(doc)),decisions)
        tiers.update(r["tier"] for r in decisions)
    answer=freeze_answers(packet,prepared);pred=canonical(answer)
    side=canonical(attribution(packet,prepared,answer,a.profile))
    _save_exclusive(a.out,pred)
    try: _save_exclusive(a.sidecar,side)
    except BaseException:
        a.out.unlink(missing_ok=True)
        raise
    print(json.dumps(dict(profile=a.profile,packet_sha256=a.packet_sha256,recipe_sha256=a.recipe_sha256,
                          routes_sha256=a.routes_sha256,prediction_sha256=digest(pred),activity_count=sum(tiers.values()),
                          provenance_sha256=digest(side),declared_candidate_revision=a.candidate_revision,
                          full_catalogue_sha256=a.catalogue_sha256,source_module_sha256={n:digest(
                              (Path(__file__).parent / n).read_bytes()) for n in (
                              "activity_prefreeze.py","nomination_compat.py","no_bc_diagnostic.py","recall_dev.py")},
                          sealed=True,scored=False,clinical_approval=False),sort_keys=True))

if __name__=="__main__":main()
