"""Draft, evidence-linked downstream specifications. No clinical approvals are inferred.

Catalogue inputs are normalized JSON dictionaries with explicit IDs and evidence
pointers. Unknown values remain JSON null, not fallback codes or fabricated limits.
"""
import math
import re
from collections import Counter, defaultdict
from urllib.parse import quote

from .target_conditions import target_applies
from .dmp_scope import resolve_link, threshold_context
from .scope_schema import supported_scope_keys, study_scope_matches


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


def _compatible(candidate, obligation, keys):
    """A supplied catalogue constraint must match; absence is not a conversion."""
    def same(k):
        expected, actual = candidate.get(k), obligation.get(k)
        return expected is None or (type(expected) is type(actual) and expected == actual)
    return all(same(k) for k in keys)


VISIT_SCOPE = ("activity_id", "concept_id", "encounter_id", "visit_label", "target_day", "condition",
              "design_id", "timeline_id", "instance_id")


def _grounded(candidate, obligation):
    if not supported_scope_keys(candidate):
        return False
    if "encounter_ids" in candidate:
        ids = candidate["encounter_ids"]
        if not isinstance(ids, list) or not ids or not all(isinstance(v,str) and v.strip() for v in ids):
            return False
        if obligation.get("encounter_id") not in ids:
            return False
    for key in VISIT_SCOPE:
        value = candidate.get(key)
        if value is None: continue
        if key == "target_day":
            if type(value) is not int: return False
        elif not isinstance(value,str) or not value.strip():
            return False
    return bool(("crosswalk_obligation_id" not in candidate or
                 candidate["crosswalk_obligation_id"] == obligation.get("id") and bool(obligation.get("id")))
                and _tokens(obligation.get("evidence")) and _tokens(candidate.get("evidence"))
                and _compatible(candidate, obligation, VISIT_SCOPE))


def _identifiable_library(library, warnings):
    """An ID is resolved against the whole namespace, not just the eligible subset."""
    clean = {}
    for family in ("vendor_tests", "dmp", "reports", "sdtm"):
        items = library.get(family, [])
        identified = [r for r in items if isinstance(r,dict) and _key(r.get("id"))]
        counts = Counter(r["id"] for r in identified)
        clean[family] = [r for r in identified if counts[r["id"]] == 1]
        if len(clean[family]) != len(items):
            warnings.append(f"{family}: omitted {len(items)-len(clean[family])} records with missing or ambiguous IDs.")
    return clean


def _vendor(o, library):
    def matches(c):
        required = ("concept", "source", "specimen", "unit")
        return (all(_key(c.get(k)) and (c[k] == o.get(k) if k == "unit" else
                                        _key(c[k]) == _key(o.get(k))) for k in required)
                and all(not o.get(k) or c.get(k) == o[k] for k in ("domain", "test_code"))
                and _key(c.get("vendor_code")) and _grounded(c, o))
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
    valid = bool(_tokens(o.get("evidence"))) and all(type(x) is int for x in (day, before, after)) and min(before, after) >= 0
    return _row("WINDOW", o, classification="New" if valid else None,
                kind="visit_window", encounter_id=o.get("encounter_id"), condition=o.get("condition"),
                lower_day=day - before if valid else None, upper_day=day + after if valid else None,
                review_reason="Inclusive protocol day bounds; verify visit applicability." if valid else
                "Not evaluable: a fixed day and both nonnegative window widths are required.")


def evaluate_visit_window(check, actual_day):
    """True inside the inclusive range, False outside, None for absent/invalid timing."""
    lo, hi = check.get("lower_day"), check.get("upper_day")
    return lo <= actual_day <= hi if all(type(x) is int for x in (lo, hi, actual_day)) else None


def _management(o, lib, out, linked, study_id, version):
    proposals = []
    for item in lib.get("dmp", []):
        if "applicability_links" in item:
            link = resolve_link(item, o, study_id, version)
            if not link or not _grounded(item,o) or not _compatible(item,o,("specimen","source","domain","unit","test_code")):
                continue
            proposals.append((item,link))
        elif _key(item.get("concept")) and _key(item["concept"]) == _key(o.get("concept")):
            # Legacy normalized catalogues explicitly bind concept; no inference from item prose.
            proposals.append((item,None))
    for c, link in proposals or [({},None)]:
        rid = c.get("report_id")   # An ItemID is never a fallback ReportID.
        matches = [r for r in lib.get("reports", []) if rid and r.get("id") == rid
                   and _grounded(r, o) and _compatible(r, o, ("unit","source","domain","specimen","test_code"))
                   and (not r.get("concept") or _key(r["concept"]) == _key(o.get("concept")))]
        unit = c.get("unit")
        threshold = c.get("threshold")
        numeric = type(threshold) is int or (type(threshold) is float and math.isfinite(threshold))
        applicable = _grounded(c, o) and _compatible(
            c, o, ("specimen", "source", "domain", "unit", "test_code")
        )
        context = threshold_context(c) if link else None
        valid_limit = applicable and numeric and bool(unit) and (not link or context is not None)
        # A threshold is optional for some DMP items. Malformed asserted limits
        # are not equivalent to absent limits; exports must not promote the link.
        report_match = len(matches) == 1 and applicable and (threshold is None or valid_limit)
        row = _row("DMP", o, c, classification="Reused" if valid_limit else None,
                   item_id=c.get("id"), report_id=rid, threshold=c.get("threshold") if valid_limit else None,
                   unit=o.get("unit"), threshold_unit=unit if valid_limit else None, concept=o.get("concept"),
                   report_link_status="unlinked" if not rid else "matched" if report_match else "unresolved",
                   review_reason="Confirm catalogued limit and study applicability." if valid_limit else
                   "No evidenced applicable limit. No threshold proposed.")
        if link:
            row["applicability_basis"] = link["basis"]
            row["applicability_evidence"] = list(link["evidence"])
            row["evidence"] = list(dict.fromkeys(row["evidence"] + link["evidence"]))
            row["threshold_context"] = context if valid_limit else None
            if not rid:
                row["report_link_status"] = "not_required" if link.get("null_report_reason") == "not_required" else "unspecified"
            if not valid_limit:
                row["review_reason"] = "Study item linked by explicit evidence; no executable threshold proposed."
        if c.get("id"):
            row["id"] += ":" + quote(str(c["id"]), safe="")
        out["dmp"].append(row)
        if report_match:
            r = matches[0]
            if rid not in linked:
                linked[rid] = _row("REPORT", o, r, key=rid, classification="Reused",
                                   report_id=rid, label=r.get("label"), review_reason="Confirm explicit DMP report link.")
            target = linked[rid]
            for key, additions in (("obligation_ids", [o["id"]]), ("evidence", row["evidence"])):
                target[key] = list(dict.fromkeys(target[key] + additions))


def _mapping(o, source_rows, library):
    def eligible(c):
        domain, variable = c.get("domain"), c.get("variable")
        return (
            c.get("approved") is True and _grounded(c, o) and target_applies(c,o)
            and _key(c.get("concept")) and _key(c["concept"]) == _key(o.get("concept"))
            and isinstance(domain, str) and re.fullmatch(r"[A-Z]{2}", domain)
            and isinstance(variable, str) and re.fullmatch(r"[A-Z][A-Z0-9]{0,7}", variable)
            and (variable.startswith(domain) or variable in {"STUDYID", "DOMAIN", "USUBJID"})
            and _key(c.get("origin")) and _key(c.get("method"))
            and (not o.get("domain") or o["domain"] == domain)
            and _compatible(c, o, ("unit", "specimen", "test_code", "source"))
        )

    candidates = [c for c in library.get("sdtm", []) if eligible(c)]
    mapping = candidates[0] if len(candidates) == 1 else {}
    row = _row("SDTM", o, mapping, classification="Reused" if mapping else None,
               declared_domain=o.get("domain"), mapping_id=mapping.get("id"),
               sdtm_target=f"{mapping['domain']}.{mapping['variable']}" if mapping else None,
               target_where=mapping.get("where"),origin=mapping.get("origin"), method=mapping.get("method"), condition=o.get("condition"),
               source_row_ids=[r["id"] for r in source_rows], concept=o.get("concept"),
               source_target_proposals=sorted({r["sdtm_target"] for r in source_rows
                                               if isinstance(r.get("sdtm_target"), str) and r["sdtm_target"]}),
               review_reason="Review catalogued variable, origin, derivation and terminology." if mapping else
               "No unique approved catalog mapping; protocol claims and collection proposals are not validation.")
    row["evidence"] = list(dict.fromkeys(row["evidence"] + [
        ptr for field in source_rows for ptr in _tokens(field.get("evidence"))]))
    return row


def build_downstream(ledger: dict, collection: dict, library: dict) -> dict:
    """Compile review proposals only; do not treat these as validation or submission metadata."""
    out = {name: [] for name in ("dta", "edit_checks", "dmp", "reports", "sdtm", "warnings")}
    library = _identifiable_library(library, out["warnings"])
    library = {family:[r for r in rows if study_scope_matches(r,ledger)] for family,rows in library.items()}
    linked = {}
    by_source = defaultdict(list)
    for r in collection.get("cdash", []):
        for oid in r.get("obligation_ids", []):
            by_source[oid].append(r)
    for o in ledger.get("obligations", []):
        if _key(o.get("route")) in {"vendor", "both"}:
            out["dta"].append(_vendor(o, library))
        out["edit_checks"].append(_check(o))
        _management(o, library, out, linked, ledger.get("study_id"), ledger.get("version"))
        out["sdtm"].append(_mapping(o, by_source[o["id"]], library))
    out["reports"] = list(linked.values())
    if out["sdtm"]:
        out["warnings"].append("Draft metadata only: domain suitability, controlled terminology and study applicability require review.")
    return out
