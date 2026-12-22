"""Vendor data transfer drafts: which vendor sends which tests, at which visits, and what is missing."""
import re

from .no_bc_diagnostic import tokens

PENDING = "PENDING"
DTA_TABLES = {"1_Study_Selection": "dta_study", "2_DTA_Data_Type": "dta_types", "3_Biomedical_Concepts": "dta_concepts",
              "6_Transfer_Requirements": "dta_requirements", "6a_Transfer_Variables": "dta_variables",
              "6b_Reconciliation": "dta_reconciliation", "6c_Unit_Conversions": "dta_conversions"}
VISIT_MAP = ("DTAID", "ProviderVisitCode", "SponsorVisit", "VisitNumber", "Timepoint", "Visit Type", "Notes")
CARD = ("DTAID", "Vendor data", "What is sent", "How often", "Format", "Visits", "Checks against EDC", "Needs attention")


def _clauses(source):
    return [c.strip() for c in re.split(r";|\s/\s", source or "") if c.strip()]


def route(activities, ext, tables, rules):
    """Activities by transfer template. An external source that no template fits is reported, not forced."""
    templates = []
    for spec in rules["transfers"]:
        hits = [r["DTAID"] for r in tables["dta_types"][1] if re.search(spec["template"], r["Source / Data Type"], re.I)]
        if len(hits) == 1:
            templates.append((hits[0], spec))
    routed, unmatched = {}, []
    for a in activities:
        source = ext(a).get("dataSource") or ""
        clauses = _clauses(source)
        # No BC-to-route witness within a mixed activity; do not distribute its tests.
        if re.search(rules["external_source"], source, re.I) and (
            len(clauses) != 1 or re.search(r"\b(local|site|edc|and|or)\b|[+/&]", source, re.I)
        ):
            unmatched.append((a, source))
            continue
        for clause in clauses:
            hits = {t for t, spec in templates if re.search(spec["source"], clause, re.I)
                    and re.search(spec.get("activity", ""), a["name"], re.I)}
            uncertain = re.search(r"\b(no|not|never|without|except|unless|if|may|either|or)\b", clause, re.I)
            found = next(iter(hits)) if len(hits) == 1 and not uncertain else None
            if found:
                if a not in routed.setdefault(found, []):
                    routed[found].append(a)
            elif re.search(rules["external_source"], clause, re.I):
                unmatched.append((a, clause))
    return routed, unmatched


def _unit(text):
    return re.sub(r"\s", "", str(text or ""))


def _specimen(text):
    return " ".join(str(text or "").casefold().split())


def match_concept(concept, info, template, tables, details=None):
    """Match one protocol test to the template. Name or code must agree, and the specimen must agree.

    ``details`` names the bracketed collection details, such as a tube type, that do not change the specimen.
    """
    def base(text):
        return _specimen(re.sub(rf"\((?:{details})\)", " ", str(text or ""), flags=re.I) if details else text)
    code, unit = info.get("proposedTestCode"), info.get("protocolUnit")
    name = set(tokens(concept["name"]))
    same_test = lambda r: code in {r.get("VendorTestCode"), *re.findall(r'"([^"]+)"', str(r.get("Dataset Specialization")))} or \
        set(tokens(r["ConceptName"])) == name
    known = [r for r in tables["dta_concepts"][1] if same_test(r)]
    here = [r for r in known if r["DTAID"] == template and base(r.get("Specimen")) == base(info.get("specimen"))]
    if len(here) == 1:
        row = here[0]
        if (code and code == row.get("VendorTestCode") and row.get("ConceptID")
                and name and name == set(tokens(row["ConceptName"]))
                and _specimen(info.get("specimen")) == _specimen(row.get("Specimen")) != "" and _unit(unit)
                and _unit(unit) == _unit(row.get("ReportedUnit"))):
            return row, "Reused", []
        # Same registered code, same base specimen and unit: only the protocol's wording is more exact.
        if (code and code == row.get("VendorTestCode") and row.get("ConceptID")
                and _unit(unit) and _unit(unit) == _unit(row.get("ReportedUnit"))):
            return {**row, "Specimen": info["specimen"]}, "Reused with modification", []
        # Same test, specimen and unit under another code: keep the library's code and say so.
        if (code and row.get("VendorTestCode") and row.get("ConceptID") and name and name == set(tokens(row["ConceptName"]))
                and base(info.get("specimen")) and _unit(unit) and _unit(unit) == _unit(row.get("ReportedUnit"))):
            return {**row, "Specimen": info["specimen"]}, "Reused with modification", [
                f"test, specimen and unit agree; the protocol suggests code {code} but the library registers {row['VendorTestCode']}"]
    notes = ["Pending registration: need one template-specific matching test, code, specimen and unit"]
    for r in known:
        if r not in here:
            notes.append(f"{r['ConceptName']} exists for {str(r.get('Specimen')).lower()} in {r['DTAID']}")
    for r in tables["dta_conversions"][1]:
        if not r.get("Linked Concept ID") and f" {_plain(r['Test'])} " in f" {_plain(concept['name'])} ":
            notes.append(f"a unit conversion uses {r['Test Code']}, but a conversion does not register a test")
            break
    row = {"DTAID": template, "ConceptID": PENDING, "ConceptName": concept["name"], "Panel": info.get("panel"),
           "Specimen": info.get("specimen"), "VendorTestCode": PENDING, "ReportedUnit": unit,
           "Dataset Specialization": f'{info.get("targetSdtmDomain") or PENDING}: proposed {code}', "Required": PENDING}
    return row, "New", notes


def _plain(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def _short(items, limit=8):
    items = list(dict.fromkeys(items))
    return ", ".join(items[:limit]) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def _fill(value, study):
    if isinstance(value, str):
        for key, text in study.items():
            if text:
                value = value.replace(f"<{key}>", text)
    return value


def transfer_basis(rows):
    # Ordinal is derived from display order; visit identity, time and scope remain bound.
    return {name: [{k: v for k, v in row.items() if name != "dta_visits" or k != "VisitNumber"}
                   for row in values] for name, values in rows.items()}


def transfers(activities, concepts, ext, seen_at, plan, tables, rules, study):
    """One reviewable item per vendor template, with full rows behind a short plain-language card."""
    routed, unmatched = route(activities, ext, tables, rules)
    items, number = [], {v["USDM Encounter ID"]: n for n, v in enumerate(plan, 1)}
    for template, acts in sorted(routed.items()):
        kind = next(r for r in tables["dta_types"][1] if r["DTAID"] == template)
        rows = {k: [] for k in (*DTA_TABLES.values(), "dta_visits", "dta_card")}
        attention, sent, linked = [], [], set()
        for a in acts:
            coded = [(concepts[b], ext(concepts[b])) for b in a.get("biomedicalConceptIds", []) if ext(concepts[b]).get("proposedTestCode")]
            for concept, info in coded:
                row, cls, notes = match_concept(concept, info, template, tables, rules.get("specimen_details"))
                sent.append(concept["name"])
                linked.add(row["ConceptID"])
                if notes:
                    attention.append(f"{concept['name']}: {'; '.join(notes)}")
                rows["dta_concepts"].append({**row, "Classification": cls, "Rationale": "; ".join(notes) or (
                    "test, specimen and unit agree" if cls == "Reused" else "code and unit agree; test name or specimen detail follows the protocol"),
                                             "Source Activity IDs": a["id"]})
            if not coded:
                sent.append(a["name"])
        if not rows["dta_concepts"]:
            attention.append("The protocol gives no test codes for this data; choose the tests this study needs")
        where = {e: [a["id"] for a in acts if e in seen_at[a["id"]]] for e in number}
        used = [v for v in plan if where[v["USDM Encounter ID"]]]
        rows["dta_visits"] = [dict(zip(VISIT_MAP, (template, PENDING, v["Visit"], number[v["USDM Encounter ID"]], v["Timing (protocol)"],
                              v["Type"], "Activities: " + ", ".join(where[v["USDM Encounter ID"]])))) for v in used]
        for name in ("dta_study", "dta_requirements", "dta_variables", "dta_reconciliation", "dta_types"):
            rows[name] = [{k: _fill(x, study) for k, x in r.items()} for r in tables[name][1] if r["DTAID"] == template]
        rows["dta_conversions"] = [r for r in tables["dta_conversions"][1] if r.get("Linked Concept ID") in linked - {PENDING}]
        blanks = sorted({b for name in ("dta_study", "dta_requirements") for r in rows[name] for x in r.values()
                         for b in re.findall(r"<([^<>]+)>", str(x))} - {"YYYYMMDD"})
        if blanks:
            attention.append("Still to agree with the vendor: " + ", ".join(blanks))
        if kind.get("LibraryLevel") not in ("Global", None):
            attention.append(f"The template is written for {kind['LibraryLevel']} studies; confirm it applies")
        attention.append("The vendor's own visit codes are needed")
        need = {str(r["Attribute"]).lower(): r["Value"] for r in rows["dta_requirements"]}
        rows["dta_card"] = [dict(zip(CARD, (template, kind["Source / Data Type"], _short(sent), need.get("transfer frequency") or kind.get("TypicalFrequency"),
            need.get("format"), _short([v["Visit"] for v in used], 20) or "Event-driven only", " ".join(str(r["Description"]) for r in rows["dta_reconciliation"][:3]),
            " | ".join(attention))))]
        card = rows["dta_card"][0]
        items.append({"key": f"TRANSFER:{template}", "kind": "transfer", "activity": f"Vendor transfer: {kind['Source / Data Type']}",
            "why": "protocol activities with this external data source", "tables": rows,
            "evidence": [{"kind": k, "text": str(card[k]), "source": s} for k, s in (("What is sent", ", ".join(a["id"] for a in acts)),
                ("How often", template), ("Format", template), ("Visits", f"{len(used)} visits"), ("Checks against EDC", f"{len(rows['dta_reconciliation'])} rules in all"))
                if card[k]] + [{"kind": "Needs attention", "text": t, "source": "" } for t in attention],
            "basis": {"activities": [[a["id"], a["name"], ext(a).get("dataSource")] for a in acts], "rows": transfer_basis(rows)}})
    notes = [{"Item": a["id"], "Activity": a["name"], "Issue": f"No transfer template fits the source \"{clause}\"", "Blocks reviewed export": "No"}
             for a, clause in unmatched]
    return items, notes
