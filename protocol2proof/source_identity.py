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

# A narrow, auditable retrieval rule. Do not translate, drop a semantically
# meaningful term, or treat arbitrary co-occurrence as clinical applicability.
_DISQUALIFY = re.compile(
    r"(?i)\b(?:no|not|non|never|without|omit\w*|exclud\w*|except|contraindicat\w*|"
    r"instead|rather|if|unless|optional|may|might|possibly|possible|versus|vs|either|"
    r"alternative|avoid\w*|only|unavailable|unrelated)\b"
)

_OTHER_DESTINATION=re.compile(
    r"(?i)\b(?:elsewhere|separate|different|another|external|instead|formerly|discontinued|"
    r"obsolete|deprecated|superseded|refer\w*|routed?|transferred?|belongs?)\b"
)
_NOMINAL=frozenset(_word_sequence("serial periodic repeated measure measurement reading observation series value recording record"))


@lru_cache(maxsize=16384)
def _qualified_shape(label,title):
    """Only one *internal* qualifier; no dropping/reshuffling names or negation."""
    if not title or _DISQUALIFY.search(label): return None
    q,t=_word_sequence(label),_word_sequence(title)
    if len(t)<2 or len(q)!=len(t)+1 or not (set(t)-_GENERIC-{"of","the","and","or","up","follow"}):
        return None
    for i in range(1,len(q)-1):
        m=q[i]
        if (m.isalpha() and len(m)>=3 and m not in {"and","nor","for","but","the","or","via","per"}
                and q[:i]+q[i+1:]==t): return m,(q[i-1:i+1],q[i:i+2]),q
    return None


def _qualified_proof(shape,row):
    """A closed nominal descriptor or a structured exact field label, not free prose."""
    modifier,pairs,query=shape
    desc=row.get("form_description") or ""
    if _DISQUALIFY.search(desc) or _OTHER_DESTINATION.search(desc): return None
    field=_word_sequence(row.get("concept"))
    if row.get("field_oid") and row.get("id") and field in pairs:
        return modifier," ".join(field),"catalogue_field_label"
    # Whole phrase, not first matching clause. Other unhandled words/clauses
    # could delegate collection or invalidate the mention: abstain.
    words=_word_sequence(desc.strip().rstrip("."))
    if not words or not set(words)<=set(query)|_NOMINAL or len(words)>len(query)+3: return None
    for pair in pairs:
        if _contains_phrase(words,pair): return modifier," ".join(pair),"short_nominal_description"
    return None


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
    groups={}; members={}
    for row in compatible_rows:
        if (domain and str(row.get('form_domain') or '').strip().casefold()!=domain or not row.get('evidence') or not row.get('form_oid') or
                not collectable_role(row) or
                str(row.get('route') or '').casefold() not in {'edc','both'}): continue
        key=(row['form_oid'],row.get('form_name'),row.get('form_keywords'))
        members.setdefault(key,[]).append(row)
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
    # Only direct cited names can use the internal-qualifier channel when no
    # source domain exists. Add its candidate to the ambiguity set; do not
    # silently override another form that the original identity rule supports.
    qualifiers={}
    for key,items in members.items():
        oid,title,_=key
        if oid in result: continue
        for label in base:
            shape=_qualified_shape(label,title)
            if shape is None: continue
            proofs=[(r,proof) for r in items if (proof:=_qualified_proof(shape,r)) is not None]
            if not proofs: continue
            row,qualifier=min(proofs,key=lambda item:(item[1][2]!="catalogue_field_label",str(item[0].get("id"))))
            qualifiers[oid]=dict(qualifiers=[qualifier[0]],descriptor_phrase=qualifier[1],descriptor_source=qualifier[2])
            result[oid]=((0,False,False,title),row,'catalogue_qualified_title',title,ob['evidence'])
            break
    if len(result)!=1:return None
    _,row,kind,phrase,refs=next(iter(result.values()))
    # Event/conditional evidence stays a qualifier, never consent to a LOGS row.
    event=bool(ob.get('description_evidence') and re.search(r'\bevent[- ]driven\b',ob.get('description') or '',re.I))
    conditional=bool(ob.get('condition'))
    usage=('conditional_event' if conditional and event else 'conditional' if conditional else 'event_mentioned' if event else 'unspecified')
    witness=qualifiers.get(row['form_oid'],{}) if kind=='catalogue_qualified_title' else {}
    basis=('complete ordered catalogue title plus a catalogue-corroborated qualifier; review only'
           if witness else 'unique catalogue identity in source; review only')
    return dict(form_oid=row['form_oid'],form_name=row['form_name'],rank_basis=basis,
                source_identity=dict(kind=kind,phrase=phrase,**witness,domain_basis='same_domain' if domain else 'domain_not_supplied',usage=usage,assignment='review_only'),
                evidence=sorted(row['evidence']),shared_terms=sorted(set(_word_sequence(phrase))),query_support=sorted(set(refs)))
