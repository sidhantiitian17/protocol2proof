"""Opt-in retrieval witnesses; no competition references or strict decisions."""
from dataclasses import dataclass
import re

from .candidate_scope import permits_edc_review
from .candidates import _phrase, _TYPES, sourced_aliases

COMPONENTS = frozenset({"field_coverage", "lab_route", "lesion_bundle"})
_NON_AFFIRMATIVE = re.compile(
    r"\b(?:no|not|never|without|instead|omit\w*|exclud\w*|neither|"
    r"optional|versus|vs|either|deprecated|discontinued|unless|may|pending)\b", re.I)
_NONSPECIFIC = frozenset(
    "value test result limit reference concentration lower upper range date time sample status "
    "unit reason description measurement collection performed marker assay observation score record "
    "data clinical grade name class total severity start end type form method assessment screening "
    "field patient participant study subject baseline history follow up was is are what when which "
    "the of in did for and an a or fields report efficacy safety flag name recorded done not unspecified "
    "question complete response category activity performed condition intended general".split())
_QUESTION_PREFIX = re.compile(r"^(?:what (?:is|was) (?:the )?|what were (?:the )?|record (?:the )?|enter (?:the )?)")
_CLINICAL_CATEGORY = re.compile(r"(?i)^(?:trial|study)?\s*intervention$")
_DISPENSING = re.compile(r"\b(?:dispens\w*|accountabil\w*)\b")
_EXPOSURE = re.compile(r"\b(?:administ\w*|dosing|dose|infusion|exposure)\b")
_FROM_VENDOR_LAB = re.compile(
    r"(?:central|external|regional reference|reference|genotyping|immunology|core echocardiography|"
    r"central dosimetry core) laborator(?:y|ies)(?: \(external\))?", re.I)
_EXPLICIT_EDC_COLLECTION = re.compile(
    r"(?:the )?site (?:records?|documents?|enters?) (?:the )?(?:laboratory )?"
    r"sample collection(?: (?:details|date|status))? in (?:the )?edc[.]?", re.I)
_TRACKING_TITLE = re.compile(r"(?:laboratory )?(?:sample|specimen) collection(?: tracking| log| details)?")
_TRACKING_STATUS = {"was a laboratory sample collected", "was the sample collected",
                    "was a sample collected", "was the specimen collected"}
_TRACKING_DATE = {"date of collection", "collection date", "date of sample collection", "sample collection date"}
_SCOPE = re.compile(r"site imaging\s*;\s*bicr \(external\)", re.I)
_RECIST = re.compile(r"\brecist\s+(?:v(?:ersion)?\s*)?(\d+\.\d+(?:\.\d+)*)\b", re.I)
_CONDITIONAL_CUE = re.compile(r"\b(?:if|unless|only|except|provided that|as applicable)\b", re.I)
_RECIST_CONFLICT = re.compile(r"\b(?:irecist|mrecist|lugano|cheson|who criteria|pcrc)\b", re.I)


@dataclass(frozen=True)
class Hypothesis:
    oid: str
    basis: str
    pending: bool
    evidence: tuple = ()
    fields: tuple = ()
    scheduled_only: bool = False


def enabled_components(v2, components):
    if type(v2) is not bool:
        raise ValueError("v2 must be boolean")
    if components is None:
        return COMPONENTS if v2 else frozenset()
    if (not v2 or not isinstance(components, (set, frozenset, tuple, list))
            or any(not isinstance(x, str) or x not in COMPONENTS for x in components)):
        raise ValueError("components require v2 and registered component names")
    return frozenset(components)


def conditionally_scoped(ob):
    """Do not convert an unresolved prose qualifier to unconditional use."""
    return bool(_CONDITIONAL_CUE.search(ob.get("description") or ""))


def _text(val):
    return isinstance(val, str) and bool(val.strip())


def _refs(val):
    return tuple(val) if isinstance(val, (tuple, list)) and val and all(map(_text, val)) else ()


def _affirmative(value):
    # A library question may be affirmative although its labels contain punctuation.
    return isinstance(value, str) and not _NON_AFFIRMATIVE.search(value)


def _contains(container, part):
    return bool(part and f" {part} " in f" {container} ")


def _specific(value):
    return set(_phrase(value).split()) - _NONSPECIFIC


def _label(value):
    return _QUESTION_PREFIX.sub("", _phrase(value))


def _same_type(prop, field):
    source = _TYPES.get(_phrase(prop.get("datatype")))
    dest = _TYPES.get(_phrase(field.get("datatype")))
    if not source or not dest:
        return False
    if source == dest:
        return True
    return (
        source == "text" and dest == "codelist"
        and any(r.get("enabled") is True and r.get("code", {}).get("usable") is True
                for r in (prop.get("response_codes") or []) if isinstance(r, dict) and isinstance(r.get("code"), dict))
    )


def _catalogue_fields(form):
    rows = form.get("fields")
    if not isinstance(rows, list):
        return []
    seen = set()
    usable = []
    for field in rows:
        if not isinstance(field, dict) or not _text(field.get("id")) or field["id"] in seen:
            return []
        seen.add(field["id"])
        labels = [_label(field[k]) for k in ("question", "short_question")
                  if _affirmative(field.get(k))]
        if (_refs(field.get("evidence")) and labels and
            field.get("role") in (None, "", "unspecified", "direct_collection") and
            (not _text(field.get("domain")) or _phrase(field["domain"]) == form["domain_key"])):
            usable.append((field, set(labels) - {""}))
    return usable


def _covered(observations, form):
    fields = _catalogue_fields(form)
    if not fields:
        return ()
    properties = []
    for ob in observations:
        # Every linked BC must contribute; a best-of-concepts score would hide
        # an incompatible sibling in a compound activity.
        concept = ob.get("concept")
        props = [p for p in ob["concept_properties"] if p.get("enabled") is True]
        if not _text(concept) or not props or not all(p.get("enabled") in (True, False) for p in ob["concept_properties"]):
            return ()
        vocab = {form["title_key"], *form["keyword_keys"], *(w for _, words in fields for w in words)}
        labels = {concept, *(a["label"] for a in sourced_aliases(ob))}
        if not any(_affirmative(l) and _specific(l) and any(_contains(v, _phrase(l)) for v in vocab) for l in labels):
            return ()  # no clinical identity from generic fields or a mere common domain
        significant = 0
        for p in props:
            names = {_label(p[k]) for k in ("name", "label") if _affirmative(p.get(k))}
            names.discard("")
            if not names or not _text(p.get("id")) or not _refs(p.get("evidence")):
                return ()
            if any(_specific(name) for name in names):
                significant += 1
            hit = [f for f, values in fields if (values & names) and _same_type(p, f)]
            # A local ambiguity must not be "resolved" by selecting whichever
            # colliding form/question ID happens to sort first.
            if len(hit) != 1:
                return ()
            properties.append((ob["concept_id"], p, hit[0]))
        if significant < min(2, len(props)):
            return ()
    if (len(properties) < 2 or len({(c, p["id"]) for c,p,_ in properties}) != len(properties)
            or len({f["id"] for _,_,f in properties}) != len(properties)):
        return ()
    return tuple(dict(concept_id=c, property_id=p["id"], field_id=f["id"],
                      source_evidence=list(p["evidence"]), catalogue_evidence=list(f["evidence"]))
                 for c,p,f in properties)


def _field_group(observations, forms, compatible):
    domains = {_phrase(ob.get("domain")) for ob in observations}
    if (len(domains) != 1 or not all(ob.get("concept_id") and permits_edc_review(ob) for ob in observations)
            or not all(re.fullmatch("[a-z]{2,4}", d) and d not in {"none", "unk"} for d in domains)):
        return []
    domain, = domains
    found = []
    for oid, form in forms.items():
        if form["domain_key"] != domain or not all(compatible(ob, form, domain) for ob in observations):
            continue
        if not (field_witnesses := _covered(observations, form)):
            continue
        refs = tuple(sorted({ref for w in field_witnesses for k in ("source_evidence", "catalogue_evidence")
                             for ref in w[k]}))
        found.append(Hypothesis(oid, "v2_typed_coverage", False, refs, fields=field_witnesses))
    if len(found) > 1:
        return [Hypothesis(f.oid, "v2_typed_coverage_ambiguous", True, f.evidence, fields=f.fields) for f in found]
    return found


def _lab_group(observations, forms):
    head = observations[0]
    source = " ".join((head.get("source") or "").split())
    if not (_FROM_VENDOR_LAB.fullmatch(source) and _refs(head.get("route_evidence")) and
            all(ob.get("concept_id") and _phrase(ob.get("domain")) == "lb" and
                _phrase(ob.get("test_code")) not in {"", "n a", "unknown", "c17649"} and
                _phrase(ob.get("specimen")) not in {"", "n a", "unknown", "c17649"}
                for ob in observations)):
        return []
    description = " ".join((head.get("description") or "").split())
    confirmed = bool(_EXPLICIT_EDC_COLLECTION.fullmatch(description) and _refs(head.get("description_evidence")))
    found = []
    for oid, form in forms.items():
        if (form["domain_key"] != "lb" or form.get("route") == "vendor"
                or not _TRACKING_TITLE.fullmatch(form["title_key"])):
            continue
        # Collection metadata only. A form called "sample collection" that
        # actually has assay/result fields fails the positive shape witness.
        fields = _catalogue_fields(form)
        if any(re.search(r"\b(?:result|concentration|measurement|assay value)\b",
                         _phrase(raw.get(k)))
               for raw in form.get("fields", []) if isinstance(raw,dict)
               for k in ("question", "short_question")):
            continue
        status = [f for f,q in fields if q & _TRACKING_STATUS and f["datatype"] in ("codelist", "boolean")]
        dates = [f for f,q in fields if q & _TRACKING_DATE and f["datatype"] == "date"]
        if len(status) != 1 or len(dates) != 1 or status[0]["id"] == dates[0]["id"]:
            continue
        found.append(Hypothesis(oid, "v2_lab_collection", not confirmed,
                     _refs(status[0]["evidence"]) + _refs(dates[0]["evidence"]),
                     scheduled_only=True))
    return found if len(found) == 1 else []


def _versions(values):
    return {m.group(1) for value in values if isinstance(value, str) for m in _RECIST.finditer(value)}


def _catalogue_group(form):
    title = form["title_key"]
    domain = form["domain_key"]
    versions = _versions([form["name"], form.get("description"), form.get("keywords")])
    if isinstance(form.get("keywords"), (list, tuple)):
        versions |= _versions(form["keywords"])
    if (form.get("route") == "vendor" or versions != {"1.1"} or not _affirmative(form["name"])
            or _RECIST_CONFLICT.search(form["name"])):
        return None
    if domain == "tu" and re.match(r"^(?:tumou?r|lesion) identification\b", title):
        return "identified"
    if domain == "tu" and re.match(r"^new lesion (?:assessment|identification|record)\b", title):
        return "new"
    if domain == "tr" and re.match(r"^target lesion (?:measurement|measurements)\b", title):
        return "target"
    if domain == "tr" and re.match(r"^(?:non target|nontarget) lesion (?:assessment|status)\b", title):
        return "non_target"
    return None


def _lesion_group(observations, forms):
    head = observations[0]
    title = head["activity_name"]
    source = " ".join((head.get("source") or "").split())
    labels = [title, *(o.get("concept") for o in observations)]
    edc = all(permits_edc_review(o) for o in observations)
    if (not edc and not (_refs(head.get("route_evidence")) and _SCOPE.fullmatch(source))):
        return []
    if (_versions([title]) != {"1.1"} or _versions(labels) != {"1.1"}
            or any(_RECIST_CONFLICT.search(s) for s in labels if isinstance(s, str))
            or not re.search(r"\blesions?\b", title, re.I)
            or not re.search(r"\bidentif\w*\s+and\s+measur\w*\b", title, re.I)):
        return []
    roles = {}
    for oid, form in forms.items():
        if role := _catalogue_group(form):
            if role in roles:
                return []  # no deterministic tie-breaking over alternatives
            roles[role] = oid, form
    if roles.keys() != {"identified", "new", "target", "non_target"}:
        return []
    # A criterion asserts a family of possible collection forms. Do not infer
    # a LOGS axis or patient eligibility from bundle membership.
    return [Hypothesis(oid, "v2_lesion_bundle", not edc,
                       _refs(form.get("evidence")), scheduled_only=True)
            for oid, form in roles.values()]


def decisions(observations, forms, components, compatible):
    if not observations or any(not _affirmative(ob.get(k) or "") for ob in observations
            for k in ("activity_name", "concept", "description", "condition")):
        return []
    for feature, finder in (("lesion_bundle", _lesion_group), ("lab_route", _lab_group)):
        if feature in components and (matches := finder(observations, forms)):
            return matches
    return _field_group(observations, forms, compatible) if "field_coverage" in components else []


def no_bc_destination_compatible(ob, form, activity_category):
    """Negative guards only; category/domain does not authorize a match."""
    if ob.get("concept_id"):
        return True
    title = _phrase(ob["activity_name"])
    domain = form["domain_key"]
    if _CLINICAL_CATEGORY.fullmatch(activity_category or ""):
        if _DISPENSING.search(title) and not _EXPOSURE.search(title):
            return domain == "da"
        if _EXPOSURE.search(title) and not _DISPENSING.search(title):
            return domain == "ex"
        return domain in {"da", "ex"}
    if re.search(r"\bevent details\b", title) and domain not in {"ae", "ce"}:
        return False
    if re.search(r"\b(?:subsequent|post study)\b", title) and re.search(r"\b(?:prior|history)\b", form["title_key"]):
        return False
    return True
