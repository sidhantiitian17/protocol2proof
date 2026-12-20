"""Independent review of synthetic protocol-design drafts; no clinical sign-off."""
from collections import defaultdict
from hashlib import sha256
import json


COLLECTION = frozenset({"ecrf", "cdash", "collation"})
ROUTES = {"edc": COLLECTION, "vendor": {"dta"}, "both": COLLECTION | {"dta"}}
FAMILIES = COLLECTION | {"dta", "edit_checks", "dmp", "reports", "sdtm"}


SEMANTIC_FIELDS = ("activity_id", "concept_id", "encounter_id", "visit_label", "target_day",
                   "window_before", "window_after", "unit", "condition", "specimen")


def _ids(row):
    refs = row.get("obligation_ids")
    return refs if isinstance(refs, list) and all(isinstance(x, str) and x for x in refs) else []


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


def verify(ledger: dict, artifacts: dict) -> dict:
    """Check draft consistency. ok=True never signifies approval, submission, or clinical validity."""
    issues, counts = [], {}
    covered = defaultdict(set)

    def issue(code, family=None, rid=None, oid=None, **detail):
        issues.append(dict(code=code, family=family, row_id=rid, obligation_id=oid, **detail))

    obligations = {}
    for ob in ledger.get("obligations", []):
        oid = ob.get("id")
        if not oid or oid in obligations:
            issue("INVALID_OBLIGATION_ID", oid=oid)
            continue
        obligations[oid] = ob
    if not obligations:
        issue("EMPTY_SOURCE_LEDGER")
    for family in sorted(artifacts):
        rows = artifacts[family]
        if family not in FAMILIES or not isinstance(rows, list):
            issue("UNKNOWN_FAMILY_OR_SHAPE", family)
            continue
        counts[family] = len(rows)
        seen = set()
        for row in rows:
            rid = row.get("id")
            if not rid or rid in seen:
                issue("INVALID_ROW_ID", family, rid)
            seen.add(rid)
            if not row.get("evidence"):
                issue("MISSING_EVIDENCE", family, rid)
            if row.get("review_state", "").casefold() == "approved":
                issue("UNVERIFIED_APPROVAL", family, rid)
            refs = _ids(row)
            if not refs:
                issue("UNLINKED_ROW", family, rid)
            for oid in refs:
                ob = obligations.get(oid)
                if ob is None:
                    issue("ORPHAN_OBLIGATION", family, rid, oid)
                    continue
                covered[oid].add(family)
                expected = ROUTES.get(str(ob.get("route", "")).casefold())
                if expected is not None and family in (COLLECTION | {"dta"}) - expected:
                    issue("WRONG_ROUTE", family, rid, oid)
                if len(refs) == 1:
                    for field in SEMANTIC_FIELDS:
                        if field in row and field in ob and row[field] != ob[field]:
                            issue("SEMANTIC_MISMATCH", family, rid, oid, field=field)
    for oid, ob in obligations.items():
        if not ob.get("evidence"):
            issue("MISSING_SOURCE_EVIDENCE", oid=oid)
        expected = ROUTES.get(str(ob.get("route", "")).casefold())
        if expected is None:
            issue("UNRESOLVED_ROUTE", oid=oid)
            continue
        for family in sorted(expected - covered[oid]):
            issue("MISSING_ARTIFACT", family, oid=oid)
    return {"ok": not issues, "issues": issues, "counts": counts, "draft_only": True}
