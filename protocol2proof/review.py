"""Independent review of synthetic protocol-design drafts; no clinical sign-off."""
from .field_visit_rule import field_visit_rule, rule_citation
from collections import defaultdict
from hashlib import sha256
import json
import math
import re


COLLECTION = frozenset({"ecrf", "cdash", "collation"})
ROUTES = {"edc": COLLECTION, "vendor": {"dta"}, "both": COLLECTION | {"dta"}}
FAMILIES = COLLECTION | {"dta", "edit_checks", "dmp", "reports", "sdtm"}


SEMANTIC_FIELDS = ("activity_id", "concept_id", "encounter_id", "visit_label", "target_day",
                   "window_before", "window_after", "unit", "condition", "specimen",
                   "domain", "test_code", "source", "route", "concept")


def _ids(row):
    refs = row.get("obligation_ids")
    return refs if isinstance(refs, list) and all(isinstance(x, str) and x for x in refs) else []


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


def _warning_scopes(ledger):
    if not ledger.get("warnings"):
        return
    evidence = defaultdict(set)
    for ob in ledger.get("obligations", []):
        for path in ob.get("evidence") or []:
            evidence[path].add(ob.get("id"))
    for note in ledger.get("warnings", []):
        # Ingest prefixes each integrity warning with the exact input JSON pointer.
        # Unknown scopes are blocking for all, not silently attributed to no one.
        path = str(note).partition(": ")[0]
        yield str(note), evidence.get(path, set())


CATALOG_FIELDS = {"library_id":"collection", "vendor_test_id":"vendor_tests",
                  "mapping_id":"sdtm", "item_id":"dmp", "report_id":"reports"}


def _text(value):
    return value.strip().casefold() if isinstance(value, str) else ""


def _finite_number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


VISIT_RESTRICTIONS = ("activity_id","concept_id","encounter_id","visit_label","condition","target_day")


def _scope_matches(record, source, fields=VISIT_RESTRICTIONS):
    """Compare original catalogue constraints to ledger facts, not generated row labels."""
    from .provenance import scope_matches
    from .scope_schema import supported_scope_keys
    if not record or not source or not supported_scope_keys(record) or not scope_matches(source, record):
        return False
    return all(record.get(k) is None or
               (type(source.get(k)) is type(record[k]) and source.get(k)==record[k])
               for k in fields)


def _assertion_supported(family, row, source, item):
    if not _scope_matches(item, source) or not _text(item.get("concept")) or _text(item["concept"]) != _text(source.get("concept")):
        return False
    evidence = item.get("evidence")
    if (not isinstance(evidence, list) or not evidence or
            any(not _text(e) or e not in (row.get("evidence") or []) for e in evidence)):
        return False
    for k in ("domain","specimen","source","test_code","unit","condition"):
        if item.get(k) is not None and item[k] != source.get(k):
            return False
    if family == "dmp":
        a,b = row.get("threshold"), item.get("threshold")
        return (_finite_number(a) and _finite_number(b) and a == b and
                bool(_text(item.get("unit"))) and row.get("threshold_unit")==item["unit"]==row.get("unit"))
    domain, variable = item.get("domain"), item.get("variable")
    from .target_conditions import target_applies
    return (target_applies(item,source) and row.get("target_where")==item.get("where")
            and item.get("approved") is True and isinstance(domain,str) and re.fullmatch(r"[A-Z]{2}", domain)
            and isinstance(variable,str) and re.fullmatch(r"[A-Z][A-Z0-9]{0,7}", variable)
            and (variable.startswith(domain) or variable in {"DOMAIN","STUDYID","USUBJID"})
            and row.get("sdtm_target") == f"{domain}.{variable}"
            and all(_text(item.get(k)) and row.get(k) == item[k] for k in ("origin","method")))


ASSERTIONS = {"dmp":("threshold","item_id"), "sdtm":("sdtm_target","mapping_id")}


def _typed_dmp_bindings(ledger, obligations, artifacts, library, issue):
    """Replay a typed per-obligation decision from original inputs, not row labels."""
    items = defaultdict(list)
    for item in (library or {}).get("dmp", []):
        items[item.get("id")].append(item)
    bound = {}
    for row in artifacts.get("dmp", []):
        item_id = row.get("item_id")
        matches = items.get(item_id, [])
        if not item_id or not any("applicability_links" in item for item in matches):
            continue
        oids = _ids(row)
        oid = oids[0] if len(oids)==1 else None
        ob = obligations.get(oid)
        item = matches[0] if len(matches)==1 else {}
        link = None
        if item.get("applicability_links") and ob:
            from .dmp_scope import resolve_link, threshold_context
            link = resolve_link(item, ob, ledger.get("study_id"), ledger.get("version"))
        valid = bool(link and _scope_matches(item, ob, VISIT_RESTRICTIONS+("domain","specimen","source","test_code","unit"))
                     and row.get("applicability_basis")==link["basis"]
                     and row.get("applicability_evidence")==link["evidence"]
                     and set(link["evidence"]).issubset(row.get("evidence") or [])
                     and set(item["evidence"]).issubset(row.get("evidence") or []))
        if valid:
            if row.get("report_id") != item.get("report_id"):
                valid = False
            elif not item.get("report_id"):
                status = "not_required" if link.get("null_report_reason") == "not_required" else "unspecified"
                valid = row.get("report_link_status") == status
        if valid and row.get("threshold") is not None:
            ctx=threshold_context(item)
            valid=ctx is not None and row.get("threshold_context")==ctx
        elif valid and row.get("threshold_context") is not None:
            valid=False
        if valid:
            bound[item_id,oid] = {**item,"concept":link["concept"],
                                  "evidence":list(dict.fromkeys(item["evidence"]+link["evidence"]))}
        else:
            bound[item_id,oid] = {}
            issue("UNSUPPORTED_DMP_APPLICABILITY","dmp",row.get("id"),oid)
    return bound


def _check_assertions(obligations, artifacts, library, issue, typed):
    for family, (field, reference) in ASSERTIONS.items():
        by_id = defaultdict(list)
        for record in (library or {}).get(family, []):
            by_id[record.get("id")].append(record)
        for row in artifacts.get(family, []):
            if row.get(field) is None:
                continue  # a labelled draft with no claim cannot invent a value
            links = _ids(row)
            oid = links[0] if len(links)==1 else None
            ref = row.get(reference)
            matches = by_id.get(ref, [])
            record = matches[0] if len(matches)==1 else {}
            if family=="dmp":
                record = typed.get((ref,oid),record)
            if not ref or not record or not _assertion_supported(family, row, obligations.get(oid), record):
                issue("UNSUPPORTED_CATALOG_ASSERTION",family,row.get("id"),oid,field=field)


def _check_link_scopes(obligations, artifacts, library, issue, typed):
    if library is None:
        return
    indexes = {}
    for name in ("dmp","reports","vendor_tests"):
        by_id = defaultdict(list)
        for rec in library.get(name, []):
            by_id[rec.get("id")].append(rec)
        indexes[name] = by_id

    def original(name, key):
        matches = indexes[name].get(key, [])
        return matches[0] if key and len(matches)==1 and matches[0].get("evidence") else {}

    valid_report_links = set()
    for family in ("dta","dmp","reports"):
        for row in artifacts.get(family, []):
            if family=="dmp" and row.get("report_link_status")!="matched":
                continue
            if family=="dta" and not (row.get("vendor_code") or row.get("vendor_test_id")):
                continue
            for oid in _ids(row):
                ob=obligations.get(oid)
                if family=="dta":
                    valid=_scope_matches(original("vendor_tests",row.get("vendor_test_id")),ob)
                else:
                    report=original("reports",row.get("report_id"))
                    fields=VISIT_RESTRICTIONS + ("specimen","unit","test_code","source","domain")
                    valid=_scope_matches(report,ob,fields)
                    if valid and report.get("concept"):
                        valid=_text(report["concept"])==_text(ob.get("concept"))
                    if family=="dmp":
                        item=typed.get((row.get("item_id"),oid),original("dmp",row.get("item_id")))
                        valid=(valid and _scope_matches(item,ob,fields)
                               and item.get("report_id")==row.get("report_id")
                               and _text(item.get("concept"))==_text(ob.get("concept"))
                               and set(item["evidence"]).issubset(row.get("evidence") or []))
                    if family == "dmp" and valid:
                        valid_report_links.add((row["report_id"],oid))
                    if family == "reports" and valid:
                        valid=((row["report_id"],oid) in valid_report_links and
                               set(report["evidence"]).issubset(row.get("evidence") or []))
                if not valid:
                    issue("CATALOG_LINK_OUT_OF_SCOPE",family,row.get("id"),oid)


def _check_study_scopes(ledger, artifacts, library, issue):
    """Independently look up each claimed original record. Do not trust compiler filtering."""
    if not library: return
    from .scope_schema import study_scope_matches
    families=(("dmp","item_id","dmp"),("reports","report_id","reports"),
              ("sdtm","mapping_id","sdtm"),("dta","vendor_test_id","vendor_tests"))
    for family, key, namespace in families:
        registry=defaultdict(list)
        for original in library.get(namespace,[]):
            if isinstance(original,dict) and original.get("id"):
                registry[original["id"]].append(original)
        for row in artifacts.get(family,[]):
            source_id=row.get(key)
            if not source_id: continue
            originals=registry[source_id]
            if len(originals)!=1 or not study_scope_matches(originals[0],ledger):
                for oid in _ids(row): issue("CATALOG_STUDY_OUT_OF_SCOPE",family,row.get("id"),oid,field=key)


def _projection_checks(ledger, artifacts, library, issue):
    from .provenance import scope_matches
    from .scope_schema import study_scope_matches
    obs={o["id"]:o for o in ledger.get("obligations",[]) if o.get("id")}
    grouped = defaultdict(list)
    maps = defaultdict(set)
    collated = defaultdict(set)
    catalog = defaultdict(list)
    vendors = defaultdict(list)
    if library is not None:
        for item in library.get("vendor_tests", []):
            vendors[item.get("id")].append(item)
        for item in library.get("collection", []):
            catalog[item.get("id")].append(item)
    for family in ("ecrf","cdash","edit_checks","dta","sdtm","collation"):
        for r in artifacts.get(family, []):
            refs = _ids(r)
            for oid in refs:
                grouped[oid,family].append(r)
            if family=="dta" and library is not None and (r.get("vendor_code") or r.get("vendor_test_id")):
                matches = vendors.get(r.get("vendor_test_id"), [])
                if (len(matches)!=1 or not r.get("vendor_test_id") or not matches[0].get("evidence")
                    or matches[0].get("vendor_code")!=r.get("vendor_code")
                    or not set(matches[0].get("evidence") or []).issubset(r.get("evidence") or [])):
                    issue("CATALOG_PROJECTION_MISMATCH",family,r.get("id"),refs[0] if len(refs)==1 else None)
            if family not in ("ecrf","cdash","collation"):
                continue
            if family=="collation":
                collated[r.get("form_oid")].update(r.get("field_oids", []))
                continue
            if len(refs) != 1:
                issue("INVALID_PROJECTION_ARITY", family, r.get("id"))
                continue
            oid = refs[0]
            expected_id = family + "-" + _digest([ledger.get("study_id"), oid])[:20]
            if r.get("id") != expected_id:
                issue("UNEXPECTED_PROJECTION_ID",family,r.get("id"),oid)
            if family=="ecrf" and r.get("form_oid") and r.get("field_oid"):
                maps[r["form_oid"]].add(r["field_oid"])
            if library is not None and r.get("library_id"):
                candidates = catalog.get(r["library_id"], [])
                if len(candidates)==1 and (not scope_matches(obs.get(oid,{}),candidates[0])
                        or not study_scope_matches(candidates[0],ledger)):
                    issue("CATALOG_SCOPE_MISMATCH",family,r.get("id"),oid)
                fields = ("question","form_oid","field_oid","cdash_variable","sdtm_target")
                expected=set(candidates[0].get("evidence") or []) if len(candidates)==1 else set()
                if len(candidates)==1 and field_visit_rule(candidates[0]) and rule_citation(candidates[0]):
                    expected.add(rule_citation(candidates[0]))
                if len(candidates)!=1 or any(r.get(k)!=candidates[0].get(k) for k in fields) or not expected.issubset(r.get("evidence") or []):
                    issue("CATALOG_PROJECTION_MISMATCH",family,r.get("id"),oid)
    for (oid,family), rows in grouped.items():
        if len(rows)!=1 and family!="collation":
            issue("EXTRA_PROJECTION",family,None,oid)
        if family=="ecrf" and len(rows)==1:
            partners = grouped.get((oid,"cdash"), [])
            if len(partners)==1 and any(rows[0].get(k)!=partners[0].get(k) for k in
                    ("question","field_oid","form_oid","library_id","classification","evidence")):
                issue("INCONSISTENT_COLLECTION_MAPPING","ecrf",rows[0]["id"],oid)
                issue("INCONSISTENT_COLLECTION_MAPPING","cdash",partners[0]["id"],oid)
    for form in maps.keys() | collated.keys():
        if maps[form]!=collated[form]:
            issue("COLLATION_FIELD_MISMATCH","collation",None,form_oid=form)


def _pointer_exists(document, pointer):
    """Resolve an RFC 6901 string against this document only; no I/O or URI resolution."""
    node = document
    for token in pointer[1:].split("/"):
        if re.search(r"~(?![01])", token):
            return False
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and token in node:
            node = node[token]
        elif isinstance(node, list) and re.fullmatch(r"0|[1-9][0-9]*", token):
            if len(token) > len(str(len(node))) or int(token) >= len(node):
                return False
            node = node[int(token)]
        else:
            return False
    return True


def _check_citations(obligations, artifacts, library, source_payload, issue, typed, ledger):
    """Validate provenance edges, not that a cited passage clinically entails a claim.

    Authority: the pinned input ledger (with raw JSON if supplied) and exact catalogue
    records. Derived rows may inherit citations only along their projection edges.
    Never open a file or URL named by a citation.
    """
    def strings(values):
        return {v for v in values if isinstance(v, str) and v} if isinstance(values,list) else set()
    sources = {oid:strings(ob.get("evidence")) for oid,ob in obligations.items()}
    # Retrieval can additionally cite typed source metadata. It is support for
    # this obligation, not permission to cite arbitrary descendant JSON fields.
    typed_source = {}
    for oid,ob in obligations.items():
        refs=set()
        for key,component in (("concept_properties","properties"),("concept_synonyms","synonyms")):
            for item in ob.get(key) or []:
                if isinstance(item,dict):
                    for ref in strings(item.get("evidence")):
                        if ref.startswith("/"):
                            anchor, slash, index = ref.rpartition("/"+component+"/")
                            if not slash or anchor not in sources[oid] or not re.fullmatch(r"0|[1-9][0-9]*",index):
                                continue
                        refs.add(ref)
        typed_source[oid]=refs
    if source_payload is not None:
        valid_paths = {}
        for oid in sources:
            refs = sources[oid] | typed_source[oid]
            for ref in refs:
                if ref.startswith("/"):
                    if ref not in valid_paths:
                        valid_paths[ref] = _pointer_exists(source_payload,ref)
                    if not valid_paths[ref]:
                        issue("DANGLING_PROTOCOL_POINTER",oid=oid,pointer=ref)
    tables = {}
    from .scope_schema import study_scope_matches
    forms = defaultdict(set)
    form_records = defaultdict(list)
    for table in set(CATALOG_FIELDS.values()):
        index = defaultdict(set)
        for rec in (library or {}).get(table, []):
            if table=="collection" and not study_scope_matches(rec,ledger):
                continue
            refs = strings(rec.get("evidence"))
            if table=="collection" and refs:
                if field_visit_rule(rec) and rule_citation(rec):
                    refs.add(rule_citation(rec))
            if rec.get("id"):
                index[rec["id"]].update(refs)
            if table=="collection" and rec.get("form_oid"):
                forms[rec["form_oid"]].update(refs)
                # This importer metadata binds a real header-derived cell to one
                # field row. Do not infer cell coordinates from a same-form prefix.
                metadata = rec.get("field_metadata_evidence") or {}
                cell = metadata.get("data_type_raw") if isinstance(metadata,dict) else None
                cell = cell if rec.get("data_type_raw") and isinstance(cell,str) else None
                form_records[rec["form_oid"]].append((refs,cell,rec))
        tables[table] = index

    def linked(table, key):
        return tables[table].get(key, set()) if isinstance(key,str) else set()
    def collection(row):
        refs = linked("collection",row.get("library_id"))
        return refs | forms.get(row.get("form_oid"),set()) if row.get("proposal_only") else refs
    by_form = defaultdict(set)
    by_cdash = {}
    by_report = defaultdict(set)
    for row in artifacts.get("ecrf", []):
        by_form[row.get("form_oid")].update(collection(row))
    for row in artifacts.get("cdash", []):
        by_cdash[row.get("id")] = collection(row)
    def dmp_witnesses(row):
        refs = linked("dmp",row.get("item_id"))
        return refs.union(*(strings(typed.get((row.get("item_id"),oid),{}).get("evidence")) for oid in _ids(row)))
    for row in artifacts.get("dmp", []):
        if row.get("report_link_status")=="matched":
            by_report[row.get("report_id")].update(dmp_witnesses(row))

    def check(refs, allowed, family, rid, field):
        for ref in sorted(strings(refs) - allowed):
            code = ("CITATION_AUTHORITY_UNAVAILABLE" if library is None and not ref.startswith("/")
                    else "UNSUPPORTED_CITATION")
            issue(code,family,rid,pointer=ref,field=field)
    for family in sorted(FAMILIES):
        for row in artifacts.get(family, []):
            rid=row.get("id")
            local = set().union(*(sources.get(oid,set()) for oid in _ids(row)))
            semantic = set().union(*(typed_source.get(oid,set()) for oid in _ids(row)))
            catalogue = set()
            if family in COLLECTION - {"collation"}:
                catalogue = collection(row)
                for hint in row.get("candidate_forms") or []:
                    claimed=strings(hint.get("evidence"))
                    from .provenance import scope_matches
                    matches=False; conflicted=False
                    for base,cell,record in form_records.get(hint.get("form_oid"),[]):
                        if base and (claimed <= base or
                                (cell and base <= claimed and claimed <= base | {cell})):
                            if all(scope_matches(obligations.get(oid,{}),record) for oid in _ids(row)):
                                matches=True
                                break
                            conflicted=True
                    if not matches and conflicted:
                        issue("CATALOG_SCOPE_MISMATCH",family,rid)
                    if not matches:
                        check(hint.get("evidence"),set(),family,rid,"candidate_forms.evidence")
                    check(hint.get("query_evidence"), local | semantic,family,rid,"candidate_forms.query_evidence")
                    check(hint.get("query_support"), semantic,family,rid,"candidate_forms.query_support")
                    if "property_witnesses" in hint or str(hint.get("rank_basis","")).startswith("unique collection of "):
                        from .semantic_forms import valid_witnesses
                        obs=[obligations.get(oid,{}) for oid in _ids(row)]
                        if len(obs)!=1 or not valid_witnesses(hint,obs[0],form_records):
                            issue("INVALID_TYPED_FORM_WITNESS",family,rid)

                if row.get("proposal_only"):
                    local = local | semantic
            elif family=="dta":
                catalogue=linked("vendor_tests",row.get("vendor_test_id"))
            elif family=="dmp":
                catalogue=dmp_witnesses(row)
            elif family=="collation":
                local = local | semantic
                catalogue=by_form.get(row.get("form_oid"),set())
            elif family=="reports":
                catalogue=linked("reports",row.get("report_id")) | by_report.get(row.get("report_id"),set())
            elif family=="sdtm":
                local = local | semantic
                catalogue=linked("sdtm",row.get("mapping_id")).union(*(by_cdash.get(x,set()) for x in row.get("source_row_ids") or []))
            check(row.get("evidence"),local | catalogue,family,rid,"evidence")


def verify(ledger: dict, artifacts: dict, library: dict | None = None, *, source_payload=None) -> dict:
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
    timing_counts = None
    if source_payload is not None:
        from .timing_witness import raw_index,compare
        timing_index=raw_index(source_payload)
        timing_counts={"verified":0,"partial":0,"not_evaluated":0}
        from .provenance import owner_issues, value_issues
        cache={}
        for oid,ob in obligations.items():
            status,ref,errors=compare(timing_index,ob)
            timing_counts[status]=timing_counts.get(status,0)+1
            for field in errors:
                issue("SOURCE_VALUE_MISMATCH",oid=oid,pointer=ref,field=field)
            for ref,field in value_issues(ob,source_payload):
                issue("SOURCE_VALUE_MISMATCH",oid=oid,pointer=ref,field=field)
            for ref in owner_issues(ob,source_payload,ledger.get("source_coordinates",{}),cache):
                issue("SOURCE_OWNER_MISMATCH",oid=oid,pointer=ref)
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
                if not set(ob.get("evidence") or []).issubset(set(row.get("evidence") or [])):
                    issue("SOURCE_EVIDENCE_NOT_CITED", family, rid, oid)
                if len(refs) == 1:
                    for field in SEMANTIC_FIELDS:
                        if family == "dmp" and field == "unit" and row.get("threshold") is None and row.get(field) is None:
                            continue  # an unresolved limit is not a claim about the unit
                        if field in row and field in ob and row[field] != ob[field]:
                            issue("SEMANTIC_MISMATCH", family, rid, oid, field=field)
                    if family == "edit_checks" and row.get("kind") == "visit_window":
                        day, left, right = (ob.get(f) for f in ("target_day", "window_before", "window_after"))
                        bounded = all(type(n) is int for n in (day, left, right)) and min(left, right) >= 0
                        bounds = (day-left, day+right) if bounded else (None, None)
                        if (row.get("lower_day"), row.get("upper_day")) != bounds:
                            issue("SEMANTIC_MISMATCH", family, rid, oid, field="inclusive_day_bounds")
                if family == "collation" and "visits" in row:
                    _verify_slot(ob, row, issue)
    _check_study_scopes(ledger, artifacts, library, issue)
    typed = _typed_dmp_bindings(ledger, obligations, artifacts, library, issue)
    _check_citations(obligations, artifacts, library, source_payload, issue, typed, ledger)
    _check_link_scopes(obligations, artifacts, library, issue, typed)
    _check_assertions(obligations, artifacts, library, issue, typed)
    _projection_checks(ledger, artifacts, library, issue)
    for note, scope in _warning_scopes(ledger):
        for oid in sorted(scope) or [None]:
            issue("SOURCE_INTEGRITY_WARNING", oid=oid, detail=note)
    _verify_report_links(artifacts, issue)
    for oid, ob in obligations.items():
        if not ob.get("evidence"):
            issue("MISSING_SOURCE_EVIDENCE", oid=oid)
        expected = ROUTES.get(str(ob.get("route", "")).casefold())
        if expected is None:
            issue("UNRESOLVED_ROUTE", oid=oid)
            expected = set()
        expected = expected | {"edit_checks","dmp","sdtm"}
        for family in sorted(expected - covered[oid]):
            issue("MISSING_ARTIFACT", family, oid=oid)
    return {"ok": not issues, "issues": issues, "counts": counts, "draft_only": True, "source_timing":timing_counts}


SLOT_FIELDS = ("encounter_id", "visit_label", "target_day", "window_before", "window_after", "condition")


def _verify_slot(ob, row, issue):
    scheduled = any(ob.get(k) is not None for k in ("encounter_id", "visit_label", "target_day"))
    slots = [slot for slot in row["visits"] if ob["id"] in _ids(slot)]
    if scheduled and (len(slots) != 1 or any(slots[0].get(k) != ob.get(k) for k in SLOT_FIELDS)):
        issue("VISIT_SLOT_MISMATCH", "collation", row["id"], ob["id"])


def _verify_report_links(artifacts, issue):
    expected = {(r["report_id"], oid) for r in artifacts.get("dmp", [])
                if r.get("report_link_status") == "matched" and r.get("report_id") for oid in _ids(r)}
    actual = {(r.get("report_id"), oid) for r in artifacts.get("reports", []) for oid in _ids(r)}
    for report, oid in sorted(expected - actual):
        issue("MISSING_LINKED_REPORT", "reports", None, oid, report_id=report)
    for report, oid in sorted(actual - expected, key=str):
        issue("UNSUPPORTED_REPORT_LINK", "reports", None, oid, report_id=report)


def _index(build):
    indexed = {}
    for family, rows in build["artifacts"].items():
        for row in rows:
            key = (family, row["id"])
            if key in indexed:
                raise ValueError(f"Ambiguous duplicate row identity: {key!r}")
            indexed[key] = row
    return indexed


def compare(before: dict, after: dict, decisions: list[dict] | None = None) -> dict:
    """Diff two full builds; version labels never substitute for stable row identity."""
    old, new = _index(before), _index(after)
    def source_index(snapshot):
        from .provenance import semantic_snapshot
        ledger=snapshot.get("ledger",snapshot.get("study",snapshot))
        coords=ledger.get("source_coordinates",{})
        return {o["id"]:(_digest(o),semantic_snapshot(o,coords)) for o in ledger.get("obligations", [])}
    old_source, new_source = source_index(before), source_index(after)
    groups = {name: [] for name in ("added", "removed", "modified", "unchanged")}
    for key in sorted(old.keys() | new.keys()):
        lhs, rhs = old.get(key), new.get(key)
        changed = []
        if lhs is None or rhs is None:
            status = "added" if lhs is None else "removed"
        else:
            changed = sorted(k for k in lhs.keys() | rhs.keys()
                             if k not in lhs or k not in rhs or _digest(lhs[k]) != _digest(rhs[k]))
            status = "modified" if changed else "unchanged"
        ids = set(_ids(lhs or {})) | set(_ids(rhs or {}))
        if ids and all(i in old_source and i in new_source for i in ids):
            if any(old_source[i][1]!=new_source[i][1] for i in ids): source_status="source_changed"
            elif any(old_source[i][0]!=new_source[i][0] for i in ids): source_status="source_evidence_relocated"
            else: source_status="source_unchanged"
        else:
            source_status = "source_added_removed_or_missing"
        groups[status].append({"family": key[0], "id": key[1], "changed_fields": changed,
                               "source_status": source_status})
    return {**groups, "cross_study": _semantic_diff(before, after), "counts": {k: len(v) for k, v in groups.items()}, "approvals": [
        _carry(d, old, new, before, after) for d in decisions or []]}


def dependencies_for(build: dict, family: str, row: dict) -> dict:
    """Resolve source and declared external dependencies. Missing inputs fail closed.

    Optional external mappings are supplied in build['dependencies'], keyed by the
    row's dependency_ids. The caller owns the completeness of this declaration.
    """
    ledger = build.get("ledger", build)
    study = ledger.get("study_id") or build.get("study_id")
    obs = ledger.get("obligations", [])
    source = {}
    refs = _ids(row)
    if any(not scope or scope.intersection(refs) for _,scope in _warning_scopes(ledger)):
        raise ValueError("Source integrity warning applies to this row")
    if not study or family not in FAMILIES or not refs:
        raise ValueError("Missing study, family or source links")
    for oid in refs:
        matching = [o for o in obs if o.get("id") == oid]
        if len(matching) != 1:
            raise ValueError("Missing or ambiguous source obligation")
        ob = matching[0]
        if not ob.get("evidence") or str(ob.get("route", "")).casefold() not in ROUTES:
            raise ValueError("Source obligation lacks evidence or resolved route")
        source[oid] = ob
    external = {}
    for dep in row.get("dependency_ids", []):
        value = build.get("dependencies", {}).get(dep)
        if value is None:
            raise ValueError("Missing declared external dependency")
        external[dep] = value
    # Bind explicitly consumed catalogue records, not the entire unrelated library.
    catalog = {}
    for field, table in CATALOG_FIELDS.items():
        rid = row.get(field)
        if not rid:
            continue
        matches = [item for item in build.get("library", {}).get(table, []) if item.get("id") == rid]
        if len(matches) != 1 or not matches[0].get("evidence"):
            raise ValueError("Missing or ambiguous catalogue dependency")
        catalog[field] = matches[0]
    upstream = {}
    for rid in row.get("source_row_ids", []):
        matches = [item for item in build["artifacts"].get("cdash", []) if item.get("id") == rid]
        if len(matches) != 1 or not matches[0].get("evidence"):
            raise ValueError("Missing or ambiguous linked source row")
        upstream[rid] = matches[0]
    return {"study_id": study, "family": family, "source": source, "catalog": catalog,
            "external": external, "upstream": upstream}



def approval_record(row: dict, reviewer: str, reason: str, dependencies: dict | None = None) -> dict:
    """Record a human review, never an authentication credential or release authority."""
    if not reviewer.strip() or not reason.strip():
        raise ValueError("Reviewer and rationale are required")
    if (not row.get("id") or not row.get("evidence") or
        row.get("classification") not in {"Reused", "Modified", "New"} or
        row.get("uncertain") or row.get("unresolved") or row.get("ambiguities")):
        raise ValueError("Unresolved or unsupported draft row")
    if (not dependencies or not dependencies.get("study_id") or
        dependencies.get("family") not in FAMILIES or not _ids(row) or
        set(dependencies.get("source", {})) != set(_ids(row)) or
        set(dependencies.get("external", {})) != set(row.get("dependency_ids", []))):
        raise ValueError("Provide a complete dependency bundle from dependencies_for()")
    expected = {f:row[f] for f in CATALOG_FIELDS if row.get(f)}
    catalog = dependencies.get("catalog", {})
    cited = set(row["evidence"])
    if any(not isinstance(ob,dict) or ob.get("id")!=oid or not ob.get("evidence") or
           not set(ob["evidence"]).issubset(cited) or str(ob.get("route","")).casefold() not in ROUTES
           for oid,ob in dependencies["source"].items()):
        raise ValueError("Invalid or uncited source dependency")
    if (set(catalog) != set(expected) or
            any(not isinstance(catalog[f], dict) or catalog[f].get("id") != rid or
                not catalog[f].get("evidence") or not set(catalog[f]["evidence"]).issubset(cited)
                for f,rid in expected.items()) or
            set(dependencies.get("upstream", {})) != set(row.get("source_row_ids", []))):
        raise ValueError("Incomplete referenced catalogue or upstream dependencies")
    family = dependencies["family"]
    if family == "collation" and (row.get("is_log") or "LOGS" in (row.get("axes") or [])):
        # Generated aggregate rows know dictionary capability only. Even a caller-
        # supplied status cannot replace a scoped usage record and its attestation.
        raise ValueError("LOGS usage needs a separately attested sponsor usage record")
    if family in ASSERTIONS:
        field, ref = ASSERTIONS[family]
        if row.get(field) is not None and (len(dependencies["source"]) != 1 or not
                _assertion_supported(family, row, next(iter(dependencies["source"].values())), catalog.get(ref))):
            raise ValueError("Unsubstantiated catalogue assertion")
    return {"row_id": row["id"], "family": dependencies["family"], "study_id": dependencies["study_id"],
            "reviewer": reviewer.strip(), "reason": reason.strip(), "row_sha256": _digest(row),
            "dependency_sha256": _digest(dependencies)}


def _carry(decision, old, new, before, after):
    key = (decision.get("family"), decision.get("row_id"))
    result = {"row_id": key[1], "family": key[0], "status": "stale", "reason": "row_missing"}
    if key not in old or key not in new:
        return result
    for label, snapshot, rows in (("before", before, old), ("after", after, new)):
        try:
            fresh = approval_record(rows[key], decision.get("reviewer", ""), decision.get("reason", ""),
                                    dependencies_for(snapshot, key[0], rows[key]))
        except ValueError:
            return {**result, "reason": f"{label}_unresolved"}
        if fresh != decision:
            return {**result, "reason": f"{label}_binding_changed"}
    return {**result, "status": "preserved", "reason": "row_and_dependencies_match"}


def _components(snapshot):
    # Exact normalized-schema semantic tuples, not fuzzy matches or standards claims.
    fields = ("concept", "route", "source", "specimen", "unit", "domain", "test_code",
              "visit_label", "target_day", "window_before", "window_after", "condition")
    components = {}
    for ob in snapshot.get("ledger", snapshot).get("obligations", []):
        component = {k: ob.get(k) for k in fields}
        key = _digest(component)
        if key not in components:
            components[key] = {"component": component, "ids": []}
        components[key]["ids"].append(ob["id"])
    return components


def _semantic_diff(before, after):
    left, right = _components(before), _components(after)
    groups = {"shared": [], "only_before": [], "only_after": []}
    for key in sorted(left.keys() | right.keys()):
        a, b = left.get(key), right.get(key)
        group = "only_after" if not a else "only_before" if not b else "shared"
        groups[group].append({"component": (a or b)["component"],
                              "before_ids": sorted(a["ids"]) if a else [],
                              "after_ids": sorted(b["ids"]) if b else []})
    return groups
