"""Evidence-linked collection proposals; never auto-approve or convert values."""

import re
from .candidates import (make_index, search, explicit_form_reason, excluded_activity, alternatives_in_scope, editions,
                         sourced_aliases, property_signatures, typed_form_support, grounded_text_hint)
from .field_visit_rule import field_visit_rule, is_screening, rule_citation, visit_compatible
from .source_identity import candidate_identity
from .semantic_forms import direct_title, fingerprint
from .scope_schema import study_scope_matches, supported_scope_keys, collectable_role
from functools import lru_cache
from hashlib import sha256
from json import dumps
from unicodedata import normalize


def _id(prefix, *parts):
    encoded = dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{prefix}-{sha256(encoded).hexdigest()[:20]}"


def _label(value):
    return " ".join(str(value or "").split()).casefold()


def _code(value):
    return "" if _label(value) in {"c17649", "unknown", "n/a"} else _label(value)


def _unit(value):
    # SI prefixes are case-sensitive (m is not M); never infer a conversion.
    return normalize("NFC", str(value or "").strip())


def _evidence(row):
    vals = row.get("evidence") or []
    refs={x.strip() for x in vals if isinstance(x,str) and x.strip()} if isinstance(vals,list) else set()
    if refs and field_visit_rule(row) and rule_citation(row):
        refs.add(rule_citation(row))
    return sorted(refs)


_SCALARS = ("activity_id","concept_id","encounter_id","visit_label","target_day","condition",
            "design_id","timeline_id","instance_id")


def _within_scope(item, ob):
    if not supported_scope_keys(item) or not visit_compatible(ob,item): return False
    if "crosswalk_obligation_id" in item and item["crosswalk_obligation_id"] != ob["id"]:
        return False
    for key in _SCALARS:
        required=item.get(key)
        if key not in item:
            continue
        if required is None:
            return False
        if key=="target_day":
            if type(required) is not int: return False
        elif not isinstance(required,str) or not required.strip():
            return False
        if type(required) is not type(ob.get(key)) or required != ob.get(key):
            return False
    if "encounter_ids" in item:
        ids=item["encounter_ids"]
        if not isinstance(ids,list) or not ids or not all(isinstance(i,str) and i.strip() for i in ids):
            return False
        if ob.get("encounter_id") not in ids:
            return False
    return True


def _match(ob, items):
    """Apply compatibility gates before ranking. Scores never override a clinical conflict."""
    concept = _code(ob.get("concept"))
    if not concept or not _evidence(ob):
        return None, None, [], "Missing obligation concept or source evidence"
    if not items:
        return None, None, [], "Missing collection-library evidence"
    matches, incomplete, conflicts = [], [], []
    for item in items:
        if _code(item.get("concept")) != concept:
            continue
        if not collectable_role(item):
            incomplete.append(str(item.get("id") or "(unnamed)"))
            continue
        if not _within_scope(item,ob):
            incomplete.append(str(item.get("id") or "(unnamed)"))
            continue
        route = _label(item.get("route"))
        if route == "vendor":
            continue
        gaps = route not in {"edc", "both"} or not _evidence(item)
        hard_keys = ("domain", "test_code", "specimen", "modality", "purpose", "timing", "condition")
        for key in hard_keys:
            left, right = _code(ob.get(key)), _code(item.get(key))
            if left and right and left != right:
                conflicts.append(str(item.get("id") or "(unnamed)"))
                break
            if (left and not right) or (key in {"specimen", "modality", "purpose", "timing", "condition"} and right and not left):
                gaps = True
        else:
            if not all(item.get(key) for key in ("id", "form_oid", "field_oid")):
                gaps = True
            required, supplied = _unit(ob.get("unit")), _unit(item.get("unit"))
            if bool(required) != bool(supplied):
                gaps = True
            # Unit changes require a sourced library declaration, never a guessed conversion.
            if (required and supplied and required != supplied and
                    required not in {_unit(u) for u in item.get("adaptable_units", [])}):
                conflicts.append(str(item.get("id") or "(unnamed)"))
                continue
            if gaps:
                incomplete.append(str(item.get("id") or "(unnamed)"))
            else:
                matches.append((int(required != supplied), item))
    if matches:
        rank = min(x for x, _ in matches)
        best = [item for x, item in matches if x == rank]
        ids = sorted(str(i["id"]) for i in best)
        if len(best) != 1:
            return None, None, ids, "Multiple equally compatible library items"
        return ("Modified" if rank else "Reused", best[0], ids,
                "Unit differs: review before collection; no conversion applied" if rank
                else "Compatible concept, collection context, and source evidence")
    if incomplete or conflicts:
        return None, None, sorted(set(incomplete + conflicts)), "Conflicting or missing source evidence or clinical qualifiers"
    return "New", None, [], "No compatible item in supplied collection library; draft only"


def _new_library_proposal(ob, row):
    # A protocol concept property belongs to the *concept*, not automatically to this
    # proposed field. Preserve its literal type/citation as a review candidate only.
    props=[]
    for p in ob.get("concept_properties") or []:
        if not isinstance(p,dict) or not _evidence(p):continue
        props.append({key:p.get(key) for key in ("id","name","label","datatype","required","enabled",
                                                   "code","response_codes","evidence")})
    forms={"FormOID":row["form_oid"],"FormName":ob.get("activity_name") or ob.get("concept"),
           "Description":None,"Primary SDTM Domain":None,"IsLog":None,"LibraryLevel":"Study"}
    fields={"FormOID":row["form_oid"],"FieldOID":row["field_oid"],"Short Question Text":None,
            "Question Text":None,"Data Type":None,"Codelist/Unit":None,"CDASH Variable":None,
            "SDTM Target Domain":None,"SDTM Target Variable":None,"LibraryLevel":"Study"}
    return {"schema":"p2p.new-library-proposal.v1","forms":forms,"fields":fields,
            "source_ids":{"obligation_id":ob["id"],"activity_id":ob.get("activity_id"),"concept_id":ob.get("concept_id")},
            "source_evidence":_evidence(ob),"property_evidence":props,
            "missing_field_metadata":[k for k,v in fields.items() if v is None],
            "ready_for_library_import":False,"review_state":"pending",
            "identity_basis":"Local proposal IDs; proposed form name copied from source. Not sponsor-issued."}


def _mapping(study, ob, items, partial=False):
    classification, item, candidates, reason = _match(ob, items)
    if excluded_activity(ob):
        classification, item, candidates, reason = None, None, [], "Explicit exclusion in source label; requires scope review"
    elif alternatives_in_scope(ob):
        classification, item, candidates, reason = None, None, [], "Source specifies alternatives; reviewer must select applicable scope"
    elif partial and classification in {"Reused", "Modified"}:
        classification, item, reason = None, None, "Partial catalogue has no validated concept-to-field crosswalk"
    elif partial and classification == 'New':
        classification = None
        reason = 'Partial clinical library coverage: reviewer must verify absence before proposing New'
    c = item or {}
    shared = {key: c.get(key) for key in ("form_oid", "field_oid", "question",
              "cdash_variable", "sdtm_target", "is_log", "library_level")}
    if classification == "New":
        # These are local proposal identities, not sponsor or standards OIDs.
        shared["form_oid"] = _id("draft-form", study, ob.get("domain"), ob.get("concept"))
        shared["field_oid"] = _id("draft-field", study, ob.get("concept"), ob.get("specimen"),
                                  ob.get("unit"), ob.get("test_code"))
        shared["library_level"]="Study"
        shared["new_library_proposal"]=_new_library_proposal(ob, shared)
    shared.update({key: ob.get(key) for key in ("source", "activity_id", "concept_id",
                  "encounter_id", "visit_label", "target_day", "window_before", "window_after", "condition")})
    # Ordinal compatibility rank, not calibrated confidence; never an approval signal.
    shared["match_score"] = {"Reused": 1.0, "Modified": 0.5, "New": 0.0}.get(classification)
    shared["score_basis"] = "clinical match rank: exact=1, sourced adaptation=0.5, no candidate=0, unresolved=null"
    shared.update(classification=classification, review_state="pending", obligation_ids=[ob["id"]],
                  evidence=sorted(set(_evidence(ob) + _evidence(c))), reason=reason,
                  concept=ob.get("concept"), unit=ob.get("unit"), specimen=ob.get("specimen"),
                  domain=ob.get("domain"), test_code=ob.get("test_code"), library_unit=c.get("unit"),
                  route=ob.get("route"), library_id=c.get("id"), candidate_ids=candidates)
    return shared


# Broad administrative words are not evidence of a particular clinical form.
_STOP = frozenset("a an the and with of for to in on at is was were has have did do does it "
                  "what how when which record recorded collect assess assessment assessments "
                  "form forms survey questionnaire measure measurement data study participant patient "
                  "participants results result value date visit performed scheduled routine protocol "
                  "status clinical yes no check assessment activities procedure c17649".split())


@lru_cache(maxsize=4096)
def _words(value):
    return frozenset(w for w in re.findall(r"[a-z][a-z0-9]*|[0-9]+[a-z]+", (value or "").lower())
                     if len(w) > 1 and w not in _STOP)


def _compatible_proposal(ob, c):
    if not collectable_role(c) or not _within_scope(c,ob):
        return False
    if (_label(c.get("route")) not in {"edc", "both"} or not c.get("form_oid")
            or not c.get("form_name") or not _evidence(c)):
        return False
    for key in ("domain", "specimen", "test_code", "purpose", "modality", "timing", "condition"):
        a, b = _code(ob.get(key)), _code(c.get(key))
        if a and b and a != b:
            return False
    source_editions = editions(ob.get("concept")) | editions(ob.get("activity_name"))
    form_editions = editions(c.get("form_name"))
    if source_editions and form_editions and source_editions.isdisjoint(form_editions):
        return False
    form_domain = _code(c.get("form_domain"))
    if form_domain and _code(ob.get("domain")) and form_domain != _code(ob.get("domain")):
        return False
    a, b = _unit(ob.get("unit")), _unit(c.get("unit"))
    return not (a and b and a != b)


def _form_proposals(ob, items, index):
    """Return cited lexical retrieval hints only: never classify or map a sponsor field."""
    direct = _words(ob.get("concept")) | _words(ob.get("activity_name"))
    text = _words(ob.get("description"))
    if (not direct and not ob.get("description_evidence")) or not _evidence(ob) or excluded_activity(ob):
        return [], None
    by_form, explicit, typed, grounded = {}, {}, {}, {}
    titles={}
    eligible=[]
    aliases = sourced_aliases(ob)
    properties = property_signatures(ob,_words)
    expanded = direct.union(*(_words(a["label"]) for a in aliases))
    for c in items:
        if not _compatible_proposal(ob, c):
            continue
        eligible.append(c)
        name = _words(c["form_name"])
        support_hint=grounded_text_hint(ob,c,_words)
        if support_hint:
            h=dict(support_hint,form_name=c["form_name"],form_oid=c["form_oid"],evidence=_evidence(c))
            grounded.setdefault(c["form_oid"],[]).append(h)
        literal_reason = explicit_form_reason(ob, c, name)
        if not literal_reason and re.fullmatch(r"[\w\s-]+", c["form_name"]) and direct_title(ob,c) and len(name)>=2:
            titles.setdefault(c["form_oid"],dict(form_oid=c["form_oid"],form_name=c["form_name"],
                rank_basis="complete multiword catalogue title after inflection or trailing review label",
                shared_terms=sorted(name),evidence=_evidence(c)))
        typed_reason, support = typed_form_support(ob,c,_words,aliases,properties)
        if typed_reason and typed_reason.startswith("literal"):
            literal_reason = typed_reason
        elif typed_reason:
            h=dict(form_oid=c["form_oid"],form_name=c["form_name"],rank_basis=typed_reason,
                   shared_terms=sorted(_words(c.get("concept"))),query_support=support,
                   evidence=sorted(set(_evidence(c) + [c["field_metadata_evidence"]["data_type_raw"]])))
            typed.setdefault(c["form_oid"],[]).append(h)
        if literal_reason:
            oid = c["form_oid"]
            if oid not in explicit or str(c.get("id") or "") < str(explicit[oid][0].get("id") or ""):
                explicit[oid] = (c,literal_reason,support if typed_reason == literal_reason else [])
        overlap = direct & name
        if not overlap:
            continue
        # A solitary, partial word is too weak unless both sides are that named concept.
        if len(overlap) < 2 and not (direct == name == overlap):
            continue
        extra = _words(c.get("form_keywords")) | _words(c.get("form_description")) | _words(c.get("question"))
        score = (0.65 * len(overlap) / len(direct | name) + 0.25 * len(overlap) / len(name)
                 + 0.10 * len(text & extra) / max(1, len(text)))
        rank = (score, str(c.get("id") or ""))
        oid = c["form_oid"]
        if oid not in by_form or rank > by_form[oid][0]:
            by_form[oid] = (rank, c, sorted(overlap))
    ranked = sorted(by_form.items(),key=lambda p:(-p[1][0][0],p[0]))[:3]
    hints = [dict(form_oid=oid, form_name=c["form_name"], lexical_score=round(rank[0],4),
                  shared_terms=terms,evidence=_evidence(c))
             for oid,(rank,c,terms) in ranked]
    # Preserve conservative assignment logic. Weaker alternate matches only enter a reading queue.
    extra = search(index, expanded, text, lambda c: _compatible_proposal(ob,c), _evidence)
    for hint in extra:
        matched = set(hint["shared_terms"]) - direct
        hint["query_support"] = sorted({ref for a in aliases if matched.intersection(_words(a["label"]))
                                        for ref in a["evidence"]})
    ids = {h['form_oid'] for h in hints}
    typed_hints = [min(group,key=lambda h:(h["evidence"],h["query_support"]))
                   for oid,group in sorted(typed.items()) if oid not in ids]
    ids.update(h["form_oid"] for h in typed_hints)
    # New evidence is supplementary: established candidates keep their order, even
    # when another phrase is an exact title. Do not pool citations across field rows.
    baseline = hints + typed_hints + [h for h in extra if h['form_oid'] not in ids]
    queue=[]
    for h in baseline[:3]:
        same_row=[g for g in grounded.get(h["form_oid"],[]) if g["evidence"]==h["evidence"]]
        if same_row and "retrieval_score" in h:
            support=min(same_row,key=lambda g:(-len(g["shared_terms"]),g["rank_basis"]))
            h=dict(h,rank_basis=support["rank_basis"],lexical_basis=h["rank_basis"],
                   shared_terms=sorted(set(h["shared_terms"])|set(support["shared_terms"])),
                   query_support=sorted(set(h.get("query_support") or [])|set(support["query_support"])))
        queue.append(h)
    occupied={h["form_oid"] for h in queue}
    remaining=[min(hs,key=lambda h:(-len(h["shared_terms"]),h["evidence"]))
               for oid,hs in sorted(grounded.items()) if oid not in occupied]
    remaining.sort(key=lambda h:(-len(h["shared_terms"]),h["form_oid"]))
    queue.extend(remaining[:3-len(queue)])
    identity=candidate_identity(ob,eligible)
    structural,_=fingerprint(ob,eligible)
    def reviewer_queue(existing, assigned=None):
        # New form-identity witnesses cannot establish *where* a form is used.
        # Preserve the existing assignment/evidence pair when the old matcher
        # independently supports one. Otherwise expose witnesses only in review.
        # Preserve the existing strict assignment and its provenance. A same-form
        # witness attaches separately and never replaces the underlying evidence.
        if identity:
            existing=[dict(h,source_identity=dict(identity["source_identity"],evidence=identity["evidence"],
                        query_support=identity["query_support"])) if h["form_oid"]==identity["form_oid"] else h for h in existing]
        supplemental=([structural] if structural else [])+[titles[k] for k in sorted(titles)]
        if identity:
            supplemental=[dict(h,source_identity=dict(identity["source_identity"],evidence=identity["evidence"],
                        query_support=identity["query_support"])) if h["form_oid"]==identity["form_oid"] else h for h in supplemental]
        if identity and not any(h["form_oid"]==identity["form_oid"] for h in existing+supplemental):
            supplemental.append(identity)
        if not supplemental or alternatives_in_scope(ob):
            return existing[:3]
        result=existing[:1] if assigned is not None else []
        for h in supplemental+existing:
            if not any(x["form_oid"]==h["form_oid"] for x in result):
                result.append(h)
        return result[:3]
    if explicit:
        # Multiple literal identities are a review conflict, not a sorted-OID tie-break.
        top = [dict(form_oid=oid,form_name=c["form_name"],rank_basis=reason,
                    shared_terms=sorted(direct & (_words(c["form_name"]) | _words(c.get("form_keywords")))),
                    evidence=_evidence(c),query_support=refs) for oid,(c,reason,refs) in sorted(explicit.items())]
        chosen=next(iter(explicit.values()))[0] if len(explicit)==1 and not alternatives_in_scope(ob) else None
        return reviewer_queue(top + [h for h in queue if h["form_oid"] not in explicit],chosen),chosen
    if not alternatives_in_scope(ob) and hints and hints[0]["lexical_score"] >= 0.55 and (len(hints)==1 or
            hints[0]["lexical_score"] - hints[1]["lexical_score"] >= 0.08):
        chosen=ranked[0][1][1]
        return reviewer_queue(queue,chosen),chosen
    return reviewer_queue(queue),None


def _collate(study, form_oid, assignments):
    """One row per actual form; logging and scheduling are independent dimensions."""
    field_oids, obligations, refs, classes, visits = set(), set(), set(), set(), {}
    log = False
    for ob, row in assignments:
        if row["field_oid"]:
            field_oids.add(row["field_oid"])
        obligations.update(row["obligation_ids"])
        refs.update(row["evidence"])
        classes.add(row["classification"])
        log |= _label(row["is_log"]) in {"true", "1", "yes", "y"}
        if not (ob.get("encounter_id") or ob.get("visit_label") or ob.get("target_day") is not None):
            continue
        slot = {key: ob.get(key) for key in ("encounter_id", "visit_label", "target_day",
                "window_before", "window_after", "condition")}
        slot.update({k:ob[k] for k in ("design_id","timeline_id") if ob.get(k) is not None})
        slot_key = dumps(slot, sort_keys=True, ensure_ascii=False)
        if slot_key not in visits:
            visits[slot_key] = dict(slot, obligation_ids=[])
        visits[slot_key]["obligation_ids"].append(ob["id"])
    def visit_order(v):
        day = v["target_day"]
        return (day if isinstance(day, (int, float)) else float("inf"),
                str(v.get("visit_label") or ""), str(v.get("encounter_id") or ""))
    ordered = sorted(visits.values(), key=visit_order)
    axes = ["LOGS"] if log else []
    for visit in ordered:
        label = visit["visit_label"] or visit["encounter_id"]
        if label is not None and label not in axes:
            axes.append(label)
    return dict(id=_id("collation", study, form_oid), form_oid=form_oid, field_oids=sorted(field_oids),
                obligation_ids=sorted(obligations), evidence=sorted(refs),
                classification=next(iter(classes)) if len(classes)==1 else "Modified",
                review_state="pending", is_log=log, axes=axes, visits=ordered,
                log_usage_status="dictionary_capability_only" if log else "no_log_usage_asserted",
                proposal_only=all(r.get("proposal_only") for _, r in assignments),
                contains_proposals=any(r.get("proposal_only") for _, r in assignments))


def build_collection(ledger: dict, library: dict) -> dict:
    """Match once, then project the shared map into eCRF, CDASH and form collation."""
    out = {"ecrf": [], "cdash": [], "collation": [], "warnings": []}
    study = ledger.get("study_id")
    items = [r for r in library.get("collection") or [] if study_scope_matches(r,ledger)]
    form_rows, hint_cache = {}, {}
    scoped_items = any("crosswalk_obligation_id" in c or "encounter_ids" in c or
                       any(c.get(k) is not None for k in _SCALARS) for c in items)
    exclusive_visits = any(field_visit_rule(c) for c in items)
    index = make_index(items,_words) if library.get("collection_semantics_partial") else None
    for ob in sorted(ledger.get("obligations") or [], key=lambda o: str(o["id"])):
        route = _label(ob.get("route"))
        if route not in {"edc", "both"}:
            if route != "vendor":
                out["warnings"].append(f"{ob['id']}: unknown collection route; pending route review")
            continue
        mapping = _mapping(study, ob, items, library.get('collection_semantics_partial') is True)
        mapping.update(proposal_only=False, candidate_forms=[])
        if mapping["classification"] is None and library.get("collection_semantics_partial"):
            cache_key = tuple(ob.get(k) for k in ("concept", "activity_name", "description", "domain",
                         "specimen","unit","test_code","purpose","modality","timing","condition")) + (bool(_evidence(ob)),ob["id"] if scoped_items else None,
                         is_screening(ob) if exclusive_visits else None,
                         dumps([ob.get("concept_synonyms"),ob.get("concept_properties"),ob.get("description_evidence")],sort_keys=True))
            if cache_key not in hint_cache:
                hint_cache[cache_key] = _form_proposals(ob, items, index)
            candidates, suggestion = hint_cache[cache_key]
            mapping["candidate_forms"] = [dict(h,query_evidence=sorted(set(_evidence(ob) + (h.get("query_support") or [])))) for h in candidates]
            if suggestion:
                mapping.update(form_oid=suggestion["form_oid"],is_log=suggestion.get("is_log"),
                    evidence=sorted(set(mapping["evidence"]+_evidence(suggestion)+(candidates[0].get("query_support") or []))),
                    proposal_only=True,reason="Lexical form suggestion only; field and clinical mapping remain unverified")
        if mapping["classification"] is None:
            out["warnings"].append(f"{ob['id']}: {mapping['reason']}")
        for artifact in ("ecrf", "cdash"):
            out[artifact].append(dict(mapping, id=_id(artifact, study, ob["id"])))
        if mapping["form_oid"]:
            form_rows.setdefault(mapping["form_oid"], []).append((ob, mapping))
    out["collation"] = [_collate(study, oid, form_rows[oid]) for oid in sorted(form_rows)]
    return out
