"""Preview Pending no-BC form nominations from exactly one participant study version."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import BadZipFile

from .ingest import load_protocol
from .recall_dev import _Kit, canonical
from .recall_matcher import _blocked_scope, _source_graph
from .recall_no_bc import nominate_no_bc, read_m11_paragraphs
from .service import StudyCatalog, _SOURCE


def _aggregate(items, forms):
    known = {row["form_oid"] for row in items}
    row = dict(items[0])
    row["evidence"] = sorted({ref for item in items for ref in item["evidence"]})
    # A conditional/unknown occurrence must not be silently swallowed by an
    # apparently positive sibling occurrence of the same source activity.
    if len(known) > 1:
        row.update(form_oid=None, evidence_class="orphan", evidence_classes=[],
                   reason="differing_occurrence_evidence")
    elif known == {None} and len({item["reason"] for item in items})>1:
        row.update(reason="multiple_unresolved_occurrence_reasons")
    else:
        precedence = ("bound_m11_assignment", "bound_usdm_description", "exact_source_title")
        classes = {c for item in items for c in item["evidence_classes"]}
        if classes:
            row["evidence_classes"] = [c for c in precedence if c in classes]
            row["evidence_class"] = row["evidence_classes"][0]
    oid = row["form_oid"]
    row["catalogue_is_log_capable"] = forms[oid]["is_log"] if oid is not None else None
    row["study_log_applicability"] = None
    row["nomination_role"] = "review_only_existing_form" if oid is not None else "review_only_unresolved"
    row["observations"] = len(items)
    return row


def review_kit(path, *, study, version):
    """Read one exact source/amendment, companion and eCRF catalogue; no labels."""
    if not isinstance(study, str) or not isinstance(version, str) or not _SOURCE.fullmatch(
            f"{study}_USDM_v4_Protocol_V{version}.json"):
        raise ValueError("expected a participant study ID and numeric version")
    kit = _Kit(path)
    catalog = StudyCatalog(path, library_reader=lambda _:kit.library())
    if (study,version) not in catalog._members:
        raise ValueError("the selected study/version is not an allowlisted participant source")
    document, forms, companion, protocol_sha = catalog._inputs(study,version)
    ledger = load_protocol(document)
    if (ledger["study_id"], ledger["version"]) != (study,version):
        raise ValueError("source identity differs from selected study/version")
    witnesses = read_m11_paragraphs(companion,ledger) if companion else ()
    acts, visits, instances, epochs = _source_graph(document)
    activities = defaultdict(list)
    for ob in ledger["obligations"]:
        did, aid = ob["design_id"], ob["activity_id"]
        activity = acts.get((did,aid))
        if activity is None or activity.get("biomedicalConceptIds"):
            continue
        observations = activities[did,aid]
        visit = visits.get((did,ob["encounter_id"]), {})
        instance = instances.get((did,ob["timeline_id"],ob["instance_id"]), {})
        scoped = _blocked_scope(ob,activity,visit,instance,instances,epochs)
        decision_ob = dict(ob, condition_scopes=[{"reason":"unsupported_source_scope"}]) if scoped else ob
        observations.extend(nominate_no_bc(decision_ob,forms,study=study,version=version,paragraphs=witnesses))
    items = [_aggregate(obs, forms) for _,obs in sorted(activities.items()) if obs]
    nominated = sum(row["form_oid"] is not None for row in items)
    catalog._unchanged()
    return dict(schema="no-bc-source-review/1",study=study,version=version,
                protocol_sha256=protocol_sha,companion_sha256=sha256(companion).hexdigest() if companion else None,
                normalized_catalogue_sha256=sha256(canonical(forms)).hexdigest(),
                review_only=True,clinical_signoff=False,items=items, counts=dict(
                    no_bc_activities=len(activities), nominated_pending=nominated,
                    unresolved_pending=len(items)-nominated, undocumented=len(activities)-len(items)),
                authority="Source hypotheses only; no study LOGS applicability, visit cells, reference score, or sponsor mapping.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("kit", type=Path, help="authorized participant ZIP, kept local")
    ap.add_argument("--study", required=True, help="selected study identifier from the source")
    ap.add_argument("--version", required=True, help="exact numeric version from the source")
    args = ap.parse_args(argv)
    try:
        report = review_kit(args.kit, study=args.study, version=args.version)
    except (OSError, BadZipFile, ValueError, TypeError, KeyError) as error:
        print(f"Source review refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
