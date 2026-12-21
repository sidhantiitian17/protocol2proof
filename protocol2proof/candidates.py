"""Small, deterministic catalogue search. Scores prioritize a human's reading queue."""
from collections import Counter
from math import log
from functools import lru_cache
import re


def make_index(items, words):
    """One vote per form for inverse document frequency, not one per field."""
    records, vocab = [], {}
    for row in items:
        oid = row.get('form_oid')
        if not oid or not row.get('form_name') or not row.get('evidence'):
            continue
        fields = tuple(words(row.get(k)) for k in ('form_name','form_keywords','form_description','question'))
        records.append((oid, row, fields))
        vocab.setdefault(oid,set()).update(*fields)
    freq = Counter(t for terms in vocab.values() for t in terms)
    return records, {t:1+log((1+len(vocab))/(1+n)) for t,n in freq.items()}


def search(index, direct, description, allowed, evidence):
    """Summed IDF on cited catalogue terms. No field, form assignment or clinical code is inferred."""
    records, idf = index
    if not direct:
        return []
    by_oid = {}
    for oid,row,(name,aliases,desc,question) in records:
        title_terms = direct & (name | aliases)
        other_terms = direct & (desc | question)
        if not title_terms and len(other_terms)<2:
            continue
        if not allowed(row):
            continue
        score = sum(idf[t] * (3 if t in name else 2) for t in title_terms)
        score += sum(idf[t] * .6 for t in other_terms-title_terms)
        extra = description & (name | aliases)
        score += .3*sum(idf[t] for t in extra-direct)
        shared = sorted(title_terms|other_terms)
        rank = (round(score,4),str(row.get('id') or ''))
        if oid not in by_oid or rank>by_oid[oid][0]:
            by_oid[oid]=(rank,dict(form_oid=oid,form_name=row['form_name'],shared_terms=shared,
                         retrieval_score=rank[0],rank_basis='IDF-weighted catalogue term overlap; review hint only',
                         evidence=evidence(row)))
    return [c for _,(_,c) in sorted(by_oid.items(),key=lambda p:(-p[1][0][0],p[0]))[:3]]

@lru_cache(maxsize=8192)
def _phrase(text):
    return " ".join(re.findall(r"[^\W_]+", (text or "").casefold()))


def excluded_activity(ob):
    """Explicit exclusion wording is a review condition, not a positive match."""
    text = " ".join(str(ob.get(k) or "") for k in ("concept", "activity_name"))
    return bool(re.search(r"\b(?:do not|must not|should not|not (?:performed|required|collected|indicated)|without|omit(?:ted)?)\b", text, re.I))


@lru_cache(maxsize=4096)
def _declared_aliases(text):
    return frozenset(filter(None, (_phrase(a) for a in re.split(r"[;,|]", text or ""))))


def explicit_form_reason(ob, row, informative_terms):
    """Recognize a literal title or sourced complete alias, not untyped keyword similarity."""
    labels = {_phrase(ob.get(k)) for k in ("concept", "activity_name")} - {""}
    title = _phrase(row.get("form_name"))
    if (title and len(informative_terms) >= 2
            and any(f" {title} " in f" {q} " for q in labels)):
        return "literal multiword catalogue title in source"
    domain = _phrase(ob.get("domain"))
    if not domain or domain != _phrase(row.get("form_domain")):
        return None
    aliases = labels & _declared_aliases(row.get("form_keywords"))
    if any(len(a.split()) >= 2 or (3 <= len(a) <= 10 and
            any(a == str(ob.get(k) or "").strip().casefold() and str(ob.get(k) or "").strip().isupper()
                for k in ("concept", "activity_name"))) for a in aliases):
        return "literal catalogue alias with matching source and form domains"
    return None

# Version markers must be explicit: unrelated visit numbers and score bounds are not instrument editions.
_EDITION = re.compile(r"\b(?:editions?|versions?|ver\.?)\s*(\d+(?:\.\d+)*)(?:\s*(?:[-–—]|to)\s*(\d+(?:\.\d+)*))?", re.I)


@lru_cache(maxsize=4096)
def editions(text):
    return frozenset(v for m in _EDITION.finditer(text or "") for v in m.groups() if v)


def alternatives_in_scope(ob):
    labels = (ob.get("activity_name") or "", ob.get("concept") or "")
    return any(re.search(r"\beither\b.+?\bor\b", label, re.I) or
               len(editions(label)) > 1 for label in labels)

def sourced_aliases(ob):
    """Only names explicitly supplied for this biomedical concept, not model expansions."""
    return [s for s in ob.get("concept_synonyms",[]) if isinstance(s,dict) and
            isinstance(s.get("label"),str) and isinstance(s.get("evidence"),list) and
            any(isinstance(x,str) and x for x in s["evidence"]) and
            not excluded_activity({"concept":s["label"]}) and not alternatives_in_scope({"concept":s["label"]})]


_TYPES = {"decimal":"real","float":"real","integer":"integer","date":"date","time":"time",
          "datetime":"datetime","text":"text","string":"text","codelist":"codelist"}


def typed_form_support(ob, row, words, aliases, properties):
    """Exact sourced name + domain can propose a form. Property compatibility only queues a review."""
    domain = _phrase(ob.get("domain"))
    if not domain or domain != _phrase(row.get("form_domain")):
        return None,None
    title=_phrase(row.get("form_name"))
    for a in aliases:
        phrase=_phrase(a["label"])
        if (len(words(a["label"])) >= 2 or re.fullmatch(r"[A-Z][A-Z0-9]{2,9}",a["label"])) and phrase in _declared_aliases(row.get("form_keywords")):
            return "literal sourced concept synonym matches same-domain complete catalogue keyword",a["evidence"]
        if (len(words(a["label"])) >= 2 and phrase == title):
            return "literal sourced concept synonym matches same-domain catalogue title",a["evidence"]
    field_type=_TYPES.get(_phrase(row.get("data_type_raw")))
    ptr=(row.get("field_metadata_evidence") or {}).get("data_type_raw")
    if not field_type or not isinstance(ptr,str) or not ptr:
        return None,None
    field_label=_phrase(row.get("concept"))
    for p in properties:
        if (p["type"] == field_type and field_label in p["labels"]):
            return "exact property-role label plus compatible datatype; review hint only",p["evidence"]
    return None,None


def property_signatures(ob,words):
    out=[]
    for prop in ob.get("concept_properties",[]):
        if not isinstance(prop,dict) or prop.get("enabled") is not True or not prop.get("evidence"):
            continue
        datatype=_TYPES.get(_phrase(prop.get("datatype")))
        labels={_phrase(s) for s in (prop.get("label"),prop.get("name")) if
                isinstance(s,str) and len(words(s)) >= 2}
        if labels and datatype:
            out.append(dict(labels=labels,type=datatype,evidence=prop["evidence"]))
    return out


# A small evidence-based recovery channel for the review queue only. These transformations
# never feed the strict form/field matcher, and never create sponsor identifiers.
@lru_cache(maxsize=8192)
def _word_sequence(text):
    def canonical(token):
        t=token.casefold().replace("isation","ization")
        if len(t)>5 and t.endswith("ies"): return t[:-3]+"y"
        if len(t)>4 and t.endswith("s") and not t.endswith(("ss","us","is","ous")): return t[:-1]
        return t
    return tuple(canonical(t) for t in re.findall(r"[^\W_]+",text or ""))


def _contains_phrase(longer,part):
    return bool(part) and any(longer[i:i+len(part)]==part for i in range(len(longer)-len(part)+1))


@lru_cache(maxsize=4096)
def _affirmative_clauses(text):
    # Conservative English-only scope. Reject an entire sentence containing a guard or contrast
    # rather than pretend a local phrase has unconditional force. Plain mentions cannot qualify.
    clauses=[]
    for sentence in re.split(r"[.!?;\n]",text or ""):
        if re.search(r"\b(?:not|no|never|without|omit\w*|unless|if|may|might|either|instead|rather|previous\w*|historical\w*|exclude\w*)\b",sentence,re.I):
            continue
        match=re.search(r"\b(?:collect|measure|record|administer|obtain|perform|complete|document)\b",sentence,re.I)
        if match: clauses.append(sentence[match.end():])
    return tuple(clauses)


@lru_cache(maxsize=4096)
def _catalogue_phrases(title,keywords):
    return tuple(v.strip() for v in [title or "",*re.split(r"[;,|]",keywords or "")] if v.strip())


def grounded_text_hint(ob,row,words):
    labels=(ob.get("concept") or "",ob.get("activity_name") or "")
    domain=bool(_phrase(ob.get("domain"))) and _phrase(ob.get("domain"))==_phrase(row.get("form_domain"))
    description_refs=ob.get("description_evidence") or []
    positives=_affirmative_clauses(ob.get("description")) if description_refs else ()
    for label in _catalogue_phrases(row.get("form_name"),row.get("form_keywords")):
        terms=words(label)
        if not terms: continue
        acronym=bool(re.fullmatch(r"[A-Z][A-Z0-9]{2,8}",label)) and domain
        target=_word_sequence(label)
        if len(terms)<2 and not acronym: continue
        for sentence in positives:
            if _contains_phrase(_word_sequence(sentence),target) and (not acronym or re.search(r"(?<!\w)"+re.escape(label)+r"(?!\w)",sentence)):
                return dict(rank_basis="affirmative catalogue phrase in sourced protocol description; review hint only",
                            shared_terms=sorted(terms),query_support=description_refs)
        if len(terms)>=2 and any(_contains_phrase(_word_sequence(s),target) and
                " "+_phrase(label)+" " not in " "+_phrase(s)+" " for s in labels):
            return dict(rank_basis="spelling-equivalent source and catalogue term; review hint only",
                        shared_terms=sorted(terms),query_support=[])
    return None
