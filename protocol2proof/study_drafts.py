"""Reviewable study drafts: every activity gets a suggestion, a person decides, outputs follow.

The strict compiler in ``collection``/``downstream`` leaves a row empty until sponsor evidence
exists. This layer fills the row from the participant library and labels it *Suggested*, so a
reviewer has something to accept or reject. A suggestion is never an approval: the reviewed
export contains approved mappings only.
"""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook

from .draft_occurrences import activity_occurrences, population_basis, provisional_oid
from . import ai_core, delivery, draft_ask, draft_changes, draft_compare, draft_design, draft_lineage_map, draft_new_forms, draft_proposals, draft_quality, draft_values, draft_whatif
from .draft_lineage_scoped import lineage_graph, lineage_records
from .ingest import _ext as declared_extension
from .draft_intake import MAX_BYTES, IntakeRefused, open_protocol
from .draft_transfers import CARD, DTA_TABLES, VISIT_MAP, transfers
from .export import _add_sheet
from .library import _read_workbook, _zip_inputs
from .nomination_compat import diagnostic_activity_report
from .recall_dev import StudyScope, _Kit, canonical, digest

RULES = Path(__file__).with_name("draft_rules.json")
EXT = "https://nest3.0/usdm-ext/"
PENDING = "PENDING"
TABLES = {
    "eCRF_Specification": {"Forms": "forms", "Fields": "fields", "Codelists": "codelists"},
    "CDASH_Metadata": {"Form_Templates": "cdash"},
    "Data_Transfer_Agreement": DTA_TABLES,
    "Edit_Check_Specification": {"EditChecks": "checks"},
    "Data_Management_Plan": {"DMP_Items": "dmp"},
    "Report_List": {"ReviewReports": "reports"},
    "SDTM_Metadata": {"Datasets": "datasets", "Variables": "variables", "Codelists": "sdtm_codelists"},
}
VISIT_COLUMNS = ("FolderOID", "Visit", "TargetDay", "WindowBefore(days)", "WindowAfter(days)", "Type",
                 "USDM Encounter ID", "Timing (protocol)")
STATES = {"approve": "approved", "reject": "rejected"}


class DraftUnavailable(ValueError):
    """The selected study or library cannot support a draft. The message is safe to show."""


# ---- inputs -----------------------------------------------------------------------------

def load_rules(path=None):
    rules = json.loads(Path(path or os.environ.get("P2P_DRAFT_RULES") or RULES).read_bytes())
    if not isinstance(rules, dict) or rules.get("schema") != "study-draft-rules/1":
        raise ValueError("Unsupported draft rules file")
    return rules


def bind_rules(rules, forms):
    """Resolve the configured form descriptions against this library. Never guess between two forms."""
    def one(label, spec):
        hits = [oid for oid, f in forms.items() if f["domain"] == spec["domain"]
                and re.search(spec["name"], f["name"], re.I)]
        if len(hits) != 1:
            raise DraftUnavailable(f"Draft rules need exactly one library form for '{label}'; found {len(hits)}.")
        return hits[0]
    log_only = {one(s["name"], s): "configured log-only form" for s in rules["log_only"]}
    recipe = {"collection_form": one("collection_form", rules["collection_form"]),
              "exposure_form": one("exposure", rules["roles"]["exposure"]), "log_only": log_only}
    routes = {"roles": {k: one(k, s) for k, s in rules["roles"].items()},
              "background_sections": rules["background_sections"]}
    return recipe, routes


def read_tables(kit):
    """Library rows with their original column names and order, so outputs follow the library layout."""
    out = {name: ([], []) for sheets in TABLES.values() for name in sheets.values()}
    for kind, member, raw in _zip_inputs(kit):
        sheets = TABLES.get(kind)
        if not sheets:
            continue
        rows, notes = defaultdict(list), []
        for title, row, _ in _read_workbook(raw, member, {t: () for t in sheets}, notes):
            rows[title].append({k: v for k, v in row.items() if not k.startswith("_")})
        with closing(load_workbook(BytesIO(raw), read_only=True)) as book:
            for title, name in sheets.items():
                if title in book.sheetnames:
                    header = next(book[title].iter_rows(values_only=True), ())
                    out[name] = ([h for h in header if h], rows[title])
    missing = [n for n in out if not out[n][0]]
    if missing:
        raise DraftUnavailable("The library lacks tables needed for a draft: " + ", ".join(missing))
    return out


def _ext(obj):
    return {e["url"][len(EXT):]: e.get("valueString") for e in obj.get("extensionAttributes", [])
            if str(e.get("url", "")).startswith(EXT)}


def _design(doc):
    version = doc["study"]["versions"][0]
    return version, version["studyDesigns"][0]


def _days(text):
    m = re.fullmatch(r"P(\d+)([DW])", text or "")
    return int(m[1]) * (7 if m[2] == "W" else 1) if m else None


def visits(doc):
    _, design = _design(doc)
    timings = {t["id"]: t for tl in design["scheduleTimelines"] for t in tl.get("timings", [])}
    out = []
    for e in design["encounters"]:
        t = timings.get(e.get("scheduledAtId"))
        nominal = _ext(e).get("nominalStudyDay")
        label = e.get("label") or e.get("name")
        wording = " ".join(filter(None, (label, e.get("description")))).lower()
        kind = ("Unscheduled" if re.search(r"unscheduled|early termination", wording) else
                "Repeating" if re.search(r"then every|\bevery \d|\(and day \d", wording) else
                "Scheduled" if t else "Event-driven")
        out.append(dict(zip(VISIT_COLUMNS, (
            "V" + re.sub(r"\W", "", e["id"].split("-")[-1]), label,
            int(nominal) if re.fullmatch(r"-?\d+", nominal or "") else None,
            _days(t.get("windowLower")) if t else None, _days(t.get("windowUpper")) if t else None,
            kind, e["id"], e.get("description")))))
    if len({v["FolderOID"] for v in out}) != len(out):
        raise DraftUnavailable("Visit identifiers do not give unique folder names.")
    return out


# ---- suggestions ------------------------------------------------------------------------

def _score(decision):
    """The matcher's own measure, with what it measures. None means no measure, not zero."""
    found = re.search(r"(\d\.\d+)\)?$", decision["why"])
    if decision["tier"] == "BC" and found:
        return min(1.0, float(found[1])), "share of the concept's fields found on the closest library form"
    if decision["tier"] == "NAME":
        return 1.0, "every word of the form name appears in the activity"
    if decision["tier"] == "CITED":
        return None, "the protocol names the form; not a similarity score"
    return None, "no score: matched on type of activity only"


MODIFIED = "Reused with modification"
REQUIRED = "Highly Recommended"


def suggest(doc, forms, tables, recipe, routes, *, study, version, document_source=False):
    """One suggestion per protocol activity, with the exact inputs an approval depends on."""
    ver, design = _design(doc)
    concepts = {b["id"]: b for b in ver.get("biomedicalConcepts", [])}
    decisions, unassigned = diagnostic_activity_report(
        doc, forms, recipe, scope=StudyScope(study, version), routes=routes, include_class=True)
    plan = {v["USDM Encounter ID"]: v for v in visits(doc)}
    try:
        occurrences = activity_occurrences(ver, design)
    except ValueError as err:
        raise DraftUnavailable(str(err)) from err
    conditions = defaultdict(list)
    for c in ver.get("conditions", []):
        for aid in c.get("appliesToIds", []):
            conditions[aid].append(c)
    criterion_text = {c["id"]: c.get("text") for c in ver.get("eligibilityCriterionItems", [])}
    criteria = sorted([c.get("name") or "", criterion_text.get(c.get("criterionItemId")) or ""]
                      for c in design.get("eligibilityCriteria", []))
    fields = defaultdict(list)
    for r in tables["fields"][1]:
        fields[r["FormOID"]].append(r)
    form_rows = {r["FormOID"]: r for r in tables["forms"][1]}
    items = []
    for activity, d in zip(design["activities"], decisions, strict=True):
        aid, info = activity["id"], _ext(activity)
        linked = [concepts[b] for b in activity.get("biomedicalConceptIds", [])]
        if document_source and linked and any(not b.get("properties") for b in linked):
            d={**d,"tier":"PENDING","why":"Document names a concept but does not establish form or fields.","forms":[],"alternatives":[],"citation":None}
        proposed = ["NEW" if f.startswith("NEW:") else f for f in d["forms"]]
        domains = {_ext(b).get("targetSdtmDomain") for b in linked} - {None}
        evidence = [{"kind": "Protocol activity", "text": " · ".join(filter(None, (
            activity["name"], info.get("category"), info.get("dataSource")))), "source": d["source_activity"]}]
        if d["citation"]:
            evidence.append({"kind": "Protocol names the form", "text": d["citation"]["text"],
                             "source": d["citation"]["pointer"]})
        if linked:
            names = list(dict.fromkeys(p["name"] for b in linked for p in b.get("properties", []))) or [b["name"] for b in linked]
            evidence.append({"kind": "Fields the protocol needs", "text": ", ".join(names[:12]) +
                             (f" and {len(names) - 12} more" if len(names) > 12 else ""),
                             "source": f"{len(linked)} biomedical concept(s)"})
        for oid in proposed:
            if oid in forms:
                evidence.append({"kind": "Library form", "text": f"{forms[oid]['name']}: {forms[oid]['description']}",
                                 "source": forms[oid]["evidence"][0]})
        occ = occurrences.get(aid, [])
        seen_at = sorted({o["encounter_id"] for o in occ if o["encounter_id"]})
        for o in occ:
            for c in o["conditions"]:
                evidence.append({"kind":"Condition", "text":c.get("text") or "Condition text unavailable",
                    "source":f"{o['timeline_id']}/{o['instance_id']}/{o['encounter_id']}, condition {c['id']}"})
        score, basis = _score(d)
        # The sample collection form holds no results, so result fields are not missing from it.
        change = [] if d["tier"] != "BC" or not proposed or "NEW" in proposed or recipe.get("collection_form") in proposed else draft_proposals.differences(
            linked, [r for o in proposed for r in fields[o]], tables["codelists"][1])
        for text in change:
            evidence.append({"kind": "Study-specific change", "text": text, "source": "protocol concept compared with the library form"})
        single = len(proposed) == 1 and proposed != ["NEW"]
        strong = single and d["tier"] == "BC" and score == 1.0 and not change
        # An approval holds only while each of these stays the same.
        basis_parts = {
            "activity": [activity["name"], info],
            "concepts": [_without_ids(b) for b in linked],
            "schedule": [[plan[e] for e in seen_at], occ],
            "population": population_basis(design),
            "conditions": [sorted(conditions[aid], key=canonical),
                           [[o["timeline_id"], o["instance_id"], o["encounter_id"], o["conditions"]] for o in occ if o["conditions"]]],
            "eligibility": criteria if "eligib" in (info.get("category") or "").lower() else [],
            "suggestion": [d["tier"], proposed, d["citation"] and d["citation"]["text"]],
            "library": [[form_rows[o], fields[o]] for o in proposed if o in form_rows],
        }
        parts = {k: digest(canonical(v)) for k, v in basis_parts.items()}
        name = d["citation"]["phrase"] if d["citation"] and proposed == ["NEW"] else (
            linked[0]["name"] if linked else activity["name"])
        items.append({
            "key": aid, "source_study": study, "activity": activity["name"], "tier": d["tier"], "why": d["why"], "forms": proposed,
            "classification": "New" if proposed == ["NEW"] else MODIFIED if change else "Reused" if proposed else None, "modification": "; ".join(change)[:500],
            "match_score": score, "score_basis": basis, "alternatives": [a for a in d["alternatives"] if a in forms],
            "new_name": (name[:1].upper() + name[1:])[:80], "domain": next(iter(domains)) if len(domains) == 1 else None,
            "encounters": seen_at, "occurrences": occ, "evidence": evidence, "bulk_ok": strong,
            "parts": parts, "dep_hash": digest(canonical(parts))})
    return items, [{"form": u["form"], "text": u["citation"]["text"]} for u in unassigned]


def study_items(doc, tables, rules, activity_items):
    """Decisions about the whole study: vendor transfers, visit checks, trial design, endpoints."""
    ver, design = _design(doc)
    concepts = {b["id"]: b for b in ver.get("biomedicalConcepts", [])}
    plan, seen_at = visits(doc), {i["key"]: set(i["encounters"]) for i in activity_items}
    study_id = ver["studyIdentifiers"][0]["text"]
    titles = {(t.get("type") or {}).get("decode"): t.get("text") for t in ver.get("titles", [])}
    sponsor = next((o.get("label") or o.get("name") for o in ver.get("organizations", [])
                    if "sponsor" in str((o.get("type") or {}).get("decode")).lower()), None)
    phase = ((design.get("studyPhase") or {}).get("standardCode") or {}).get("decode")
    found, notes = transfers(design["activities"], concepts, _ext, seen_at, plan, tables, rules, {
        "STUDYID": study_id, "protocol version": ver["versionIdentifier"], "study title": titles.get("Official Study Title"),
        "Sponsor name": sponsor, "phase": phase})
    checks, cases = draft_design.visit_checks(plan, tables, rules)
    if checks:
        found.append({"key": "CHECKS:VISITS", "kind": "checks", "activity": "Visit window checks", "why": "protocol visit windows",
            "tables": {"study_checks": checks, "cases": cases},
            "evidence": [{"kind": c["Check ID"], "text": c["Condition / Logic (Plain English)"], "source": c["Source Activity IDs"]} for c in checks] +
                [{"kind": "Test cases", "text": f"{len(cases)} cases: target, both limits, one day outside each limit, and no date", "source": ""}],
            "basis": {"visits": checks}})
    domains, remarks = draft_design.trial_design(ver, design, plan, study_id)
    found.append({"key": "DESIGN:SDTM", "kind": "design", "activity": "SDTM trial design", "why": "protocol arms, epochs, visits and criteria",
        "tables": domains, "basis": {"arms": [domains["SDTM_TA"], domains["SDTM_TE"]], "visits": domains["SDTM_TV"],
                                     "eligibility": [{k: v for k, v in r.items() if k != "TIVERS"} for r in domains["SDTM_TI"]], "summary": domains["SDTM_TS"]},
        "evidence": [{"kind": k.replace("SDTM_", ""), "text": f"{len(domains[k])} {what}", "source": where} for k, what, where in (
            ("SDTM_TA", "arm and element steps", "USDM arms, study cells"), ("SDTM_TE", "elements", "USDM elements"),
            ("SDTM_TV", "visits", "USDM encounters"), ("SDTM_TI", "eligibility criteria", "USDM eligibility criteria"),
            ("SDTM_TS", "summary parameters", "USDM study design"))] + [{"kind": "Needs attention", "text": t, "source": ""} for t in remarks]})
    ends = draft_design.endpoints(design, _ext, plan)
    if ends:
        found.append({"key": "QUALITY:ENDPOINTS", "kind": "quality", "activity": "Endpoints and critical data", "why": "protocol endpoints",
            "tables": {}, "endpoints": ends, "basis": {"endpoints": ends},
            "evidence": [{"kind": f"{e['Endpoint ID']} · {e['Level']}", "text": e["Endpoint"] or "", "source": ", ".join(e["activities"])} for e in ends] +
                [{"kind": "What approval adds", "text": "Critical-to-quality items for the forms that measure each primary endpoint", "source": ""}]})
    for i in found:
        i["basis"]["study_output"] = {k: [{x:y for x,y in r.items() if k!="dta_visits" or x!="VisitNumber"} for r in rows] for k,rows in i.get("tables", {}).items()}
        parts = {k: digest(canonical(v)) for k, v in i.pop("basis").items()}
        i.update(tier="STUDY", forms=[], classification=None, match_score=None, score_basis="", alternatives=[], new_name="", domain=None,
                 encounters=[], bulk_ok=False, parts=parts, dep_hash=digest(canonical(parts)))
    return found, notes


def _without_ids(value):
    """Source identifiers are renumbered between protocol versions; content is what matters."""
    if isinstance(value, dict):
        return {k: _without_ids(v) for k, v in value.items() if k != "id" and not k.endswith(("Id", "Ids"))}
    return [_without_ids(v) for v in value] if isinstance(value, list) else value


def with_state(items, history):
    """Join decisions to suggestions. A decision on changed inputs becomes 'stale', never silently kept."""
    by_key = defaultdict(list)
    for h in history:
        by_key[h["key"]].append(h)
    out = []
    for item in items:
        past = by_key[item["key"]]
        live = past[-1:] if past and past[-1]["dep_hash"] == item["dep_hash"] else []
        row = {**item, "decision": None, "state": "suggested", "changed": []}
        if live:
            row.update(decision=live[-1], state=STATES[live[-1]["action"]])
        elif past:
            row.update(decision=past[-1], state="stale",
                       changed=[k for k, v in item["parts"].items() if past[-1]["parts"].get(k) != v])
        out.append(row)
    return out


# ---- outputs ----------------------------------------------------------------------------

def new_form_oid(study_key, design_key, key, taken):
    oid = provisional_oid("NF", study_key, design_key, key)
    if oid in taken:
        raise DraftUnavailable("Provisional form identifier collides with another source.")
    return oid


def build(doc, items, tables, *, reviewed, log_only=(), notes=()):
    """Outputs in the library's own columns. ``reviewed`` keeps approved mappings only."""
    ver, design = _design(doc)
    concepts = {b["id"]: b for b in ver.get("biomedicalConcepts", [])}
    activities = {a["id"]: a for a in design["activities"]}
    scopes = {it["source_study"] for it in items if not it.get("kind")}
    if len(scopes) > 1:
        raise DraftUnavailable("Mixed study identities in source mappings.")
    identity = [next(iter(scopes), None), design["id"]]
    occurrence_rows = []
    form_rows = {r["FormOID"]: r for r in tables["forms"][1]}
    plan, chosen, open_items, lineage = visits(doc), {}, list(notes), []
    study_level = defaultdict(list)
    ends, by_activity = [], defaultdict(set)
    for it in items:
        state, dec = it["state"], it["decision"]
        if state != "approved":
            open_items.append({"Item": it["key"], "Activity": it["activity"], "Blocks reviewed export": "No" if state == "rejected" else "Yes",
                "Issue": {"suggested": "Not reviewed", "stale": "Approval no longer valid, review again",
                          "rejected": "Suggestion rejected"}[state]})
        if state == "rejected" or (reviewed and state != "approved"):
            continue
        approved = state == "approved"
        if it.get("kind"):
            mark = {"Review State": "Approved" if approved else "Suggested"}
            for name, rows in it["tables"].items():
                study_level[name] += [{**r, **mark} for r in rows]
            ends += [(e, mark) for e in it.get("endpoints", ())]
            continue
        for form in (dec["forms"] if approved else it["forms"]):
            new = form == "NEW"
            oid = new_form_oid(*identity, it["key"], {*form_rows, *chosen}) if new else form
            entry = chosen.setdefault(oid, {"new": new, "keys": [], "states": set(), "encounters": defaultdict(set), "log": None, "changes": [],
                "name": (dec["new_name"] if approved and new else it["new_name"]) if new else form_rows[form]["FormName"],
                "domain": it["domain"] if new else form_rows[form].get("Primary SDTM Domain")})
            entry["keys"].append(it["key"])
            by_activity[it["key"]].add(oid)
            entry["states"].add("Approved" if approved else "Suggested")
            change = "" if new else ((dec.get("modification") or "") if approved else it.get("modification", ""))
            if change:
                entry["changes"].append(change)
            if oid not in log_only:
                for occ in it["occurrences"]:
                    eid = occ["encounter_id"]
                    if eid:
                        entry["encounters"][eid].add(occ["conditional"])
                    occurrence_rows.append({"FormOID":oid, "Activity ID":it["key"], "Timeline ID":occ["timeline_id"],
                        "Instance ID":occ["instance_id"], "Encounter ID":eid,
                        "Applicability":"Conditional / scoped" if occ["conditional"] else "Scheduled source occurrence",
                        "Conditions":json.dumps(occ["conditions"], ensure_ascii=False),
                        "Source scope":json.dumps(occ["scope"], ensure_ascii=False),
                        "Review State":"Approved" if approved else "Suggested"})
            if new and approved:
                entry["log"] = dec["new_log"]
                if dec["new_log"] == "pending":
                    open_items.append({"Item": oid, "Activity": it["activity"], "Blocks reviewed export": "Yes",
                                       "Issue": "New form: decide whether it is a log form"})
            lineage.append({"FormOID": oid, "Activity ID": it["key"], "Activity": it["activity"],
                "Review State": "Approved" if approved else "Suggested", "Classification": "New" if new else MODIFIED if change else "Reused",
                "Match Score": it["match_score"] if form in it["forms"] else None,
                "Rationale": it["why"] if form in it["forms"] else "Chosen by the reviewer",
                "Evidence": " | ".join(f"{e['kind']}: {e['text']}" for e in it["evidence"]),
                "Protocol Source": it["evidence"][0]["source"],
                "Reviewer": dec["reviewer"] if approved else None, "Reason": dec["reason"] if approved else None, "Study-specific Change": change or None})

    def tags(entry):
        states = entry["states"]
        return {"Classification": "New" if entry["new"] else MODIFIED if entry["changes"] else "Reused",
                "Review State": next(iter(states)) if len(states) == 1 else "Partly approved",
                "Source Activity IDs": ", ".join(sorted(entry["keys"]))}
    forms, fields, codelists, grid, used = [], [], [], [], set()
    for oid, entry in sorted(chosen.items()):
        extra = tags(entry)
        is_log = {"yes": "Yes", "no": "No"}.get(entry["log"], PENDING) if entry["new"] else form_rows[oid].get("IsLog")
        grid.append({"FormOID": oid, "FormName": entry["name"],
                     **{v["FolderOID"]: ("MIXED" if flags == {False, True} else "CONDITIONAL" if True in flags else "X")
                        for v in plan if (flags := entry["encounters"].get(v["USDM Encounter ID"]))},
                     "LOGS": {"Yes": "X", PENDING: PENDING}.get(is_log), **extra})
        if not entry["new"]:
            forms.append({**form_rows[oid], **extra, "Study-specific Change": " | ".join(dict.fromkeys(entry["changes"])) or None})
            for r in tables["fields"][1]:
                if r["FormOID"] == oid:
                    fields.append({**r, **extra, "Classification": "Reused"})   # the change is described on the form
                    used.add(r.get("Codelist/Unit"))
            continue
        forms.append({"FormOID": oid, "FormName": entry["name"], "Primary SDTM Domain": entry["domain"] or PENDING,
                      "LibraryLevel": "Study", "IsLog": is_log, "Description": "Drafted from the protocol concept", **extra})
        props = [(k, b, p) for k in entry["keys"] for b in activities[k].get("biomedicalConceptIds", [])
                 for p in concepts[b].get("properties", [])]
        open_items.append({"Item": oid, "Activity": entry["name"], "Blocks reviewed export": "No",
            "Issue": f"New form: CDASH and SDTM variables needed for {len(props)} field(s)" if props else
                     "New form: the protocol lists no fields; design them"})
        seen_fields = {r.get("FieldOID") for r in tables["fields"][1]}
        for k, bid, p in props:
            try:
                field = provisional_oid("NI", *identity, k, bid, p.get("id"))
            except ValueError as err:
                raise DraftUnavailable(str(err)) from err
            if field in seen_fields:
                raise DraftUnavailable("Missing or conflicting source identity for a provisional field.")
            seen_fields.add(field)
            codes = p.get("responseCodes") or []
            for order, c in enumerate(codes, 1):
                codelists.append({"CodelistID": field + "_CL", "CodedValue": c["code"]["code"],
                                  "Decode": c["code"].get("decode"), "Order": order})
            fields.append({"FormOID": oid, "FieldOID": field, "Question Text": p["name"], "Short Question Text": p["name"],
                "CDASH Variable": PENDING, "Data Type": "codelist" if codes else p.get("datatype"),
                "Codelist/Unit": field + "_CL" if codes else declared_extension(p, "protocolUnit"), "LibraryLevel": "Study", "Core": REQUIRED if p.get("isRequired") else "Optional", **extra,
                **draft_new_forms.field_authority("Protocol biomedical-concept property", declared_extension(concepts[bid],"targetSdtmDomain"))})
    library = {o for o, e in chosen.items() if not e["new"]}
    down = _downstream(tables, library, form_rows, fields, open_items)
    extra = ("Classification", "Review State", "Source Activity IDs")
    head = lambda name, *more: [*tables[name][0], *(m for m in more if m not in tables[name][0])]
    marks = ("Classification", "Review State", "Source Activity IDs")
    down["checks"] = study_level["study_checks"] + [{**r, "Classification": "Reused"} for r in down["checks"]]
    own = draft_proposals.form_checks({"Forms": ((), forms), "Fields": ((), fields)})
    down["checks"] = study_level["study_checks"] + own + down["checks"][len(study_level["study_checks"]):]
    cases, _ = draft_design.library_cases(r for r in down["checks"] if r["Classification"] == "Reused" or r in own)
    critical = [{**r, **mark} for e, mark in ends for r in draft_design.critical_data([e], by_activity, chosen)]
    down["dmp"] = [{**r, "ItemID": f"STUDY-CDP-{n:03}"} for n, r in enumerate(critical, 1)] + down["dmp"]
    down["dmp"] = [{**r, "ReportID": r["ItemID"]} if str(r["ItemID"]).startswith("STUDY-CDP-") else r for r in down["dmp"]]
    down["reports"] = [{"ReportID": r["ItemID"], "Report": f"Primary endpoint listing: {r['Additional considerations']}"[:200], "LibraryLevel": "Study", "Category": "Listing",
        "Purpose": r["Data Review Check"], "Data source": f"eCRF domain {r['PrimaryDomain']}", "Applicability": "Proposed for this study; confirm"}
        for r in down["dmp"] if str(r["ItemID"]).startswith("STUDY-CDP-")] + down["reports"]
    endpoint_rows = [{**r, **mark} for e, mark in ends for r in draft_design.endpoint_rows([e], by_activity)]
    dta = lambda name, *more: (head(name, *more, "Review State"), study_level[name])
    out = {
        "Forms": (head("forms", *extra, "Study-specific Change"), forms), "Fields": (head("fields", "Target Resolution", *draft_new_forms.FIELD_COLUMNS, *extra), fields),
        "Codelists": (head("codelists"), [r for r in tables["codelists"][1] if r["CodelistID"] in used] + codelists),
        "Visits": (list(VISIT_COLUMNS), plan),
        "Occurrences": (["FormOID", "Activity ID", "Timeline ID", "Instance ID", "Encounter ID", "Applicability",
                         "Conditions", "Source scope", "Review State"], occurrence_rows),
        "Form_by_Visit": (["FormOID", "FormName", *(v["FolderOID"] for v in plan), "LOGS", *reversed(extra)], grid),
        "Form_Templates": (head("cdash", "Applicability"), down["cdash"]), "EditChecks": (head("checks", "Applicability", *marks), down["checks"]),
        "TestCases": ([*draft_design.CASES], study_level["cases"] + cases),
        "Endpoints": ([*draft_design.ENDPOINTS, "Review State"], endpoint_rows),
        "DMP_Items": (head("dmp", "Selected Because", "Review State", "Applicability"), down["dmp"]), "ReviewReports": (head("reports", "Applicability"), down["reports"]),
        "SDTM_Datasets": (head("datasets", "Applicability"), down["datasets"]),
        "SDTM_Variables": (head("variables", "Selected Because", "Applicability"), down["variables"]),
        "SDTM_Codelists": (head("sdtm_codelists", "Applicability"), down["sdtm_codelists"]),
        **{k: ([*columns, "Review State"], study_level[k]) for k, columns in draft_design.DESIGN.items()},
        "DTA_Summary": ([*CARD, "Review State"], study_level["dta_card"]), "DTA_Study": dta("dta_study"),
        "DTA_Concepts": dta("dta_concepts", "Classification", "Rationale", "Source Activity IDs"),
        "DTA_Visit_Map": ([*VISIT_MAP, "Review State"], study_level["dta_visits"]),
        "DTA_Requirements": dta("dta_requirements"), "DTA_Variables": dta("dta_variables"),
        "DTA_Reconciliation": dta("dta_reconciliation"), "DTA_Conversions": dta("dta_conversions")}
    return out, open_items, lineage


def _split(text):
    return [t.strip() for t in re.split(r"[;,]", text or "") if t.strip()]


def base_variables(tables):
    """How often the library defines each variable. A row with a Where Condition describes one value of it, not a second definition."""
    from collections import Counter
    return Counter((r.get("Domain"), r.get("Variable")) for r in tables["variables"][1] if not str(r.get("Where Condition") or "").strip())


def _downstream(tables, library, form_rows, fields, open_items=None):
    """Select library rows through the links the library declares. Nothing is written or invented here."""
    out = {k: [] for k in ("cdash", "checks", "dmp", "reports", "datasets", "variables", "sdtm_codelists")}
    if not library:
        return out
    names = {form_rows[o]["FormName"] for o in library}
    levels = {"Global"} | {form_rows[o].get("LibraryLevel") for o in library}
    domains = {form_rows[o].get("Primary SDTM Domain") for o in library}
    out["cdash"] = [r for r in tables["cdash"][1] if r["Template"] in names]
    out["checks"] = [r for r in tables["checks"][1] if r["CRF Form OID"] in library]
    for r in tables["dmp"][1]:
        primary, cross = r.get("PrimaryDomain"), _split(r.get("CrossDomains"))
        if primary == "ALL":
            why = "Library candidate: global scope"
        elif primary == "Multiple":
            why = "Library candidate: all listed domains represented" if cross and set(cross) <= domains | {"All"} else None
        else:
            why = f"Library candidate: {primary} represented" if primary and primary in domains else None
        if why and set(cross) <= domains | {"All"} and r.get("LibraryLevel") in levels and set(_split(r.get("Cross Form"))) <= names | {"All forms"}:
            out["dmp"].append({**r, "Selected Because": why})
    # ReportID is the link. It often differs from ItemID and may be blank.
    reports = {r["ReportID"] for r in out["dmp"] if str(r.get("ReportID") or "").strip()}
    out["reports"] = [r for r in tables["reports"][1] if r["ReportID"] in reports]
    targets = {(r.get("SDTM Target Domain"), r.get("SDTM Target Variable")) for r in fields if r["FormOID"] in library}
    from collections import Counter
    variable_keys = base_variables(tables)
    datasets = Counter(v.get("Dataset") for v in tables["datasets"][1])
    for field in fields:
        if field.get("FormOID") not in library:
            continue
        domain, variable = field.get("SDTM Target Domain"), field.get("SDTM Target Variable")
        exact = bool(domain and variable and datasets[domain] == 1 and variable_keys[domain, variable] == 1)
        field["Target Resolution"] = "Exact library row; not approved" if exact else "PENDING"
        if not exact and open_items is not None:
            problem = ("undeclared target" if not domain or not variable else
                       "duplicate dataset or variable" if datasets[domain] > 1 or variable_keys[domain, variable] > 1 else
                       "dataset or variable absent")
            open_items.append({"Item": str(field["FormOID"]) + "." + str(field.get("FieldOID") or "?"),
                               "Activity": field.get("Source Activity IDs", ""),
                               "Issue": f"SDTM target {domain or '<undeclared>'}.{variable or '<undeclared>'}: {problem}; separate review required",
                               "Blocks reviewed export": "No"})
    wanted = {d for d, _ in targets if d}
    out["datasets"] = [r for r in tables["datasets"][1] if r["Dataset"] in wanted]
    for r in tables["variables"][1]:
        origin = str(r.get("Origin / Source / Method / Comment") or "")
        cited = set(re.findall(r"\b([A-Z0-9]{2,8})\.[A-Z0-9]+", origin.split("CRF:", 1)[1])) if "CRF:" in origin else set()
        if r["Domain"] not in wanted or datasets[r["Domain"]] != 1 or not r["Variable"] or variable_keys[r["Domain"],r["Variable"]] != 1:
            continue
        if cited & library:
            why = "Library candidate: source references " + ", ".join(sorted(cited & library))
        elif (r["Domain"], r["Variable"]) in targets:
            why = "Library candidate: declared field target"
        elif not cited and not origin.startswith("Collected"):
            why = "Library candidate: assigned or derived in represented domain"
        else:
            continue
        out["variables"].append({**r, "Selected Because": why})
    lists = {r.get("Controlled Terminology") for r in out["variables"]}
    out["sdtm_codelists"] = [r for r in tables["sdtm_codelists"][1] if r["CodelistID"] in lists]
    for table, rows in out.items():
        out[table] = [{**r, "Applicability": "Candidate; independent review required"} for r in rows]
    return out


def draft_content_digest(book):
    """Fingerprint visible authored cells and sheet order, not ZIP timestamps or reviewer identity.

    Recompute on a saved workbook using load_workbook(..., data_only=False).
    Empty strings round-trip as blanks in XLSX. The receipt omits only its own value.
    """
    from hashlib import sha256
    from openpyxl.compat.strings import safe_string

    def logical(value):
        if value == "" or value is None:
            return None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return ["number", safe_string(value)]
        if hasattr(value, "isoformat"):
            return ["iso", value.isoformat()]
        return value

    h = sha256(b"protocol2proof.local-draft.cells/1\n")
    for sheet in book:
        h.update(canonical(["sheet", sheet.title]) + b"\n")
        for row in sheet.values:
            values = [logical(v) for v in row]
            if sheet.title == "README" and row[0] == "Content SHA-256":
                values[1] = None
            h.update(canonical(values) + b"\n")
    return h.hexdigest()


def workbook(study, version, tables, open_items, lineage, history, *, reviewed, gaps=(), quality=(), value_review=None, trace=None, document_receipt=None):
    book = Workbook()
    book.remove(book.active)
    status = ("Local rehearsal: typed reviewer names are not authenticated. Reviewed mappings only. Not clinical, sponsor or regulatory approval." if reviewed else
              "Local rehearsal draft. Contains suggestions that no one has approved; see Review State.")
    _add_sheet(book, "README", ("Item", "Value"), [{"Item": k, "Value": v} for k, v in {
        "Study": study, "Protocol version": version, "Status": status,
        **({"Local document SHA-256":document_receipt,"Document review":"Operator confirmed this parsed source for this version; clinical review pending."} if document_receipt else {}),
        "PENDING": "A person must supply this value. It was not found in the protocol or library.",
        "Values still to supply": str(sum(g["state"] != "filled" for g in gaps)),
        "Value snapshot reviewed locally": (value_review or {}).get("reviewed", False),
        "Value review receipt": (value_review or {}).get("receipt", ""),
        "Value snapshot reviewer (self-declared)": (value_review or {}).get("reviewer",""),
        "Value review reason": (value_review or {}).get("reason",""),
        "Content SHA-256": "",
        "Receipt schema": "protocol2proof.local-draft.cells/1 (logical cells; not a signature)"}.items()])
    for name, (columns, rows) in tables.items():
        _add_sheet(book, name, columns, rows)
    _add_sheet(book, "Lineage", ("FormOID", "Activity ID", "Activity", "Classification", "Review State", "Match Score",
               "Rationale", "Evidence", "Protocol Source", "Reviewer", "Reason", "Study-specific Change"), lineage)
    if trace is not None:
        rows, coverage = trace
        _add_sheet(book, "Lineage_Records", ("Study","Version","Scope","Activity","Review state","Kind","Source","Target","Evidence"), rows)
        _add_sheet(book, "Lineage_Coverage", ("Measure","Value"), [{"Measure":k,"Value":v} for k,v in coverage.items()])
    _add_sheet(book, "Open_Items", ("Item", "Activity", "Issue", "Blocks reviewed export"), open_items)
    _add_sheet(book, "Automatic_Checks", draft_quality.COLUMNS, quality)
    _add_sheet(book, "Supplied_Values", draft_values.VALUES, draft_values.supplied_rows(gaps))
    _add_sheet(book, "Decisions", ("id", "ts", "version", "key", "action", "forms", "new_name", "new_log", "reviewer",
               "reason", "bulk", "modification"), history)
    for label, cell in book["README"].iter_rows(min_row=2, max_col=2):
        if label.value == "Content SHA-256":
            cell.value = draft_content_digest(book)
            break
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# ---- decisions --------------------------------------------------------------------------

class MappingStore:
    """Append-only decision log. The database refuses edits and deletes."""
    def __init__(self, path=":memory:"):
        self._lock = Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute("""CREATE TABLE IF NOT EXISTS mapping_decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, study TEXT NOT NULL, version TEXT NOT NULL,
                key TEXT NOT NULL, action TEXT NOT NULL, forms TEXT NOT NULL, new_name TEXT, new_log TEXT,
                reviewer TEXT NOT NULL, reason TEXT NOT NULL, bulk INTEGER NOT NULL, dep_hash TEXT NOT NULL, parts TEXT NOT NULL)""")
            if "modification" not in {r["name"] for r in self._db.execute("PRAGMA table_info(mapping_decisions)")}:
                self._db.execute("ALTER TABLE mapping_decisions ADD COLUMN modification TEXT NOT NULL DEFAULT ''")
            for verb in ("UPDATE", "DELETE"):
                self._db.execute(f"CREATE TRIGGER IF NOT EXISTS mapping_no_{verb.lower()} BEFORE {verb} ON mapping_decisions "
                                 "BEGIN SELECT RAISE(ABORT, 'mapping decisions are append-only'); END")

    def history(self, study):
        with self._lock:
            rows = self._db.execute("SELECT * FROM mapping_decisions WHERE study=? ORDER BY id", (study,)).fetchall()
        return [{**dict(r), "forms": json.loads(r["forms"]), "parts": json.loads(r["parts"])} for r in rows]

    def add(self, study, version, decisions):
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            for d in decisions:
                last = self._db.execute("SELECT COALESCE(MAX(id),0) FROM mapping_decisions WHERE study=? AND version=? AND key=?", (study,version,d["key"])).fetchone()[0]
                if d.get("expected_seq",0)!=last:
                    raise HTTPException(409,"Decision changed; reload before deciding.")
                self._db.execute("INSERT INTO mapping_decisions (ts,study,version,key,action,forms,new_name,new_log,reviewer,"
                    "reason,bulk,dep_hash,parts,modification) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (ts, study, version, d["key"], d["action"],
                    json.dumps(d["forms"]), d["new_name"], d["new_log"], d["reviewer"], d["reason"], int(d["bulk"]),
                    d["dep_hash"], json.dumps(d["parts"]), d.get("modification", "")))


def _text(body, key, limit):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise HTTPException(400, f"{key} must be text of at most {limit} characters.")
    return value.strip()


def check_decisions(body, items, forms):
    """Validate the whole request before anything is stored."""
    if not isinstance(body, dict) or not isinstance(body.get("items"), list) or not body["items"]:
        raise HTTPException(400, "Select at least one suggestion.")
    reviewer, reason = _text(body, "reviewer", 160), _text(body, "reason", 2000)
    if not reviewer:
        raise HTTPException(400, "Enter the reviewer name.")
    current, bulk, out = {i["key"]: i for i in items}, len(body["items"]) > 1, []
    for entry in body["items"]:
        item = current.get(entry.get("key")) if isinstance(entry, dict) else None
        if not item:
            raise HTTPException(404, "Unknown activity in this study version.")
        if entry.get("dep_hash") != item["dep_hash"]:
            raise HTTPException(409, f"{item['key']} changed since it was opened. Reload and review it again.")
        action = entry.get("action")
        if action not in STATES:
            raise HTTPException(400, "Choose approve or reject.")
        if bulk and (action != "approve" or not item["bulk_ok"] or "forms" in entry):
            raise HTTPException(400, f"{item['key']} needs its own decision.")
        chosen, name, log, change = [], "", "", ""
        if item.get("kind"):
            if entry.get("forms"):
                raise HTTPException(400, f"{item['activity']} does not take forms.")
        elif action == "approve":
            chosen = entry.get("forms", item["forms"])
            if not isinstance(chosen, list) or not chosen or not all(isinstance(f, str) for f in chosen):
                raise HTTPException(400, f"Choose at least one form for {item['key']}.")
            chosen = sorted(set(chosen))
            if any(f != "NEW" and f not in forms for f in chosen):
                raise HTTPException(400, "A chosen form is not in the library.")
            if "NEW" in chosen:
                name, log = _text(entry, "new_name", 80) or item["new_name"], entry.get("new_log")
                if log not in ("yes", "no", "pending"):
                    raise HTTPException(400, "Say how the new form is filled in, or leave that pending.")
            if set(chosen) - {"NEW"}:
                # Without an answer the suggested change stands, so it cannot be lost by accident.
                change = _text(entry, "modification", 500) if "modification" in entry else item.get("modification", "") if chosen == sorted(item["forms"]) else ""
                if any(ord(c) < 32 for c in change):
                    raise HTTPException(400, "Describe the change on one line.")
                if change != item.get("modification", "") and not reason:
                    raise HTTPException(400, "Give a reason when you change how a library form is used.")
        if not reason and (action == "reject" or chosen != sorted(item["forms"])):
            raise HTTPException(400, "Give a reason when you reject or change a suggestion.")
        out.append(dict(key=item["key"], action=action, forms=chosen, new_name=name, new_log=log, reviewer=reviewer,
                        reason=reason, bulk=bulk, dep_hash=item.get("_basis",item["dep_hash"]), parts=item["parts"],modification=change,expected_seq=item.get("_seq",0)))
    if len({d["key"] for d in out}) != len(out):
        raise HTTPException(400, "Each activity can appear once.")
    return out


# ---- local API --------------------------------------------------------------------------

class DraftDesk:
    def __init__(self, catalog, store=None):
        self._catalog, self._store, self._lock = catalog, store, Lock()
        self._library, self._cache, self._values = None, {}, None

    @property
    def store(self):
        with self._lock:
            if self._store is None:
                self._store = MappingStore(os.environ.get("P2P_REVIEW_DB") or ":memory:")
            return self._store

    @property
    def values(self):
        with self._lock:
            if self._values is None:
                self._values = draft_values.ValueStore(os.environ.get("P2P_REVIEW_DB") or ":memory:")
            return self._values

    def _bound(self):
        self._catalog._unchanged()
        if self._library is None:
            rules, kit = load_rules(), self._catalog._kit
            forms = _Kit(kit).library()
            self._library = rules, forms, read_tables(kit), *bind_rules(rules, forms)
        return self._library

    def items(self, study, version):
        doc = self._catalog._inputs(study, version)[0]           # KeyError -> 404 for unknown studies
        if (study, version) not in self._catalog._members:
            raise DraftUnavailable("Suggested drafts need a participant library. This bundled example has none.")
        self._catalog._unchanged()
        rules, forms, tables, recipe, routes = self._bound()
        if (study, version) not in self._cache:
            items, unassigned = suggest(doc, forms, tables, recipe, routes, study=study, version=version,document_source=(study,version) in self._catalog.document_receipts)
            extra, notes = study_items(doc, tables, rules, items)
            items = items + extra
            # An override may select ANY catalogue OID, and report/rule/terminology
            # dependencies are not guaranteed to appear on a proposed form. Bind the
            # complete declared input snapshot; conservative extra review is preferable
            # to silently reusing an approval after an untracked dependency changed.
            pins = {key: digest(canonical(value)) for key, value in {
                "protocol_version": [study, version], "protocol_source": doc,
                "routing_configuration": [recipe,routes,rules]
            }.items()}
            if (study,version) in self._catalog.document_receipts:
                pins["confirmed_document_bytes"]=self._catalog.document_receipts[study,version]
            for item in items:
                item["parts"] = {**item["parts"], **pins}
                item["dep_hash"] = digest(canonical(item["parts"]))
            self._cache[study, version] = items, unassigned, notes
        return (doc, *self._cache[study, version])

    def _elsewhere(self, study):
        """Names of concepts and activities in the other open studies."""
        found = set()
        for s in self._catalog.list()["studies"]:
            if s["id"] != study:
                for v in s["versions"]:
                    if (s["id"], v) in self._catalog._members:
                        doc = self._catalog._inputs(s["id"], v)[0]
                        ver, design = _design(doc)
                        found |= {(s["id"], str(b.get("name"))) for b in [*ver.get("biomedicalConcepts", []), *design["activities"]]}
        return found

    def lineage_map(self, study, version, element=None):
        """Everything one element comes from and everything that follows from it, or the elements to choose from."""
        doc, v = self.items(study, version)[0], self.view(study, version)
        activities = _design(doc)[1]["activities"]
        nodes, down = draft_lineage_map.build(v, {a["id"]: a["name"] for a in activities}, {a["id"]: _ext(a).get("m11Section") for a in activities})
        if element is None:
            return {"elements": [{"id": n["id"], "kind": n["kind"], "label": n["label"][:160]} for n in nodes.values()]}
        if element not in nodes:
            raise HTTPException(404, "This element is not in the current draft.")
        return draft_lineage_map.focus(nodes, down, element)

    def selected_pin(self, choices):
        tables=self._bound()[2]
        form_rows={r["FormOID"]:r for r in tables["forms"][1]}
        ids=set(choices)-{"NEW"}
        if not ids<=form_rows.keys():return "missing"
        fields=[dict(r) for r in tables["fields"][1] if r["FormOID"] in ids]
        lists={r.get("Codelist/Unit") for r in fields}
        return digest(canonical([[form_rows[o] for o in sorted(ids)],fields,
           [r for r in tables["codelists"][1] if r["CodelistID"] in lists],
           _downstream(tables,ids,form_rows,fields)]))

    def view(self, study, version, *, reviewed=False, rules_only=False):
        """The whole draft. rules_only leaves out every decision, supplied value and AI value."""
        doc, items, unassigned, notes = self.items(study, version)
        rules, _, tables, recipe, _ = self._bound()
        history = [] if rules_only else self.store.history(study)
        # A decision is local to its exact version. Unreviewed amendments are
        # suggested again; no future-version event appears in a historical export.
        all_history=history
        history = [h for h in history if h["version"] == version]
        def number(v):
            return tuple(map(int,v.split("."))) if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*",v) else ()
        current=number(version)
        prior={}
        for h in all_history:
            hv=number(h["version"])
            if current and hv and hv<current:
                prev=prior.get(h["key"])
                if prev is None or (hv,h["id"])>(number(prev["version"]),prev["id"]):prior[h["key"]]=h
        latest={h["key"]:h for h in history}
        scoped = []
        for item in items:
            if item.get("kind") == "quality":
                links = sorted({key for end in item.get("endpoints", []) for key in end["activities"]})
                decisions = [[key,latest[key]["id"],latest[key]["action"],latest[key]["forms"],
                              self.selected_pin(latest[key]["forms"])] for key in links if key in latest]
                parts = {**item["parts"], "endpoint_mapping_choices":digest(canonical(decisions))}
                item = {**item, "parts":parts, "dep_hash":digest(canonical(parts))}
            scoped.append(item)
        rows = with_state(scoped, history)
        open_catalogue_pin=digest(canonical(tables))
        for row in rows:
            ancestor=prior.get(row["key"])
            row["amendment_review"]="no_prior_decision"
            if ancestor is not None:
                skip={"protocol_version","protocol_source","selected_dependencies"}
                changed=[k for k,pin in row["parts"].items() if k not in skip and ancestor["parts"].get(k)!=pin]
                if ancestor["parts"].get("selected_dependencies")!=self.selected_pin(ancestor["forms"]):changed.append("selected_dependencies")
                row["amendment_review"]="inputs_changed" if changed else "eligible_for_reconfirmation"
                row["prior_version"]=ancestor["version"]
                row["amendment_changed"]=changed
            prev=latest.get(row["key"])
            if prev and prev["action"]=="approve" and prev["parts"].get("selected_dependencies")!=self.selected_pin(prev["forms"]):
                row.update(state="stale",changed=["selected_dependencies"])
            seq=prev["id"] if prev else 0
            row.update(_basis=row["dep_hash"],_seq=seq)
            row["dep_hash"]=digest(canonical([row["_basis"],seq,open_catalogue_pin]))
        out, open_items, lineage = build(doc, rows, tables, reviewed=reviewed, log_only=recipe["log_only"], notes=notes)
        value_events = [] if rules_only else self.values.history(study, version)
        scope = (study, version, digest(canonical(doc)))
        supplied = [h for h in value_events if h["key"] != "__VALUE_REVIEW__"]
        reviews = [h for h in value_events if h["key"] == "__VALUE_REVIEW__"]
        token = digest(canonical(["local-value-set/1", scope, open_catalogue_pin,
                                  digest(canonical(rules)), history, supplied]))
        approved_values = bool(supplied and reviews and reviews[-1]["basis"] == token)
        value_review = {"reviewed": approved_values, "receipt": token,
                        "reviewer": reviews[-1]["reviewer"] if approved_values else "",
                        "reason": reviews[-1]["value"] if approved_values else ""}
        if reviewed and not approved_values:
            supplied = []
        out, designs = draft_values.design_forms(out, supplied, scope=scope)
        gaps = draft_values.status(draft_values.gaps(out, scope=scope), supplied)
        from collections import Counter
        pair_counts = base_variables(tables)
        if reviewed:
            draft_values.withhold_unverified_targets(out,gaps,pair_counts)
        out = draft_values.apply(out, gaps, reviewed_export=reviewed, pair_counts=pair_counts)
        if not reviewed:
            out, hints = ai_core.annotate(out, supplied, gaps, scope)
            for item, activity, issue in hints:
                open_items.append({"Item": item, "Activity": activity, "Issue": issue, "Blocks reviewed export": "No"})
        ver, design = _design(doc)
        words = {c["id"]: c.get("text") for c in ver.get("eligibilityCriterionItems", [])}
        checks, examples = draft_design.study_checks(out, [(c["id"], words.get(c.get("criterionItemId"))) for c in design.get("eligibilityCriteria", [])])
        own = sum(r["Classification"] == "New" for r in out["EditChecks"][1])      # study checks come first
        out["EditChecks"] = out["EditChecks"][0], [*out["EditChecks"][1][:own], *checks, *out["EditChecks"][1][own:]]
        out["TestCases"] = out["TestCases"][0], [*out["TestCases"][1], *examples]
        proposed = draft_proposals.proposals(out, tables)
        draft_proposals.fill(gaps, proposed, out)
        out["New_Forms"] = draft_proposals.FORMS, draft_proposals.candidates(out, lineage, self._elsewhere(study))
        out["New_Form_Proposals"] = draft_proposals.COLUMNS, proposed
        out["New_SDTM_Metadata"] = draft_proposals.METADATA, draft_proposals.metadata(proposed, out, tables)
        columns, cases = out["TestCases"]
        have = {r["Check ID"] for r in cases}
        uncovered = [r for r in out["EditChecks"][1] if r["Check ID"] not in have]
        written, done = draft_values.written_cases(uncovered, supplied, scope=scope)
        out["TestCases"] = columns, [*cases, *written]
        note = lambda item, activity, issue: open_items.append({"Item": item, "Activity": activity, "Issue": issue, "Blocks reviewed export": "No"})
        waiting = defaultdict(int)
        for g in gaps:
            waiting[g["group"]] += g["state"] != "filled"
        for group, n in waiting.items():
            if n:
                note("Values", group, f"{n} value(s) to supply")
        for d in designs:
            if not d["fields"]:
                note(d["form"], d["name"], "New form: the protocol lists no fields; design them")
        if len(uncovered) > len(done):
            note("TestCases", "Library edit checks",
                 f"{len(uncovered) - len(done)} checks need test cases written by a person; their wording does not fix an outcome")
        variables = defaultdict(set)
        for r in tables["variables"][1]:
            variables[r["Domain"]].add(r["Variable"])
        quality = draft_quality.check(out, variables, rules["quality"])
        return dict(value_review=value_review, value_scope=scope, value_revision=max((h["id"] for h in value_events),default=0), has_value_events=any(h["key"]!="__VALUE_REVIEW__" for h in value_events), quality=quality, items=rows, tables=out, open=open_items, lineage=lineage, history=history, unassigned=unassigned,
                    preview_rows=rules["preview_rows"], gaps=gaps, designs=designs, uncovered=uncovered, written=written)

    def package(self, study, version, *, reviewed=False):
        """The study package. Raises 409 while a reviewed package still waits for decisions."""
        v = self.view(study, version, reviewed=reviewed)
        blocking = [o for o in v["open"] if o["Blocks reviewed export"] == "Yes"]
        if reviewed and blocking:
            raise HTTPException(409, f"{len(blocking)} item(s) still need a decision before a reviewed package.")
        listed = [(s["id"], x) for s in self._catalog.list()["studies"] if s["source"] != "synthetic" for x in s["versions"]]
        number = lambda text: tuple(map(int, re.findall(r"\d+", text)))
        earlier = max((x for s, x in listed if s == study and number(x) < number(version)), key=number, default=None)
        old = self.view(study, earlier, reviewed=reviewed) if earlier else None
        plain = [(d["tables"], d["lineage"]) for d in (self.view(study, x, rules_only=True) for x in (earlier, version))] if old else None
        return delivery.package(study, version, v["tables"], v["lineage"], v["open"], self._bound()[2], activities=self.sections(study, version),
                                before=(old["tables"], old["lineage"]) if old else None, rules=plain, history=v["history"], quality=v["quality"], reviewed=reviewed)

    def sections(self, study, version, doc=None):
        """The protocol section each activity cites."""
        design = _design(doc or self.items(study, version)[0])[1]
        return {a["id"]: _ext(a).get("m11Section") for a in design.get("activities", [])}

    def planning_package(self, study, version, body):
        """The drafts a proposed change would give, marked hypothetical. Nothing is saved."""
        plan = self.planning_preview(study, version, body)
        doc = self.items(study, version)[0]
        after = draft_whatif.preview(doc, study, version, body["edit"], source_sha256=body["source_sha256"])["document"]
        before = self.source_projection(study, version, doc, full=True)
        out, open_items, lineage = self.source_projection(study, version, after, full=True)
        return delivery.package(study, version, out, lineage, open_items, self._bound()[2], activities=self.sections(study, version, after),
                                before=(before[0], before[2]), note=f"Hypothetical, not a protocol version. {plan['change']}")

    def source_projection(self, study, version, doc, full=False):
        """Recompile a local source-only projection, with no mapping or supplied-value history."""
        rules, forms, tables, recipe, routes = self._bound()
        items, _ = suggest(doc, forms, tables, recipe, routes, study=study, version=version)
        extra, notes = study_items(doc, tables, rules, items)
        out, open_items, lineage = build(doc, with_state(items + extra, []), tables, reviewed=False,
                          log_only=recipe["log_only"], notes=notes)
        return (out, open_items, lineage) if full else out

    def compare_sources(self, study, version, other, other_version):
        if study == other:
            raise HTTPException(400, "Choose distinct studies; use changes for two versions of one study.")
        def project(s,v):
            return self.source_projection(s,v,self.items(s,v)[0])
        return {**draft_compare.compare(project(study,version),project(other,other_version)),
                "studies":[[study,version],[other,other_version]],"decisions_used":0, **LOCAL_AUTHORITY}

    def preview_basis(self, study, version, source_pin):
        rules, _, tables, recipe, routes = self._bound()
        return digest(canonical(["local-preview-inputs/1", study, version, source_pin, rules, tables, recipe, routes]))

    def preview_choices(self, study, version):
        options = draft_whatif.options(self.items(study,version)[0])
        return {**options, "basis_sha256": self.preview_basis(study,version,options["source_sha256"])}

    def planning_preview(self, study, version, body):
        if not isinstance(body,dict) or set(body)!={"source_sha256","basis_sha256","edit"}:
            raise HTTPException(400,"Send the current source and catalogue pins and one edit; no version is created.")
        doc=self.items(study,version)[0]
        basis=self.preview_basis(study,version,digest(canonical(doc)))
        if body["source_sha256"]!=digest(canonical(doc)) or body["basis_sha256"]!=basis:
            raise HTTPException(409,"Source or catalogue changed. Reload the preview choices.")
        plan=draft_whatif.preview(doc,study,version,body["edit"],source_sha256=body["source_sha256"])
        after_doc=plan.pop("document")
        before=self.source_projection(study,version,doc)
        after=self.source_projection(study,version,after_doc)
        rules,_,_,_,_=self._bound()
        diff=draft_changes.output_changes(before,after,rules["teams"])
        receipt=digest(canonical(["local-planning-receipt/1",basis,plan["preview_sha256"],diff]))
        return {**plan,"basis_sha256":basis,"preview_sha256":receipt,"output_changes":diff,"look_again":draft_changes.look_again(before,body["edit"],rules["teams"]),"decisions_carried":0,
                "values_carried":0,"can_export":False, **LOCAL_AUTHORITY}

    def changes(self, study, version, since):
        """Protocol differences, draft output differences and items to look at again. Decisions play no part."""
        rules, _, tables, recipe, _ = self._bound()
        found = {}
        for v in (since, version):
            doc, items, _, notes = self.items(study, v)
            ver, design = _design(doc)
            out, _, _ = build(doc, with_state(items, []), tables, reviewed=False, log_only=recipe["log_only"], notes=notes)
            found[v] = draft_changes.facts(ver, design, _ext, visits(doc)), items, out
        (old, was, before), (new, now, after) = found[since], found[version]
        outputs = draft_changes.output_changes(before, after, rules["teams"])
        return {"since": since, "protocol": draft_changes.compare(old, new),
                "protocol_all": draft_changes.compare(old,new,include_unchanged=True), "outputs": outputs,
                "unchanged_outputs": [k for k in after if k not in {o["output"] for o in outputs}],
                "review_again": draft_changes.review_again(was, now)}

    def passages(self, study, version):
        v = self.view(study, version)
        ver, design = _design(self.items(study, version)[0])
        return draft_ask.passages(draft_changes.facts(ver, design, _ext, visits({"study": {"versions": [ver]}})), v,
                                  {o: f["name"] for o, f in self._bound()[1].items()})

    def ask(self, study, version, question):
        found = self.passages(study, version)
        try:
            model = draft_ask.on_this_device()
        except draft_ask.ModelFailed as exc:
            return {**draft_ask.ask(question, found), "note": str(exc)}
        return draft_ask.ask(question, found, model)

    def impact(self, study, version, kind=None, id_=None):
        v = self.view(study, version)
        rules, forms, tables, _, _ = self._bound()
        live = [i for i in v["items"] if i["state"] != "rejected"]
        if kind is None:
            return {"subjects": draft_changes.subjects(live, v["tables"]["Visits"][1])}
        form_rows = {r["FormOID"]: r for r in tables["forms"][1]}

        def library_rows(chosen):
            down = _downstream(tables, set(chosen) & set(form_rows), form_rows, v["tables"]["Fields"][1])
            down["dmp"] = [r for r in down["dmp"] if r["Selected Because"] != "applies to all forms"]
            return {name: down[key] for name, key in DOWNSTREAM.items()}
        return {"outputs": draft_changes.dependants(kind, id_, live, v["tables"], v["lineage"], rules["teams"], library_rows)}


LOCAL_AUTHORITY = {"persona_authorizes": False, "review_authority": "local_rehearsal", "authenticated_reviewer": False, "clinical_signoff": False}

DOWNSTREAM = {"Form_Templates": "cdash", "EditChecks": "checks", "DMP_Items": "dmp", "ReviewReports": "reports", "SDTM_Variables": "variables"}


def attach(app, catalog, read_json, read_body, store=None):
    desk = DraftDesk(catalog, store)
    # Only the launcher's --ai option sets this. Without it no study text leaves the device.
    client = getattr(catalog, "ai_client", None)
    core = ai_core.Core(desk, client) if client else None

    def check_judge_scope(study, version):
        initial = getattr(catalog, "judge_allowed_studies", None)
        if initial is not None and ((study, version) not in initial or (study, version) in catalog.uploads):
            raise HTTPException(403, "Direct API is limited to the dataset selected at launch. Use local search for uploads.")

    from .value_sheet import attach_sheet
    attach_sheet(app,desk,read_json,read_body)

    from .document_stage import attach_documents
    attach_documents(app,catalog,read_json,read_body,lambda staged,s,v: DraftDesk(staged, MappingStore()).view(s,v))

    @app.post("/api/study-draft/protocol")
    async def open_file(request: Request):
        raw = await read_body(request, MAX_BYTES, "The protocol file")
        try:
            return await run_in_threadpool(open_protocol, catalog, raw, lambda staged,s,v: DraftDesk(staged, MappingStore()).view(s,v))
        except IntakeRefused as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/study-draft/ask")
    def ask_setup():
        if core:
            return core.about()
        try:
            model = draft_ask.on_this_device()
        except draft_ask.ModelFailed as exc:
            return {"model":None, "host":None, "problem":str(exc), "mode":"local", "network_enabled":False}
        return {"model":model.name if model else None, "host":model.host if model else None, "problem":"", "mode":"local", "network_enabled":False}

    @app.post("/api/study-draft/ask")
    async def ask_question(request: Request, study: str, version: str):
        body = await read_json(request)
        if not isinstance(body,dict) or set(body)-{"question","mode"} or body.get("mode","local") not in ("local","search"):
            raise HTTPException(400,"Only local search is available; no model or destination is authorized.")
        try:
            if core and body.get("mode") is None:
                check_judge_scope(study, version)
                return await run_in_threadpool(core.answer, study, version, body.get("question"))
            return await run_in_threadpool(desk.ask, study, version, body.get("question") if isinstance(body, dict) else None)
        except ai_core.CoreFailed as exc:
            raise HTTPException(502, str(exc)) from exc
        except draft_ask.AskRefused as exc:
            raise HTTPException(400, str(exc)) from exc
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft/ai")
    def ai_status(study: str, version: str):
        return {"available": True, "host": core.client.host, **core.status(study, version)} if core else {"available": False}

    @app.post("/api/study-draft/ai")
    async def ai_build(request: Request, study: str, version: str):
        await read_json(request)
        if not core:
            raise HTTPException(409, "The AI core is off. Start the app with --ai.")
        check_judge_scope(study, version)
        try:
            return {"available": True, "host": core.client.host, **await run_in_threadpool(core.start, study, version)}
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    def zipped(content, name):
        return Response(content, media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="%s"' % re.sub(r"[^A-Za-z0-9_.-]", "-", name)})

    @app.get("/api/study-draft/package.zip")
    def study_package(study: str, version: str, scope: str = "draft"):
        if scope not in ("draft", "reviewed"):
            raise HTTPException(400, "scope must be draft or reviewed.")
        try:
            content = desk.package(study, version, reviewed=scope == "reviewed")
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        return zipped(content, f"{study}_V{version}_study-package_{scope}.zip")

    @app.post("/api/study-draft/what-if/package.zip")
    async def planning_package(request: Request, study: str, version: str):
        body = await read_json(request)
        try:
            content = await run_in_threadpool(desk.planning_package, study, version, body)
        except (DraftUnavailable, draft_whatif.WhatIfRefused) as exc:
            raise HTTPException(400, str(exc)) from exc
        return zipped(content, f"HYPOTHETICAL_{study}_V{version}_study-package.zip")

    @app.get("/api/study-draft/trial-design.zip")
    def trial_design_file(study: str, version: str, scope: str="reviewed"):
        if scope not in ("draft","reviewed"):
            raise HTTPException(400,"scope must be draft or reviewed.")
        try:
            v = desk.view(study, version, reviewed=scope=="reviewed")
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        if scope=="reviewed" and not any(i.get("key")=="DESIGN:SDTM" and i["state"]=="approved" for i in v["items"]):
            raise HTTPException(409,"The trial design has not been approved for this exact version.")
        name = re.sub(r"[^A-Za-z0-9_.-]", "-", f"{study}_V{version}_local-rehearsal_{scope}_trial-design.zip")
        return Response(draft_quality.datasets(study, version, v["tables"]), media_type="application/zip",
                        headers={"X-Draft-Scope":scope,"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/study-draft/values")
    def open_values(study: str, version: str):
        try:
            v = desk.view(study, version)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        written = defaultdict(list)
        for r in v["written"]:
            written[r["Check ID"]].append([r[c] for c in draft_design.CASES[1:]])
        shown = ("key", "group", "label", "field", "current", "max", "format", "basis", "value", "entered", "state", "proposal")
        return {"revision": v["value_revision"], "review_token":v["value_review"]["receipt"], "reviewed_values":v["value_review"]["reviewed"], "has_value_events":v["has_value_events"], **LOCAL_AUTHORITY, "values": [{k: g[k] for k in shown} for g in v["gaps"]], "forms": v["designs"], "types": list(draft_values.TYPES),
                "checks": [{"key": draft_values.case_key(c["Check ID"]), "id": c["Check ID"], "logic": c.get("Condition / Logic (Plain English)"),
                            "message": c.get("Query / Message Text"), "basis": draft_values.check_basis(c,scope=v["value_scope"]), "cases": written[c["Check ID"]],
                            "results": draft_values.expected_results(c)}
                           for c in v["uncovered"]]}

    @app.post("/api/study-draft/values")
    async def supply_values(request: Request, study: str, version: str):
        body = await read_json(request, 256 * 1024, "The set of values")
        try:
            v = desk.view(study, version)
            reviewer, entries = draft_values.check_values(body, v["gaps"], v["uncovered"], v["designs"], scope=v["value_scope"])
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        except draft_values.ValueRefused as exc:
            raise HTTPException(400, str(exc)) from exc
        if type(body.get("revision")) is not int or body["revision"] != v["value_revision"]:
            raise HTTPException(409, "Value editor is stale or its revision is missing. Reload before saving.")
        try:
            desk.values.add(study, version, reviewer, entries, expected_revision=body["revision"])
        except draft_values.ValueRefused as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"recorded": len(entries), **LOCAL_AUTHORITY}

    @app.post("/api/study-draft/values/review")
    async def review_values(request: Request, study: str, version: str):
        body = await read_json(request)
        if not isinstance(body,dict):
            raise HTTPException(400,"Supply a value review receipt, reviewer and reason.")
        reviewer, reason = body.get("reviewer"), body.get("reason")
        if not all(isinstance(s,str) and s.strip() and len(s)<=256 and not any(ord(x)<32 for x in s) for s in (reviewer,reason)):
            raise HTTPException(400,"A reviewer and a reason are required for a local rehearsal review.")
        v=desk.view(study,version)
        if not v["has_value_events"] or body.get("token")!=v["value_review"]["receipt"]:
            raise HTTPException(409,"No matching current supplied-value snapshot. Reload before reviewing.")
        try:
            desk.values.add(study, version, reviewer.strip(), [("__VALUE_REVIEW__",reason.strip(),body["token"])],expected_revision=v["value_revision"])
        except draft_values.ValueRefused as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"recorded":1, **LOCAL_AUTHORITY}

    @app.get("/api/study-draft/graph")
    def graph(study: str, version: str, since: str | None = None):
        from .study_graph import study_graph
        try:
            view = desk.view(study, version)
            changes = desk.changes(study, version, since)["protocol"] if since is not None else []
            return study_graph(study, version, view, since=since, changes=changes)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft/lineage")
    def inspect_lineage(study: str, version: str, activity_id: str, scope: str="draft"):
        if scope not in {"draft","reviewed"}: raise HTTPException(400,"Choose draft or reviewed scope.")
        v=desk.view(study,version,reviewed=scope=="reviewed")
        return lineage_graph(study,version,v,activity_id=activity_id,scope=scope)

    @app.get("/api/study-draft/map")
    def lineage_map(study: str, version: str, element: str | None = None):
        try:
            return desk.lineage_map(study, version, element)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft/compare")
    def cross_study_sources(study: str, version: str, other: str, other_version: str):
        return desk.compare_sources(study,version,other,other_version)

    @app.get("/api/study-draft/what-if")
    def preview_choices(study: str, version: str):
        return desk.preview_choices(study,version)

    @app.post("/api/study-draft/what-if")
    async def try_change(request: Request, study: str, version: str):
        body=await read_json(request)
        try:
            return await run_in_threadpool(desk.planning_preview,study,version,body)
        except (DraftUnavailable,draft_whatif.WhatIfRefused) as exc:
            raise HTTPException(400,str(exc)) from exc

    @app.get("/api/study-draft/changes")
    def study_changes(study: str, version: str, since: str):
        try:
            return desk.changes(study, version, since)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft/impact")
    def study_impact(study: str, version: str, kind: str | None = None, id: str | None = None):
        try:
            return desk.impact(study, version, kind, id)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft")
    def study_draft(study: str, version: str):
        try:
            v = desk.view(study, version)
        except DraftUnavailable as exc:
            return {"available": False, "reason": str(exc)}
        limit = v["preview_rows"]
        return {"available": True, "confirmed_document_sha256":catalog.document_receipts.get((study,version)), **LOCAL_AUTHORITY, "items": [{k: x for k, x in i.items() if k != "tables"} for i in v["items"]], "open": v["open"], "quality":v["quality"],
                "unassigned": v["unassigned"],
                "forms": [{"oid": o, "name": f["name"]} for o, f in desk._bound()[1].items()],
                "tables": {k: {"columns": c, "rows": [[r.get(x) for x in c] for r in rows[:limit]], "total": len(rows)}
                           for k, (c, rows) in v["tables"].items()}}

    @app.post("/api/study-draft/decisions")
    async def decide(request: Request, study: str, version: str):
        body = await read_json(request)
        try:
            items = desk.view(study, version)["items"]
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        decisions = check_decisions(body, items, desk._bound()[1])
        for d in decisions:
            d["parts"]={**d["parts"],"selected_dependencies":desk.selected_pin(d["forms"])}
        desk.store.add(study, version, decisions)
        return {"recorded": len(decisions), **LOCAL_AUTHORITY}

    @app.get("/api/study-draft.xlsx")
    def study_draft_workbook(study: str, version: str, scope: str = "draft"):
        if scope not in ("draft", "reviewed"):
            raise HTTPException(400, "scope must be draft or reviewed.")
        reviewed = scope == "reviewed"
        try:
            v = desk.view(study, version, reviewed=reviewed)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        blocking = [o for o in v["open"] if o["Blocks reviewed export"] == "Yes"]
        if reviewed and blocking:
            raise HTTPException(409, f"{len(blocking)} item(s) still need a decision before a reviewed export.")
        name = re.sub(r"[^A-Za-z0-9_.-]", "-", f"{study}_V{version}_local-rehearsal_{scope}.xlsx")
        return Response(workbook(study, version, v["tables"], v["open"], v["lineage"], v["history"], reviewed=reviewed, gaps=v["gaps"], quality=v["quality"], value_review=v["value_review"], trace=lineage_records(study,version,v,scope=scope),document_receipt=catalog.document_receipts.get((study,version))),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}"'})
