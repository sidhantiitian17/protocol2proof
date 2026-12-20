"""Small, deterministic catalogue search. Scores prioritize a human's reading queue."""
from collections import Counter
from math import log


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
