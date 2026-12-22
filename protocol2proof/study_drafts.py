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
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook

from . import draft_ask, draft_changes, draft_compare, draft_design, draft_lineage, draft_quality, draft_values, draft_variables, draft_whatif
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
        kind = ("Unscheduled" if "unscheduled" in wording else
                "Repeating" if re.search(r"then every|\bevery \d", wording) else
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


def suggest(doc, forms, tables, recipe, routes, *, study, version):
    """One suggestion per protocol activity, with the exact inputs an approval depends on."""
    ver, design = _design(doc)
    concepts = {b["id"]: b for b in ver.get("biomedicalConcepts", [])}
    decisions, unassigned = diagnostic_activity_report(
        doc, forms, recipe, scope=StudyScope(study, version), routes=routes, include_class=True)
    plan = {v["USDM Encounter ID"]: v for v in visits(doc)}
    seen_at, conditions = defaultdict(set), defaultdict(list)
    for tl in design["scheduleTimelines"]:
        for inst in tl.get("instances", []):
            if inst.get("encounterId"):
                for aid in inst.get("activityIds", []):
                    seen_at[aid].add(inst["encounterId"])
    for c in ver.get("conditions", []):
        for aid in c.get("appliesToIds", []):
            conditions[aid].append(c.get("text"))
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
        domain = next(iter(domains)) if len(domains) == 1 else None
        variables = draft_variables.propose(domain, [(p["name"], "codelist" if p.get("responseCodes") else p.get("datatype"))
                                                      for b in linked for p in b.get("properties", [])]) if "NEW" in proposed else []
        if any(v["variable"] != PENDING for v in variables):
            questions = [p["name"] for b in linked for p in b.get("properties", [])]
            evidence.append({"kind": "Proposed variables", "text": "; ".join(f"{q}: {v['domain']}.{v['variable']}" for q, v in zip(questions, variables)),
                             "source": "approved together with this form"})
        for oid in proposed:
            if oid in forms:
                evidence.append({"kind": "Library form", "text": f"{forms[oid]['name']}: {forms[oid]['description']}",
                                 "source": forms[oid]["evidence"][0]})
        evidence += [{"kind": "Condition", "text": c, "source": "USDM conditions"} for c in conditions[aid]]
        score, basis = _score(d)
        single = len(proposed) == 1 and proposed != ["NEW"]
        strong = single and (d["tier"] in {"NAME", "CITED"} or (d["tier"] == "BC" and score == 1.0))
        # An approval holds only while each of these stays the same.
        basis_parts = {
            "activity": [activity["name"], info],
            "concepts": [_without_ids(b) for b in linked],
            "schedule": [plan[e] for e in sorted(seen_at[aid])],
            "conditions": sorted(filter(None, conditions[aid])),
            "eligibility": criteria if "eligib" in (info.get("category") or "").lower() else [],
            "suggestion": [d["tier"], proposed, d["citation"] and d["citation"]["text"]],
            "variables": variables,
            "library": [[form_rows[o], fields[o]] for o in proposed if o in form_rows],
        }
        parts = {k: digest(canonical(v)) for k, v in basis_parts.items()}
        name = d["citation"]["phrase"] if d["citation"] and proposed == ["NEW"] else (
            linked[0]["name"] if linked else activity["name"])
        items.append({
            "key": aid, "activity": activity["name"], "tier": d["tier"], "why": d["why"], "forms": proposed,
            "classification": "New" if proposed == ["NEW"] else "Reused" if proposed else None,
            "match_score": score, "score_basis": basis, "alternatives": [a for a in d["alternatives"] if a in forms],
            "new_name": (name[:1].upper() + name[1:])[:80], "domain": domain,
            "encounters": sorted(seen_at[aid]), "variables": variables, "evidence": evidence, "bulk_ok": strong,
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
        live = [h for h in past if h["dep_hash"] == item["dep_hash"]]
        row = {**item, "decision": None, "state": "suggested", "changed": []}
        if live:
            row.update(decision=live[-1], state=STATES[live[-1]["action"]])
        elif past:
            row.update(decision=past[-1], state="stale",
                       changed=[k for k, v in item["parts"].items() if past[-1]["parts"].get(k) != v])
        out.append(row)
    return out


# ---- outputs ----------------------------------------------------------------------------

def new_form_oid(key, taken):
    oid = "N" + re.sub(r"\W", "", key.split("-", 1)[-1])
    if oid in taken:
        raise DraftUnavailable(f"Provisional form name {oid} is already used by the library.")
    return oid


def build(doc, items, tables, *, reviewed, log_only=(), notes=(), elsewhere=()):
    """Outputs in the library's own columns. ``reviewed`` keeps approved mappings only."""
    ver, design = _design(doc)
    concepts = {b["id"]: b for b in ver.get("biomedicalConcepts", [])}
    activities = {a["id"]: a for a in design["activities"]}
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
            oid = new_form_oid(it["key"], form_rows) if new else form
            entry = chosen.setdefault(oid, {"new": new, "keys": [], "states": set(), "encounters": set(), "log": None,
                "name": (dec["new_name"] if approved and new else it["new_name"]) if new else form_rows[form]["FormName"],
                "domain": it["domain"] if new else form_rows[form].get("Primary SDTM Domain")})
            entry["keys"].append(it["key"])
            by_activity[it["key"]].add(oid)
            entry["states"].add("Approved" if approved else "Suggested")
            if oid not in log_only:
                entry["encounters"].update(it["encounters"])
            if new and approved:
                entry["log"] = dec["new_log"]
                if dec["new_log"] == "pending":
                    open_items.append({"Item": oid, "Activity": it["activity"], "Blocks reviewed export": "Yes",
                                       "Issue": "New form: decide whether it is a log form"})
            lineage.append({"FormOID": oid, "Activity ID": it["key"], "Activity": it["activity"],
                "Review State": "Approved" if approved else "Suggested", "Classification": "New" if new else "Reused",
                "Match Score": it["match_score"] if form in it["forms"] else None,
                "Rationale": it["why"] if form in it["forms"] else "Chosen by the reviewer",
                "Evidence": " | ".join(f"{e['kind']}: {e['text']}" for e in it["evidence"]),
                "Protocol Source": it["evidence"][0]["source"],
                "Reviewer": dec["reviewer"] if approved else None, "Reason": dec["reason"] if approved else None})

    def tags(entry):
        states = entry["states"]
        return {"Classification": "New" if entry["new"] else "Reused",
                "Review State": next(iter(states)) if len(states) == 1 else "Partly approved",
                "Source Activity IDs": ", ".join(sorted(entry["keys"]))}
    forms, fields, codelists, grid, used = [], [], [], [], set()
    for oid, entry in sorted(chosen.items()):
        extra = tags(entry)
        is_log = {"yes": "Yes", "no": "No"}.get(entry["log"], PENDING) if entry["new"] else form_rows[oid].get("IsLog")
        grid.append({"FormOID": oid, "FormName": entry["name"],
                     **{v["FolderOID"]: "X" for v in plan if v["USDM Encounter ID"] in entry["encounters"]},
                     "LOGS": {"Yes": "X", PENDING: PENDING}.get(is_log), **extra})
        if not entry["new"]:
            forms.append({**form_rows[oid], **extra})
            for r in tables["fields"][1]:
                if r["FormOID"] == oid:
                    fields.append({**r, **extra})
                    used.add(r.get("Codelist/Unit"))
            continue
        forms.append({"FormOID": oid, "FormName": entry["name"], "Primary SDTM Domain": entry["domain"] or PENDING,
                      "LibraryLevel": "Study", "IsLog": is_log, "Description": "Drafted from the protocol concept", **extra})
        kinds = [(p["name"], "codelist" if p.get("responseCodes") else p.get("datatype"))
                 for k in entry["keys"] for b in activities[k].get("biomedicalConceptIds", []) for p in concepts[b].get("properties", [])]
        variables = draft_variables.propose(entry["domain"], kinds)
        forms[-1]["Library Candidate"], forms[-1]["Candidate Reason"] = draft_variables.candidate(entry["name"], entry["domain"], variables, elsewhere)
        props = [p for k in entry["keys"] for b in activities[k].get("biomedicalConceptIds", [])
                 for p in concepts[b].get("properties", [])]
        for n, (p, v) in enumerate(zip(props, variables, strict=True), 1):
            field, codes = f"{oid}{n:02}", p.get("responseCodes") or []
            for order, c in enumerate(codes, 1):
                codelists.append({"CodelistID": field + "_CL", "CodedValue": c["code"]["code"],
                                  "Decode": c["code"].get("decode"), "Order": order})
            fields.append({"FormOID": oid, "FieldOID": field, "Question Text": p["name"], "Short Question Text": p["name"],
                "CDASH Variable": v["cdash"], "Data Type": "codelist" if codes else p.get("datatype"),
                "Codelist/Unit": field + "_CL" if codes else None, "SDTM Target Domain": v["domain"], "SDTM Target Variable": v["variable"],
                "SDTM Test Code": PENDING if v.get("test") else None, "Variable Basis": v["basis"], "LibraryLevel": "Study", **extra,
                "Variable Status": "To supply" if v["variable"] == PENDING else "Approved with the form" if entry["states"] == {"Approved"} else "Suggested"})
        study_level["study_checks"] += draft_variables.form_checks(forms[-1], [f for f in fields if f["FormOID"] == oid])
    library = {o for o, e in chosen.items() if not e["new"]}
    down = _downstream(tables, library, form_rows, fields)
    extra = ("Classification", "Review State", "Source Activity IDs")
    head = lambda name, *more: [*tables[name][0], *(m for m in more if m not in tables[name][0])]
    marks = ("Classification", "Review State", "Source Activity IDs")
    down["checks"] = study_level["study_checks"] + [{**r, "Classification": "Reused"} for r in down["checks"]]
    cases, _ = draft_design.library_cases(r for r in down["checks"] if r.get("Check Category / Type") != "Visit window")
    critical = [{**r, **mark} for e, mark in ends for r in draft_design.critical_data([e], by_activity, chosen)]
    down["dmp"] = [{**r, "ItemID": f"STUDY-CDP-{n:03}"} for n, r in enumerate(critical, 1)] + down["dmp"]
    endpoint_rows = [{**r, **mark} for e, mark in ends for r in draft_design.endpoint_rows([e], by_activity)]
    dta = lambda name, *more: (head(name, *more, "Review State"), study_level[name])
    out = {
        "Forms": (head("forms", "Library Candidate", "Candidate Reason", *extra), forms),
        "Fields": (head("fields", "SDTM Test Code", "Variable Status", "Variable Basis", *extra), fields),
        "Codelists": (head("codelists"), [r for r in tables["codelists"][1] if r["CodelistID"] in used] + codelists),
        "Visits": (list(VISIT_COLUMNS), plan),
        "Form_by_Visit": (["FormOID", "FormName", *(v["FolderOID"] for v in plan), "LOGS", *reversed(extra)], grid),
        "Form_Templates": (head("cdash"), down["cdash"]), "EditChecks": (head("checks", *marks), down["checks"]),
        "TestCases": ([*draft_design.CASES], study_level["cases"] + cases),
        "Endpoints": ([*draft_design.ENDPOINTS, "Review State"], endpoint_rows),
        "DMP_Items": (head("dmp", "Selected Because", "Review State"), down["dmp"]), "ReviewReports": (head("reports"), down["reports"]),
        "SDTM_Datasets": (head("datasets"), down["datasets"]),
        "SDTM_Variables": (head("variables", "Selected Because"), down["variables"]),
        "SDTM_Codelists": (head("sdtm_codelists"), down["sdtm_codelists"]),
        **{k: ([*columns, "Review State"], study_level[k]) for k, columns in draft_design.DESIGN.items()},
        "DTA_Summary": ([*CARD, "Review State"], study_level["dta_card"]), "DTA_Study": dta("dta_study"),
        "DTA_Concepts": dta("dta_concepts", "Classification", "Rationale", "Source Activity IDs"),
        "DTA_Visit_Map": ([*VISIT_MAP, "Review State"], study_level["dta_visits"]),
        "DTA_Requirements": dta("dta_requirements"), "DTA_Variables": dta("dta_variables"),
        "DTA_Reconciliation": dta("dta_reconciliation"), "DTA_Conversions": dta("dta_conversions")}
    return out, open_items, lineage


def _split(text):
    return [t.strip() for t in re.split(r"[;,]", text or "") if t.strip()]


def _downstream(tables, library, form_rows, fields):
    """Select library rows through the links the library declares. Nothing is written or invented here."""
    out = {k: [] for k in ("cdash", "checks", "dmp", "reports", "datasets", "variables", "sdtm_codelists")}
    if not library:
        return out
    names = {form_rows[o]["FormName"] for o in library}
    levels = {"Global"} | {form_rows[o].get("LibraryLevel") for o in library}
    domains = library | {form_rows[o].get("Primary SDTM Domain") for o in library}
    out["cdash"] = [r for r in tables["cdash"][1] if r["Template"] in names]
    out["checks"] = [r for r in tables["checks"][1] if r["CRF Form OID"] in library]
    for r in tables["dmp"][1]:
        primary, cross = r.get("PrimaryDomain"), _split(r.get("CrossDomains"))
        if primary == "ALL":
            why = "applies to all forms"
        elif primary == "Multiple":
            why = "all listed domains are collected" if cross and set(cross) <= domains | {"All"} else None
        else:
            why = f"{primary} is collected" if primary in domains else None
        if why and r.get("LibraryLevel") in levels and set(_split(r.get("Cross Form"))) <= names | {"All forms"}:
            out["dmp"].append({**r, "Selected Because": why})
    # ReportID is the link. It often differs from ItemID and may be blank.
    reports = {r.get("ReportID") for r in out["dmp"]} - {None}
    out["reports"] = [r for r in tables["reports"][1] if r["ReportID"] in reports]
    targets = {(r.get("SDTM Target Domain"), r.get("SDTM Target Variable")) for r in fields if r["FormOID"] in library}
    wanted = {d for d, _ in targets if d}
    out["datasets"] = [r for r in tables["datasets"][1] if r["Dataset"] in wanted]
    for r in tables["variables"][1]:
        origin = str(r.get("Origin / Source / Method / Comment") or "")
        cited = set(re.findall(r"\b([A-Z0-9]{2,8})\.[A-Z0-9]+", origin.split("CRF:", 1)[1])) if "CRF:" in origin else set()
        if r["Domain"] not in wanted:
            continue
        if cited & library:
            why = "collected on " + ", ".join(sorted(cited & library))
        elif (r["Domain"], r["Variable"]) in targets:
            why = "target of a collected field"
        elif not cited and not origin.startswith("Collected"):
            why = "assigned or derived for a collected domain"
        else:
            continue
        out["variables"].append({**r, "Selected Because": why})
    lists = {r.get("Controlled Terminology") for r in out["variables"]}
    out["sdtm_codelists"] = [r for r in tables["sdtm_codelists"][1] if r["CodelistID"] in lists]
    return out


def workbook(study, version, tables, open_items, lineage, history, *, reviewed, gaps=(), quality=(), records=(), what_if=""):
    book = Workbook()
    book.remove(book.active)
    status = ("Reviewed mappings only. Not clinical, sponsor or regulatory approval." if reviewed else
              "Draft. Contains suggestions that no one has approved; see Review State.")
    if what_if:
        status = f"What-if draft, not a protocol version. Change tried: {what_if}"
    _add_sheet(book, "README", ("Item", "Value"), [{"Item": k, "Value": v} for k, v in {
        "Study": study, "Protocol version": version, "Status": status,
        "PENDING": "A person must supply this value. It was not found in the protocol or library.",
        "Values still to supply": str(sum(map(draft_values.waiting, gaps))),
        "Content SHA-256": digest(canonical({k: r for k, (_, r) in tables.items()}))}.items()])
    for name, (columns, rows) in tables.items():
        _add_sheet(book, name, columns, rows)
    _add_sheet(book, "Lineage", ("FormOID", "Activity ID", "Activity", "Classification", "Review State", "Match Score",
               "Rationale", "Evidence", "Protocol Source", "Reviewer", "Reason"), lineage)
    _add_sheet(book, "Lineage_Records", draft_lineage.RECORDS, records)
    _add_sheet(book, "Open_Items", ("Item", "Activity", "Issue", "Blocks reviewed export"), open_items)
    _add_sheet(book, "Automatic_Checks", draft_quality.COLUMNS, quality)
    _add_sheet(book, "Supplied_Values", draft_values.VALUES, draft_values.supplied_rows(gaps))
    _add_sheet(book, "Decisions", ("id", "ts", "version", "key", "action", "forms", "new_name", "new_log", "reviewer",
               "reason", "bulk"), history)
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
            for d in decisions:
                self._db.execute("INSERT INTO mapping_decisions (ts,study,version,key,action,forms,new_name,new_log,reviewer,"
                    "reason,bulk,dep_hash,parts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (ts, study, version, d["key"], d["action"],
                    json.dumps(d["forms"]), d["new_name"], d["new_log"], d["reviewer"], d["reason"], int(d["bulk"]),
                    d["dep_hash"], json.dumps(d["parts"])))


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
        chosen, name, log = [], "", ""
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
        if not reason and (action == "reject" or chosen != sorted(item["forms"])):
            raise HTTPException(400, "Give a reason when you reject or change a suggestion.")
        out.append(dict(key=item["key"], action=action, forms=chosen, new_name=name, new_log=log, reviewer=reviewer,
                        reason=reason, bulk=bulk, dep_hash=item["dep_hash"], parts=item["parts"]))
    if len({d["key"] for d in out}) != len(out):
        raise HTTPException(400, "Each activity can appear once.")
    return out


# ---- local API --------------------------------------------------------------------------

class DraftDesk:
    def __init__(self, catalog, store=None):
        self._catalog, self._store, self._lock = catalog, store, Lock()
        self._library, self._cache, self._values, self._others = None, {}, None, None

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
            items, unassigned = suggest(doc, forms, tables, recipe, routes, study=study, version=version)
            extra, notes = study_items(doc, tables, rules, items)
            self._cache[study, version] = items + extra, unassigned, notes
        return (doc, *self._cache[study, version])

    def view(self, study, version, *, reviewed=False):
        doc, items, unassigned, notes = self.items(study, version)
        rules, _, tables, recipe, _ = self._bound()
        whatifs = self._catalog.whatifs
        history = draft_whatif.visible(self.store.history(study), study, version, whatifs)
        rows = with_state(items, history)
        out, open_items, lineage = build(doc, rows, tables, reviewed=reviewed, log_only=recipe["log_only"], notes=notes, elsewhere=self.elsewhere(study))
        supplied = draft_whatif.visible(self.values.history(study), study, version, whatifs)
        out, designs = draft_values.design_forms(out, supplied)
        gaps = draft_values.status(draft_values.gaps(out), supplied)
        out = draft_values.apply(out, gaps)
        columns, cases = out["TestCases"]
        have = {r["Check ID"] for r in cases}
        uncovered = [r for r in out["EditChecks"][1] if r["Check ID"] not in have]
        out = draft_variables.metadata(out, tables)
        written, done = draft_values.written_cases(uncovered, supplied)
        out["TestCases"] = columns, [*cases, *written]
        note = lambda item, activity, issue: open_items.append({"Item": item, "Activity": activity, "Issue": issue, "Blocks reviewed export": "No"})
        waiting = defaultdict(int)
        for g in gaps:
            waiting[g["group"]] += draft_values.waiting(g)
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
        return dict(quality=quality, items=rows, tables=out, open=open_items, lineage=lineage, history=history, unassigned=unassigned,
                    preview_rows=rules["preview_rows"], personas=rules["personas"], gaps=gaps, designs=designs, uncovered=uncovered, written=written)

    def elsewhere(self, study):
        """New forms other supplied studies need. What-if and opened files are left out."""
        if self._others is None:
            found = []
            for s, v in self._catalog._members:
                if (s, v) not in self._catalog.uploads:
                    found += [(s, i["new_name"]) for i in self.items(s, v)[1] if i["forms"] == ["NEW"]]
            self._others = found
        return [x for x in self._others if x[0] != study]

    def before(self, study, version):
        """The version to compare with: a what-if's base, or the real version before this one."""
        if draft_whatif.is_whatif(version):
            return draft_whatif.base_of(version)
        real = next(([v for v in s["versions"] if not draft_whatif.is_whatif(v)] for s in self._catalog.list()["studies"] if s["id"] == study), [])
        at = real.index(version) if version in real else 0
        return real[at - 1] if at else None

    def _plain(self, study, version):
        """Outputs before any decision, for comparing versions."""
        rules, _, tables, recipe, _ = self._bound()
        doc, items, _, notes = self.items(study, version)
        out, _, _ = build(doc, with_state(items, []), tables, reviewed=False, log_only=recipe["log_only"], notes=notes, elsewhere=self.elsewhere(study))
        return draft_variables.metadata(out, tables)

    def _sections(self, study, version):
        activities = _design(self.items(study, version)[0])[1]["activities"]
        return {a["id"]: a["name"] for a in activities}, {a["id"]: _ext(a).get("m11Section") for a in activities}

    def lineage(self, study, version, id_=None):
        v = self.view(study, version)
        nodes, down = draft_lineage.build({**v, "items": [i for i in v["items"] if i["state"] != "rejected"]}, *self._sections(study, version))
        if id_ is None:
            return {"elements": [{"id": n["id"], "kind": n["kind"], "label": n["label"][:140]} for n in nodes.values()]}
        return draft_lineage.focus(nodes, down, id_)

    def records(self, study, version, view):
        since = self.before(study, version)
        return draft_lineage.records(view, *self._sections(study, version), before=self._plain(study, since) if since else None)

    def compare(self, study, version, other, other_version):
        if study == other:
            raise HTTPException(400, "Choose a different study. Use the changes view for versions of one study.")
        return draft_compare.compare(self.view(study, version)["tables"], self.view(other, other_version)["tables"])

    def changes(self, study, version, since):
        """Protocol differences, draft output differences and items to look at again. Decisions play no part."""
        rules, _, tables, recipe, _ = self._bound()
        found = {}
        for v in (since, version):
            doc, items, _, notes = self.items(study, v)
            ver, design = _design(doc)
            out, _, _ = build(doc, with_state(items, []), tables, reviewed=False, log_only=recipe["log_only"], notes=notes, elsewhere=self.elsewhere(study))
            out = draft_variables.metadata(out, tables)
            found[v] = draft_changes.facts(ver, design, _ext, visits(doc)), items, out
        (old, was, before), (new, now, after) = found[since], found[version]
        outputs = draft_changes.output_changes(before, after, rules["teams"])
        return {"since": since, "protocol": draft_changes.compare(old, new), "outputs": outputs,
                "unchanged_outputs": [k for k in after if k not in {o["output"] for o in outputs}],
                "review_again": draft_changes.review_again(was, now)}

    def ask(self, study, version, question):
        v = self.view(study, version)
        ver, design = _design(self.items(study, version)[0])
        found = draft_ask.passages(draft_changes.facts(ver, design, _ext, visits({"study": {"versions": [ver]}})), v,
                                   {o: f["name"] for o, f in self._bound()[1].items()})
        try:
            model, note = draft_ask.configured(), ""
        except draft_ask.ModelFailed as exc:
            model, note = None, str(exc)
        out = draft_ask.ask(question, found, model)
        return {**out, "note": " ".join(filter(None, (note, out["note"])))}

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


DOWNSTREAM = {"Form_Templates": "cdash", "EditChecks": "checks", "DMP_Items": "dmp", "ReviewReports": "reports", "SDTM_Variables": "variables"}


def attach(app, catalog, read_json, read_body, store=None):
    desk = DraftDesk(catalog, store)

    @app.post("/api/study-draft/protocol")
    async def open_file(request: Request):
        raw = await read_body(request, MAX_BYTES, "The protocol file")
        try:
            return await run_in_threadpool(open_protocol, catalog, raw, desk.view)
        except IntakeRefused as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/study-draft/ask")
    def ask_setup():
        """Which model would see a question. The key is never returned."""
        try:
            model = draft_ask.configured()
        except draft_ask.ModelFailed as exc:
            return {"model": None, "host": None, "problem": str(exc)}
        return {"model": model and model.name, "host": model and model.host, "problem": ""}

    @app.post("/api/study-draft/ask")
    async def ask_question(request: Request, study: str, version: str):
        body = await read_json(request)
        try:
            return await run_in_threadpool(desk.ask, study, version, body.get("question") if isinstance(body, dict) else None)
        except draft_ask.AskRefused as exc:
            raise HTTPException(400, str(exc)) from exc
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft/trial-design.zip")
    def trial_design_file(study: str, version: str):
        try:
            v = desk.view(study, version)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        name = re.sub(r"[^A-Za-z0-9_.-]", "-", f"{study}_V{version}_trial-design.zip")
        return Response(draft_quality.datasets(study, version, v["tables"]), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/study-draft/values")
    def open_values(study: str, version: str):
        try:
            v = desk.view(study, version)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        written = defaultdict(list)
        for r in v["written"]:
            written[r["Check ID"]].append([r[c] for c in draft_design.CASES[1:]])
        shown = ("optional", "key", "group", "label", "field", "current", "max", "format", "basis", "value", "entered", "state")
        return {"values": [{k: g[k] for k in shown} for g in v["gaps"]], "forms": v["designs"], "types": list(draft_values.TYPES),
                "checks": [{"key": draft_values.case_key(c["Check ID"]), "id": c["Check ID"], "logic": c.get("Condition / Logic (Plain English)"),
                            "message": c.get("Query / Message Text"), "basis": draft_values.check_basis(c), "cases": written[c["Check ID"]],
                            "results": draft_values.expected_results(c)}
                           for c in v["uncovered"]]}

    @app.post("/api/study-draft/values")
    async def supply_values(request: Request, study: str, version: str):
        body = await read_json(request, 256 * 1024, "The set of values")
        try:
            v = desk.view(study, version)
            reviewer, entries = draft_values.check_values(body, v["gaps"], v["uncovered"], v["designs"])
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        except draft_values.ValueRefused as exc:
            raise HTTPException(400, str(exc)) from exc
        desk.values.add(study, version, reviewer, entries)
        return {"recorded": len(entries)}

    @app.post("/api/study-draft/what-if")
    async def try_change(request: Request, study: str, version: str):
        body = await read_json(request)
        try:
            return await run_in_threadpool(draft_whatif.create, catalog, study, version, body, desk.view)
        except (draft_whatif.WhatIfRefused, DraftUnavailable) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/study-draft/what-if")
    def close_change(request: Request, study: str, version: str):
        if request.headers.get("origin") and urlsplit(request.headers["origin"]).netloc != request.headers.get("host"):
            raise HTTPException(403, "Cross-origin request not allowed.")
        with catalog.upload_lock:
            draft_whatif.remove(catalog, study, version)
            desk._cache.pop((study, version), None)
        return {"closed": version}

    @app.get("/api/study-draft/lineage")
    def study_lineage(study: str, version: str, id: str | None = None):
        try:
            return desk.lineage(study, version, id)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/study-draft/compare")
    def study_compare(study: str, version: str, other: str, other_version: str):
        try:
            return desk.compare(study, version, other, other_version)
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc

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
        return {"available": True, "clinical_signoff": False, "items": [{k: x for k, x in i.items() if k != "tables"} for i in v["items"]], "open": v["open"], "quality": v["quality"], "personas": v["personas"],
                "values_open": sum(map(draft_values.waiting, v["gaps"])), "since": desk.before(study, version),
                "what_if": catalog.whatifs.get((study, version), {}).get("change"),
                "unassigned": v["unassigned"],
                "forms": [{"oid": o, "name": f["name"]} for o, f in desk._bound()[1].items()],
                "tables": {k: {"columns": c, "rows": [[r.get(x) for x in c] for r in rows[:limit]], "total": len(rows)}
                           for k, (c, rows) in v["tables"].items()}}

    @app.post("/api/study-draft/decisions")
    async def decide(request: Request, study: str, version: str):
        body = await read_json(request)
        try:
            items = desk.items(study, version)[1]
        except DraftUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        decisions = check_decisions(body, items, desk._bound()[1])
        desk.store.add(study, version, decisions)
        return {"recorded": len(decisions)}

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
        name = re.sub(r"[^A-Za-z0-9_.-]", "-", f"{study}_V{version}_{scope}.xlsx")
        return Response(workbook(study, version, v["tables"], v["open"], v["lineage"], v["history"], reviewed=reviewed, gaps=v["gaps"], quality=v["quality"],
                                 records=desk.records(study, version, v), what_if=catalog.whatifs.get((study, version), {}).get("change", "")),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}"'})
