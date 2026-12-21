"""Review-only named-form witnesses; an identity is never a visit usage or item assignment."""
from .scope_schema import collectable_role

from functools import lru_cache
import re
from .candidates import _catalogue_phrases, _word_sequence, _contains_phrase, sourced_aliases, alternatives_in_scope

_GENERIC = frozenset("baseline result assessment form test study clinical sample collection status dose treatment procedure level safety screening administration examination visit completion review data field participant date time prior concomitant standard local central laboratory primary secondary endpoint".split())
_CONTRAST = re.compile(r"\b(?:not|no|without|versus|vs|either|instead|omit\w*)\b",re.I)

@lru_cache(maxsize=4096)
def _vocabulary(title, keywords):
    entries=[]
    for i,raw in enumerate(_catalogue_phrases(title,keywords)):
        seq=_word_sequence(raw)
        acronym=bool(re.fullmatch(r'[A-Z][A-Z0-9-]{1,9}',raw))
        if (len(seq)>=2 and set(seq)-_GENERIC) or acronym or (i==0 and seq and len(seq[0])>=5 and set(seq)-_GENERIC):
            entries.append((raw,seq,acronym,'catalogue_title' if i==0 else 'catalogue_keyword'))
    return entries

def candidate_identity(ob, compatible_rows):
    """Only compare within an explicit source domain; retain exact-case acronyms.

    Distinct matching forms are ambiguous even when a domain or keyword is rare.
    A caller must also filter row-level clinical constraints for this obligation.
    """
    domain=str(ob.get('domain') or '').strip().casefold()
    if domain in {'unknown','c17649','n/a'} or str(ob.get('route') or '').casefold() not in {'edc','both'} or not ob.get('evidence'):
        return None
    base=[s for s in (ob.get('concept'),ob.get('activity_name')) if s]
    if alternatives_in_scope(ob) or any(_CONTRAST.search(s) for s in base):return None
    if ob.get('description_evidence') and _CONTRAST.search(ob.get('description') or ''):return None
    source=[(s,()) for s in base]+[(s['label'],s['evidence']) for s in sourced_aliases(ob)]
    groups={}
    for row in compatible_rows:
        if (domain and str(row.get('form_domain') or '').strip().casefold()!=domain or not row.get('evidence') or not row.get('form_oid') or
                not collectable_role(row) or
                str(row.get('route') or '').casefold() not in {'edc','both'}): continue
        key=(row['form_oid'],row.get('form_name'),row.get('form_keywords'))
        if key not in groups or str(row.get('id'))<str(groups[key].get('id')): groups[key]=row
    result={}
    for (oid,title,keywords),row in groups.items():
        for phrase,seq,acronym,kind in _vocabulary(title,keywords):
            for label,refs in source:
                label_words=_word_sequence(label)
                if (not domain or (len(seq)==1 and not acronym)) and (kind!='catalogue_title' or label_words!=seq or refs):continue
                if not _contains_phrase(label_words,seq):continue
                if acronym and not re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',label):continue
                rank=(len(seq),kind=='catalogue_title',not refs,phrase)
                if oid not in result or rank>result[oid][0]:
                    result[oid]=(rank,row,kind,phrase,refs)
    if len(result)!=1:return None
    _,row,kind,phrase,refs=next(iter(result.values()))
    # Event/conditional evidence stays a qualifier, never consent to a LOGS row.
    event=bool(ob.get('description_evidence') and re.search(r'\bevent[- ]driven\b',ob.get('description') or '',re.I))
    conditional=bool(ob.get('condition'))
    usage=('conditional_event' if conditional and event else 'conditional' if conditional else 'event_mentioned' if event else 'unspecified')
    return dict(form_oid=row['form_oid'],form_name=row['form_name'],rank_basis='unique catalogue identity in source; review only',
                source_identity=dict(kind=kind,phrase=phrase,domain_basis='same_domain' if domain else 'domain_not_supplied',usage=usage,assignment='review_only'),
                evidence=sorted(row['evidence']),shared_terms=sorted(set(_word_sequence(phrase))),query_support=sorted(set(refs)))
