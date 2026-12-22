"""Source-bound eCRF form nominations for activities without a biomedical concept.

An evidence class is not a score, a sponsor identifier, an applicability edge,
or patient-level clinical approval. Output is always a research Pending item.
"""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
import re

from .candidate_scope import permits_edc_review
from .recall_matcher import _domain, _row_values
from .recall_v2 import no_bc_destination_compatible
from .reconcile import _entries, _norm, _open, _tables

_SECTION = re.compile(r"[1-9]\d*(?:\.\d+){1,5}")
_HEADING = re.compile(r"(?P<part>[1-9]\d*(?:\.\d+){0,5})\.?[ \t]+\S.*")
_STYLE = re.compile(r"Heading (?P<rank>[1-9])", re.I)
_SCOPE = re.compile(
    r"\b(?:no|not|never|without|except|conditional\w*|unless|if|only|rather|"
    r"alternativ\w*|optional\w*|omit\w*|exclude\w*|versus|instead|"
    r"cancell?ed|discontinued|neither|either|may|might|as needed|as applicable|"
    r"eligib\w*|cohort|subgroup|population|other activity|previous activity|or)\b", re.I)
_FORM = re.compile(r"\bforms?\b", re.I)
_DESTINATION = r"(?:on|in|using|via) (?:the )?(?P<target>[^;:.!?]{2,125}) form\.?"
_IMPERATIVE = re.compile(
    r"(?:record|capture|document|enter|report|collect) " + _DESTINATION, re.I)
_STATEMENT = re.compile(
    r"(?:the )?(?P<subject>[^;:.!?]{2,160}?) (?:is|are) "
    r"(?:recorded|captured|documented|entered|reported|collected) " + _DESTINATION, re.I)

_NEGATIVE_STATEMENT = re.compile(
    r"(?:the )?(?P<subject>[^;:.!?]{2,160}?) (?:is|are) (?:not|never) "
    r"(?:recorded|captured|documented|entered|reported|collected) " + _DESTINATION, re.I)
_FORWARD_SCOPE = re.compile(
    r"^(?:the following|these procedures|the procedures below|this section|the next paragraph)\b", re.I)

_GENERIC_WORDS = frozenset(
    "clinical protocol study trial subject participant patient data entry assessment observation tests test "
    "form electronic edc crf case report review record records tracking worksheet log checklist standard "
    "measurement measure registration survey summary check details tracking generic visit procedure procedures "
    "baseline screening status information current previous administrative generic management collection "
    "the a an of for on in with and or to other info unspecified".split())
# Closed negative guards. Shared words such as dosing or history cannot
# turn a radically different treatment/subject scope into compatible evidence.
_SEMANTIC_SCOPES = (
    re.compile(r"\b(?:gene therapy|gene transfer|gene editing|viral vector|transgene)\b"),
    re.compile(r"\b(?:family history|familial history|pedigree)\b"),
    re.compile(r"\b(?:prior|previous|historical|history)\b"),
)
_HEADING_SCOPES = (*_SEMANTIC_SCOPES,
    re.compile(r"\b(?:pa?ediatric|child(?:ren)?|adolescent(?:s)?|neonat\w*)\b"),
    re.compile(r"\b(?:adult(?:s)?|geriatric|older adult(?:s)?)\b"),
    re.compile(r"\b(?:women|female(?:s)?|pregnan\w*)\b"),
    re.compile(r"\b(?:men|male(?:s)?)\b"),
    re.compile(r"\b(?:post study|post-study|follow-up|follow up)\b"),
)


@dataclass(frozen=True)
class _VerifiedParagraph:
    study: str
    version: str
    design_id: str
    activity_id: str
    activity_name: str
    section: str
    target: str
    evidence: str
    conflicted: bool = False
    context: tuple = ()


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _refs(value):
    return tuple(value) if isinstance(value, (tuple, list)) and all(map(_text, value)) else ()


def _facet(ob, key):
    entry = (ob.get("source_facets") or {}).get(key)
    if (isinstance(entry, dict) and entry.get("status") == "declared"
            and _text(entry.get("value")) and _refs(entry.get("evidence"))):
        return entry["value"].strip(), _refs(entry.get("evidence"))
    return None, ()


def _form_title(text):
    return _norm(text).removesuffix(" form").strip()


def _specific(text):
    if not _text(text):
        return False
    words = re.findall(r"[^\W_]+", _norm(text))
    return len(words) >= 2 and bool(set(words) - _GENERIC_WORDS)


def _assignment(text, activity, *, description=False):
    """Recognize one complete bounded positive assignment or nothing."""
    if not _text(text) or len(text)>360 or _SCOPE.search(text):
        return None
    text = _norm(text)
    m = _STATEMENT.fullmatch(text)
    if m:
        if m["subject"] != _norm(activity):
            return None
    elif description:
        m = _IMPERATIVE.fullmatch(text)
    if not m or not _specific(m["target"]):
        return None
    return _form_title(m["target"])


def read_m11_paragraphs(docx_bytes, ledger):
    """Read only caller-provided original DOCX bytes, not mention-only summaries.

    Match the cover study/version and Appendix USDM activity identity before
    interpreting a standalone active assignment in its exact numbered section.
    Unknown styles, section aliases, and a repeated heading cannot bind.
    """
    if not isinstance(docx_bytes, bytes):
        raise ValueError("expected raw selected M11 DOCX bytes")
    if not isinstance(ledger, Mapping) or not all(_text(ledger.get(k)) for k in ("study_id","version")):
        raise ValueError("normalized selected study/version ledger required")
    doc, digest = _open(docx_bytes)
    activities, _, identity = _entries(_tables(doc))
    study, version = ledger["study_id"], ledger["version"]
    if (identity.get("sponsor protocol identifier") != {_norm(study)}
            or identity.get("version number") != {_norm(version)}):
        return ()
    scope = defaultdict(set)
    for ob in ledger.get("obligations", ()):
        if ob.get("concept_id") is not None:
            continue
        aid, name, design_id = (ob.get(k) for k in ("activity_id","activity_name","design_id"))
        section, _ = _facet(ob, "m11_section")
        if (not all(map(_text, (aid, name, design_id, section))) or not _SECTION.fullmatch(section)
                or activities.get(_norm(aid)) != {aid} or activities.get(_norm(name)) != {aid}):
            continue
        scope[_norm(name)].add((design_id, aid, name, section))

    # Capture the scope before accepting an affirmative statement. Heading
    # levels and numbers jointly delimit a section; a separate sibling must
    # not inherit the previous sibling's exclusions.
    def loc(index):
        return f"m11:{digest}/paragraph:{index}"

    def named(text, label):
        return bool(re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text))

    path = []
    blocks = []
    counts = defaultdict(int)
    block = None
    for idx, paragraph in enumerate(doc.paragraphs, 1):
        text = paragraph.text.strip()
        style = _STYLE.fullmatch(paragraph.style.name or "")
        if style:
            rank = int(style["rank"])
            path = [h for h in path if h[0] < rank]
            m = _HEADING.fullmatch(text)
            section = m["part"] if m else None
            path.append((rank, section, text, idx))
            if section:
                counts[section] += 1
                block = (section, tuple(path), [])
                blocks.append(block)
            else:
                block = None
        elif block and text:
            block[2].append((idx, _norm(text)))

    found = []
    for section, headings, body in blocks:
        for label, matches in scope.items():
            if len(matches) != 1:
                continue
            design_id, aid, name, expected = next(iter(matches))
            if section != expected:
                continue
            heading_context = tuple(loc(i) for _,num,heading,i in headings
                if (not num or (num != section and not section.startswith(num+".")) or _SCOPE.search(heading)
                    or any(p.search(_norm(heading)) and not p.search(label) for p in _HEADING_SCOPES)))
            for idx, text in body:
                m = _NEGATIVE_STATEMENT.fullmatch(text)
                bound_negative = bool(m and m["subject"] == label)
                # Other explicit same-activity prohibitions or exclusions also
                # defeat a lower-ranked exact-title fallback in this section.
                if (bound_negative or (_SCOPE.search(text) and named(text,label)
                        and re.search(r"\b(?:do not|never|not|without|exclude|only|unless|if)\b",text))):
                    found.append(_VerifiedParagraph(study, version, design_id, aid, name,
                        section, _form_title(m["target"]) if bound_negative else "", loc(idx), True))
                    continue
                target = _assignment(text, name)
                if not target:
                    continue
                context = list(heading_context)
                if counts[section] != 1:
                    context.append(loc(headings[-1][3]))
                for j, paragraph in body:
                    if j == idx or not _SCOPE.search(paragraph):
                        continue
                    if (j < idx and _FORWARD_SCOPE.match(paragraph)) or named(paragraph, target + " form"):
                        context.append(loc(j))
                found.append(_VerifiedParagraph(study, version, design_id, aid, name, section, target,
                                 loc(idx), bool(context), tuple(sorted(set(context)))))
    return tuple(found)


def _compatible(ob, form, title, activity_name):
    if (form.get("route") == "vendor" or _SCOPE.search(title)
            or not permits_edc_review(ob, {"form_name": form["name"], "specimen":form.get("specimen")})):
        return False
    domain = _domain(ob.get("domain"))
    if domain and domain != form["domain_key"]:
        return False
    category, _ = _facet(ob, "activity_category")
    if not no_bc_destination_compatible(ob, form, category):
        return False
    name = _norm(activity_name)
    return not any(p.search(title) and not p.search(name) for p in _SEMANTIC_SCOPES)


def nominate_no_bc(obligation, forms, *, study, version, paragraphs=()):
    """Return at most one study-local Pending research item, without a cell list.

    Verified title identity and the two explicit assignment channels are
    separately labeled. No qualifier dropping, alias guessing, inferred
    sponsor IDs, fuzzy ranking, or fallback from a documented contradiction.
    """
    if not _text(study) or not _text(version):
        raise ValueError("selected study/version must be explicit")
    ob = obligation
    if (not isinstance(ob, Mapping) or ob.get("concept_id") is not None
            or not all(_text(ob.get(k)) for k in ("activity_id","activity_name","design_id"))
            or not _refs(ob.get("evidence"))
            or any(k in ob and ob[k] != v for k,v in (("study",study),("study_id",study),("version",version)))):
        return []
    name, source = ob["activity_name"], _refs(ob.get("evidence"))
    description = ob.get("description") or ""
    section, section_refs = _facet(ob, "m11_section")

    def result(reason, extra=(), *, oid=None, evidence_class="orphan", classes=()):
        return [dict(study=study, version=version, design_id=ob["design_id"], activity_id=ob["activity_id"],
                     form_oid=oid, reason=reason, evidence_class=evidence_class, evidence_classes=list(classes),
                     status="pending", review_only=True, clinical_signoff=False,
                     evidence=sorted(set(source + _refs(ob.get("route_evidence")) + tuple(extra))))]

    if not permits_edc_review(ob):
        return result("collection_route_unverified")
    if (_SCOPE.search(name) or ob.get("condition") or ob.get("condition_scopes")
            or not isinstance(description, str) or _SCOPE.search(description)):
        return result("conditional_or_excluded_scope", _refs(ob.get("description_evidence")))
    claimed = defaultdict(list)
    if description and _FORM.search(description):
        desc_refs = _refs(ob.get("description_evidence"))
        target = _assignment(description, name, description=True)
        if not target or not desc_refs:
            return result("unverified_description_scope", desc_refs)
        claimed[target].append(("bound_usdm_description", desc_refs))
    conflicts = []
    for paragraph in paragraphs:
        if (isinstance(paragraph, _VerifiedParagraph) and _text(section) and
            (paragraph.study, paragraph.version, paragraph.design_id, paragraph.activity_id,
             paragraph.activity_name, paragraph.section) == (study,version,ob["design_id"],
                 ob["activity_id"], name, section)):
            if paragraph.conflicted:
                conflicts.extend((*section_refs, paragraph.evidence, *paragraph.context))
            else:
                claimed[paragraph.target].append(("bound_m11_assignment", (*section_refs, paragraph.evidence)))
    if conflicts:
        return result("documented_scope_conflict", conflicts)
    if len(claimed)>1:
        return result("conflicting_documented_forms", [r for v in claimed.values() for _,refs in v for r in refs])
    if claimed:
        title, accepted = next(iter(claimed.items()))
    elif _specific(name):
        title, accepted = _form_title(name), [("exact_source_title", ())]
    else:
        return result("no_distinct_source_title")
    extra = [r for _,refs in accepted for r in refs]
    candidates = [(oid,form) for oid,form in _row_values(forms).items() if _form_title(form["name"]) == title]
    if len(candidates)>1:
        return result("ambiguous_exact_form", extra)
    if not candidates:
        return result("no_documented_catalogue_match", extra)
    oid, form = candidates[0]
    cited = _refs(form.get("evidence"))
    if not cited or not _compatible(ob, form, title, name):
        return result("incompatible_or_uncited_destination", extra + list(cited))
    classes = tuple(k for k in ("bound_m11_assignment","bound_usdm_description","exact_source_title")
                    if any(a==k for a,_ in accepted))
    return result("cited_review_nomination", (*extra, *cited), oid=oid,
                  evidence_class=classes[0], classes=classes)
