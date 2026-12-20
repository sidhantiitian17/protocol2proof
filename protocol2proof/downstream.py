"""Draft, evidence-linked downstream specifications. No clinical approvals are inferred.

Catalogue inputs are normalized JSON dictionaries with explicit IDs and evidence
pointers. Unknown values remain JSON null, not fallback codes or fabricated limits.
"""
from urllib.parse import quote


def _tokens(value):
    return [x for x in (value or []) if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def _key(value):
    return value.strip().casefold() if isinstance(value, str) else ""


def _row(kind, obligation, catalogue=None, *, key=None, classification=None, **fields):
    catalogue = catalogue or {}
    return {
        "id": kind + ":" + quote(str(key or obligation["id"]), safe=""),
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


def build_downstream(ledger: dict, collection: dict, library: dict) -> dict:
    """Compile review proposals only; do not treat these as validation or submission metadata."""
    out = {name: [] for name in ("dta", "edit_checks", "dmp", "reports", "sdtm", "warnings")}
    for o in ledger.get("obligations", []):
        if _key(o.get("route")) in {"vendor", "both"}:
            out["dta"].append(_vendor(o, library))
    return out
