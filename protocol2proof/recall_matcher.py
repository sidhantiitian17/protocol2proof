"""Source-only activity/form review experiment (never sponsor-export authority).

No reference sheets, external data or guessed official OIDs are accepted. An
IsLog capability is a review hypothesis, not proof of study-specific application.
"""
from collections import defaultdict
from collections.abc import Mapping
import re
import unicodedata

from .candidate_scope import permits_edc_review, supplemental_route_refs
from .candidates import alternatives_in_scope, editions, excluded_activity, sourced_aliases
from .collection import _id
from .ingest import _ext, load_protocol
from .scope_schema import unsupported_applicability


_NONAFFIRMATIVE = re.compile(
    r"\b(?:no|not|never|without|omit\w*|exclud\w*|instead|versus|vs|either|"
    r"cancel\w*|discontinued|optional|rather than)\b", re.I)
_EVENT = re.compile(
    r"\bevent[- ]driven\b|\bcompleted (?:whenever|for (?:every|any))\b", re.I)
_WEAK = frozenset(
    "clinical assessment observation visit form safety drug dose test result value level record "
    "study trial status date time measurement procedure data entry patient baseline review "
    "collection sample consent information protocol screening subject participant log list".split()
)
_UNKNOWN = {"", "unknown", "na", "n a", "c17649", "other"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _phrase(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", value).casefold())) if _text(value) else ""


def _phrases(values):
    return {_phrase(v) for v in values if _text(v) and not _NONAFFIRMATIVE.search(v)} - {""}


def _domain(value):
    p = _phrase(value)
    return p if p not in _UNKNOWN else ""


def _specific(value):
    p = _phrase(value)
    return bool(set(p.split()) - _WEAK) and (
        len(p.split()) >= 2 or len(p) >= 4 or (value.isupper() and len(p) >= 2))


def _list(values, title):
    if values is None:
        return ()
    if not isinstance(values, (list, tuple)) or not all(_text(x) for x in values):
        raise ValueError(f"{title} must be a list of nonblank text")
    return tuple(values)


def _row_values(forms):
    if not isinstance(forms, Mapping):
        raise ValueError("forms must be indexed by catalogue OID")
    result = {}
    for oid, f in forms.items():
        if (not _text(oid) or not isinstance(f, Mapping) or not _text(f.get("name"))
                or type(f.get("is_log")) is not bool or oid.startswith("proposed-form-")):
            raise ValueError("catalogue identity requires OID, title and boolean log capability")
        if f.get("route") not in {None, "EDC", "edc", "both", "vendor"}:
            raise ValueError("unrecognized catalogue route")
        keywords = f.get("keywords")
        if isinstance(keywords, str):
            keywords = tuple(k.strip() for k in re.split(r"[,;|]", keywords) if k.strip())
        keywords = _list(keywords, "keywords")
        questions = _list(f.get("questions"), "questions")
        evidence = _list(f.get("evidence"), "evidence")
        descriptor = f.get("description")
        if not _text(descriptor) or _NONAFFIRMATIVE.search(descriptor):
            descriptor = ""
        result[oid] = {
            **f, "title_key": _phrase(f["name"]), "keyword_keys": _phrases(keywords),
            "question_keys": _phrases(questions), "descriptor_key": _phrase(descriptor),
            "domain_key": _domain(f.get("domain")),
            "evidence": evidence,
        }
    return result


def _rules(values, forms, *, bundle):
    if values is None:
        return {}
    if not isinstance(values, Mapping):
        raise ValueError("review rules must be indexed by exact source label")
    result = {}
    key = "members" if bundle else "target"
    for label, rule in values.items():
        phrase = _phrase(label)
        if (not phrase or phrase in result or not isinstance(rule, Mapping)
                or not _text(rule.get("citation")) or set(rule) - {key, "citation", "domain"}):
            raise ValueError("rule requires an unambiguous source key and citation")
        if "domain" in rule and not _domain(rule["domain"]):
            raise ValueError("invalid rule domain")
        target = rule.get(key)
        if bundle:
            target = _list(target, "bundle members")
            if not target or len(set(target)) != len(target) or any(x not in forms for x in target):
                raise ValueError("bundle must declare distinct existing catalogue OIDs")
        elif not _text(target):
            raise ValueError("alias needs a target title")
        result[phrase] = (target, rule["citation"], _domain(rule.get("domain")))
    return result


def _log_policy(log_only, forms):
    if not log_only:
        return {}
    # Accept a supplied list for config convenience; no sample forms are built in.
    if isinstance(log_only, Mapping):
        values = log_only
    else:
        values = {oid: "caller:log-only-configuration" for oid in _list(log_only, "log_only")}
    if any(oid not in forms or not forms[oid]["is_log"] or not _text(ref)
           for oid, ref in values.items()):
        raise ValueError("log-only rule requires cited, log-capable catalogue forms")
    return dict(values)


def _source_graph(document):
    activities, encounters, instances, epochs = {}, {}, {}, {}
    seen_a, seen_e = {}, {}
    version, = document["study"]["versions"]
    for design in version["studyDesigns"]:
        did = design["id"]
        local_epochs = [e["id"] for e in design.get("epochs", [])]
        if any(not _text(e) for e in local_epochs) or len(set(local_epochs)) != len(local_epochs):
            raise ValueError("epochs require distinct nonblank IDs within each design")
        epochs[did] = set(local_epochs)
        for key, bag, seen in (("activities", activities, seen_a), ("encounters", encounters, seen_e)):
            for row in design.get(key, []):
                local = row["id"]
                if local in seen and seen[local] != did:
                    raise ValueError(f"{key} have ambiguous local IDs across study designs")
                if key == "encounters" and _phrase(local) == "logs":
                    raise ValueError("encounter cannot use the reserved LOGS axis")
                seen[local] = did
                bag[did, local] = row
        for timeline in design.get("scheduleTimelines", []):
            for row in timeline.get("instances", []):
                instances[did, timeline["id"], row["id"]] = row
    return activities, encounters, instances, epochs


def _blocked_scope(ob, activity, encounter, instance, instances, epochs):
    did, tid, iid = (ob[k] for k in ("design_id", "timeline_id", "instance_id"))
    epoch, edge = instance.get("epochId"), instance.get("defaultConditionId")
    # Common USDM navigation fields, not per-participant eligibility claims.
    if epoch is not None and (not _text(epoch) or epoch not in epochs[did]):
        return True
    if edge is not None and (not _text(edge) or edge == iid or (did, tid, edge) not in instances):
        return True
    # No invented population resolution or inference from an explicit qualifier.
    for row, allowed in ((activity, ()), (encounter, ()), (instance, ("epochId", "defaultConditionId"))):
        if any((unsupported_applicability(k) or k in ("defaultConditionId", "conditionId",
                   "conditionIds", "conditionAssignments", "eligibilityPredicate")) and k not in allowed
               for k in row):
            return True
    return bool(ob["condition_scopes"])


def _compatible(ob, form, domain):
    name = form["name"]
    if (form.get("route") == "vendor" or _NONAFFIRMATIVE.search(name)
            or (domain and domain != form["domain_key"])
            or not permits_edc_review(ob, {"form_name": name, "specimen": form.get("specimen")})):
        return False
    # If metadata states a specificity, it must be independently named on both sides.
    for key in ("specimen", "unit", "modality", "test_code"):
        left, right = ob.get(key), form.get(key)
        if _text(right) and (right != left if key == "unit" else _phrase(right) != _phrase(left)):
            return False
    earlier, later = editions(ob["concept"] or ""), editions(name)
    return not earlier or not later or earlier == later


def _rank(ob, form, domain, aliases):
    choices = []
    direct = [v for v in (ob["concept"], ob["activity_name"]) if _text(v)]
    source = [(v, False, ()) for v in direct] + [
        (s["label"], True, tuple(s["evidence"])) for s in sourced_aliases(ob)]
    for label, synonym, cites in source:
        if not _specific(label) or _NONAFFIRMATIVE.search(label):
            continue
        key = _phrase(label)
        if key == form["title_key"]:
            choices.append((90 if synonym else 100, "source_synonym" if synonym else "catalogue_title", cites))
        # Exact whole-source keyword only, not "contains"; question text is a
        # weaker signal and needs independently known same-domain metadata.
        if key in form["keyword_keys"] and (domain or len(key.split()) >= 2):
            choices.append((78 if synonym else 88, "catalogue_keyword", cites))
        if domain and len(key.split()) >= 2:
            if key in form["question_keys"]:
                choices.append((72 if synonym else 78, "catalogue_question", cites))
            if key == form["descriptor_key"]:
                choices.append((68 if synonym else 75, "catalogue_exact_descriptor", cites))
        if (rule := aliases.get(key)):
            target, citation, rule_domain = rule
            if _phrase(target) == form["title_key"] and (not rule_domain or rule_domain == domain):
                choices.append((91, "registry_alias", (*cites, citation)))
    return max(choices, default=None)


def _granted(ob, domain, forms, aliases, bundles):
    if rule := bundles.get(_phrase(ob["activity_name"])):
        members, citation, scope_domain = rule
        if not scope_domain or scope_domain == domain:
            if all(_compatible(ob, forms[oid], domain) for oid in members):
                return [(oid, "cited_bundle", (citation,)) for oid in members], False
            return [(oid, "bundle_scope_conflict", (citation,)) for oid in members], True
    hits = []
    incompatible = []
    for oid, form in forms.items():
        hit = _rank(ob, form, domain, aliases)
        if hit:
            (hits if _compatible(ob, form, domain) else incompatible).append((oid, *hit))
    if hits:
        best = max(row[1] for row in hits)
        candidates = [(oid, why, refs) for oid, score, why, refs in hits if best - score < 5]
        return candidates, len(candidates) != 1
    return [(oid, "catalogue_scope_conflict", refs) for oid, _, _, refs in incompatible], bool(incompatible)


def predict(document, forms, *, aliases=None, bundles=None, log_only=(), study, version):
    """Return review-only form rows with namespaced source/visit witnesses.

    Supplied aliases and bundle members are explicit, cited reference-independent
    configuration for prediction. Test-training mappings are admissible solely in
    isolated evaluator runs and cannot configure production. Pending coordinates
    never enter the predicted cell list. All coordinates are local encounter IDs
    (never fuzzy or fabricated visit names), or the independent LOGS axis.
    """
    ledger = load_protocol(document)
    if (study, str(version)) != (ledger["study_id"], ledger["version"]):
        raise ValueError("study/version does not match the selected source document")
    catalog = _row_values(forms)
    alias = _rules(aliases, catalog, bundle=False)
    bundle = _rules(bundles, catalog, bundle=True)
    logs = _log_policy(log_only, catalog)
    acts, encounters, instances, epochs = _source_graph(document)
    output = {}
    new_by_activity = defaultdict(list)
    has_candidate = set()

    def record(oid, kind, form, ob, cells, pend, why, refs):
        row = output.setdefault(oid, dict(id=oid, kind=kind, name=form["name"],
            domain=form.get("domain"), activities=set(), cells=set(), pending=set(),
            provenance=[], study=study, version=str(version), review_only=True, clinical_signoff=False))
        row["activities"].add(ob["activity_id"])
        row["cells"].update(cells)
        row["pending"].update(pend)
        coords = ob["design_id"], ob["timeline_id"], ob["instance_id"]
        instance = instances.get(coords, {})
        row["provenance"].append({
            **{k: ob[k] for k in ("design_id", "timeline_id", "instance_id", "activity_id", "concept_id",
                                    "encounter_id", "condition_scopes")},
            "basis": why, "emitted": sorted(cells), "pending": sorted(pend),
            "epoch_id": instance.get("epochId"),
            "default_next_instance_id": instance.get("defaultConditionId"),
            "evidence": sorted(set(ob["evidence"] + ob["route_evidence"] + supplemental_route_refs(ob)
                                   + list(refs) + list(form.get("evidence", ())))),
            "log_basis": ("caller_configured_log_only" if oid in logs else "catalogue_capability_hypothesis")
            if "LOGS" in cells else None,
        })

    for ob in ledger["obligations"]:
        did, aid, eid = (ob[k] for k in ("design_id", "activity_id", "encounter_id"))
        activity = acts.get((did, aid))
        if (not activity or not _text(ob["activity_name"]) or not ob["evidence"]
                or not permits_edc_review(ob) or excluded_activity(ob) or alternatives_in_scope(ob)):
            continue
        scope_text = " ".join(ob[k] or "" for k in ("activity_name", "concept", "description", "condition"))
        if _NONAFFIRMATIVE.search(scope_text):
            continue
        encounter = encounters.get((did, eid), {})
        instance = instances.get((did, ob["timeline_id"], ob["instance_id"]), {})
        known_domain = _domain(ob.get("domain")) or _domain(_ext(activity, "targetSdtmDomain"))
        candidates, refused = _granted(ob, known_domain, catalog, alias, bundle)
        act_key = did, aid
        unsupported = _blocked_scope(ob, activity, encounter, instance, instances, epochs)
        scheduled = bool(eligible_axis := (eid if encounter and instance and
                                          not _EVENT.search(scope_text) else None))
        if not candidates:
            if scheduled and not unsupported and _specific(ob["activity_name"]):
                new_by_activity[act_key].append((ob, known_domain))
            continue
        has_candidate.add(act_key)
        for oid, why, refs in candidates:
            form = catalog[oid]
            axes = {eligible_axis} if scheduled and oid not in logs else set()
            if form["is_log"] and (not eid or encounter):
                axes.add("LOGS")
            if not axes:
                continue
            if oid in logs:
                refs += (logs[oid],)
            unresolved = refused or unsupported
            record(oid, "library", form, ob, set() if unresolved else axes,
                   axes if unresolved else set(), "scope_pending" if unsupported else why, refs)

    for (did, aid), observations in new_by_activity.items():
        if (did, aid) in has_candidate:
            continue
        # A source activity key is not a sponsor OID. If distinct domains
        # disagree, withhold the proposed identity rather than merge them.
        domains = {domain for _, domain in observations if domain}
        if len(domains) > 1:
            continue
        oid = _id("proposed-form", study, str(version), did, aid)
        for ob, _ in observations:
            form = {"name": ob["activity_name"], "domain": next(iter(domains), None)}
            record(oid, "proposed_new", form, ob, {ob["encounter_id"]}, {"LOGS"},
                   "no_supported_catalogue_form; log_use_unresolved", ())

    for row in output.values():
        row["pending"] -= row["cells"]
        for key in ("activities", "cells", "pending"):
            row[key] = sorted(row[key])
    return [output[oid] for oid in sorted(output)]
