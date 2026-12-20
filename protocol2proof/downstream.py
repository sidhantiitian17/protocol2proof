"""Draft, evidence-linked downstream specifications. No clinical approvals are inferred.

Catalogue inputs are normalized JSON dictionaries with explicit IDs and evidence
pointers. Unknown values remain JSON null, not fallback codes or fabricated limits.
"""
from urllib.parse import quote


def _tokens(value):
    return [x for x in (value or []) if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def _key(value):
    return value.strip().casefold() if isinstance(value, str) else ""


def _row(prefix, obligation, catalogue=None, *, key=None, classification=None, **fields):
    catalogue = catalogue or {}
    return {
        "id": prefix + ":" + quote(str(key or obligation["id"]), safe=""),
        "obligation_ids": [obligation["id"]],
        "evidence": list(dict.fromkeys(_tokens(obligation.get("evidence"))
                                       + _tokens(catalogue.get("evidence")))),
        "classification": classification,
        "review_state": "pending",
        **fields,
    }


def _vendor(o, library):
    def matches(c):
        required = ("concept", "source", "specimen", "unit")
        return (all(_key(c.get(k)) and (c[k] == o.get(k) if k == "unit" else
                                        _key(c[k]) == _key(o.get(k))) for k in required)
                and all(not o.get(k) or c.get(k) == o[k] for k in ("domain", "test_code"))
                and c.get("vendor_code") and c.get("id") and _tokens(c.get("evidence")))
    candidates = [c for c in library.get("vendor_tests", []) if matches(c)]
    c = candidates[0] if len(candidates) == 1 else {}
    return _row("DTA", o, c, classification="Reused" if c else None,
                source=o.get("source"), concept=o.get("concept"), specimen=o.get("specimen"),
                unit=o.get("unit"), encounter_id=o.get("encounter_id"), visit_label=o.get("visit_label"),
                condition=o.get("condition"), vendor_code=c.get("vendor_code"),
                vendor_test_id=c.get("id"),
                review_reason="Confirm catalogue match." if c else
                "No unique evidenced vendor test. Request mapping; conversions are not registrations.")


def _check(o):
    day, before, after = (o.get(k) for k in ("target_day", "window_before", "window_after"))
    valid = all(type(x) is int for x in (day, before, after)) and min(before, after) >= 0
    return _row("WINDOW", o, classification="New" if valid else None,
                kind="visit_window", encounter_id=o.get("encounter_id"), condition=o.get("condition"),
                lower_day=day - before if valid else None, upper_day=day + after if valid else None,
                review_reason="Inclusive protocol day bounds; verify visit applicability." if valid else
                "Not evaluable: a fixed day and both nonnegative window widths are required.")


def evaluate_visit_window(check, actual_day):
    """True inside the inclusive range, False outside, None for absent/invalid timing."""
    lo, hi = check.get("lower_day"), check.get("upper_day")
    return lo <= actual_day <= hi if all(type(x) is int for x in (lo, hi, actual_day)) else None


def _management(o, lib, out, linked):
    proposals = [c for c in lib.get("dmp", []) if c.get("id") and _key(c.get("concept"))
                 and _key(c["concept"]) == _key(o.get("concept"))]
    for c in proposals or [{}]:
        rid = c.get("report_id")   # An ItemID is never a fallback ReportID.
        matches = [r for r in lib.get("reports", []) if rid and r.get("id") == rid
                   and _tokens(r.get("evidence"))]
        unit = c.get("unit")
        valid_limit = c.get("threshold") is not None and unit and unit == o.get("unit") and _tokens(c.get("evidence"))
        row = _row("DMP", o, c, classification="Reused" if valid_limit else None,
                   item_id=c.get("id"), report_id=rid, threshold=c.get("threshold") if valid_limit else None,
                   unit=unit if valid_limit else None, concept=o.get("concept"),
                   report_link_status="unlinked" if not rid else "matched" if len(matches)==1 else "unresolved",
                   review_reason="Confirm catalogued limit and study applicability." if valid_limit else
                   "No evidenced applicable limit. No threshold proposed.")
        if c.get("id"):
            row["id"] += ":" + quote(str(c["id"]), safe="")
        out["dmp"].append(row)
        if len(matches) == 1 and _tokens(c.get("evidence")):
            r = matches[0]
            if rid not in linked:
                linked[rid] = _row("REPORT", o, r, key=rid, classification="Reused",
                                   report_id=rid, label=r.get("label"), review_reason="Confirm explicit DMP report link.")
            target = linked[rid]
            for key, additions in (("obligation_ids", [o["id"]]), ("evidence", row["evidence"])):
                target[key] = list(dict.fromkeys(target[key] + additions))


def build_downstream(ledger: dict, collection: dict, library: dict) -> dict:
    """Compile review proposals only; do not treat these as validation or submission metadata."""
    out = {name: [] for name in ("dta", "edit_checks", "dmp", "reports", "sdtm", "warnings")}
    linked = {}
    for o in ledger.get("obligations", []):
        if _key(o.get("route")) in {"vendor", "both"}:
            out["dta"].append(_vendor(o, library))
        out["edit_checks"].append(_check(o))
        _management(o, library, out, linked)
    out["reports"] = list(linked.values())
    return out
