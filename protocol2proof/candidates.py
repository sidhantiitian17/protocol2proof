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
