"""Non-selecting, source-only form considerations. No reference or sponsor predictions input.

The input contract is one normalized ledger from load_protocol and a normalized library.
The output records independent protocol/catalogue agreement on identity, not use.
"""
from collections import defaultdict
import re

from .candidates import alternatives_in_scope, excluded_activity, sourced_aliases, _TYPES
from .collection import _compatible_proposal
from .scope_schema import study_scope_matches, supported_scope_keys
from .semantic_forms import _properties, _ADMIN

SCOPE=('id','design_id','timeline_id','instance_id','encounter_id','activity_id')
def _text(s):
    return ' '.join(s.casefold().split()) if isinstance(s,str) else ''

def _specific(s):
    return len(s.split())>=2 and bool(set(s.split())-_ADMIN)

def _scope(ob):
    if not all(isinstance(ob.get(k),str) and ob[k].strip() for k in SCOPE) or not ob.get('evidence'):
        return False
    scopes=ob.get('condition_scopes') or []
    anchors={ob.get(k) for k in (*SCOPE[1:],'concept_id')}-{None}
    targets={ob.get(k) for k in ('activity_id','concept_id','encounter_id','instance_id')}-{None}
    if any(not isinstance(c,dict) or not c.get('evidence') or not c.get('text')
           or not targets.intersection(c.get('applies_to') or [])
           or not set(c.get('context_ids') or [])<=anchors for c in scopes):
        return False
    return (ob.get('condition') or '')=='; '.join(c['text'] for c in scopes)

def build_form_considerations(ledger,library):
    """No LOGS expansion; one witness for a particular form and a particular occurrence."""
    rows=[]
    titles,properties,log_forms=defaultdict(list),defaultdict(list),defaultdict(list)
    for item in library.get('collection',[]):
        if not item.get('evidence') or not supported_scope_keys(item) or not study_scope_matches(item,ledger):
            continue
        if item.get('is_log') is True: log_forms[item.get('form_oid')].append(item)
        title=_text(item.get('form_name'))
        if _specific(title):
            titles[title].append(item)
        dt=_TYPES.get(_text(item.get('data_type_raw')))
        if dt and (item.get('field_metadata_evidence') or {}).get('data_type_raw'):
            properties[_text(item.get('concept')),dt].append(item)
    for ob in ledger.get('obligations',[]):
        if not _scope(ob) or excluded_activity(ob) or alternatives_in_scope(ob):
            continue
        def eligible(f):
            return (_compatible_proposal(ob,f)
                    and all(not f.get(k) or ob.get(k) for k in ('specimen','unit','test_code','purpose','modality','timing'))
                    and (not f.get('form_domain') or not ob.get('domain') or _text(f['form_domain'])==_text(ob['domain'])))
        named={}
        for label,refs in [(ob.get(k),ob['evidence']) for k in ('activity_name','concept')]+[
                (s['label'],s['evidence']) for s in sourced_aliases(ob)]:
            for f in titles.get(_text(label),()):
                if eligible(f):
                    named.setdefault(f['form_oid'],(refs,f['evidence']))
        typed=defaultdict(list)
        if ob.get('domain'):
            for (_,dt),p in _properties(ob).items():
                matched=[f for f in properties.get((_text(p['label']),dt),()) if eligible(f)
                         and _text(ob['domain'])==_text(f.get('form_domain')) and f.get('field_oid') and f.get('id')]
                if len(matched)!=1:
                    continue
                f=matched[0]
                typed[f['form_oid']].append(dict(property_id=p['id'],field_oid=f['field_oid'],
                    library_id=f['id'],property_evidence=p['evidence'],field_evidence=f['evidence'],
                    datatype_evidence=f['field_metadata_evidence']['data_type_raw']))
        typed={k:w for k,w in typed.items() if len({p['property_id'] for p in w})>=2
               and len({p['field_oid'] for p in w})==len(w)==len({p['property_id'] for p in w})}
        ids=sorted(set(named)|set(typed))
        for oid in ids:
            props=typed.get(oid,[])
            source,cat=named.get(oid,([],[]))
            src_refs=set(source)|set(ob['evidence'])|set(ob.get('route_evidence') or [])
            for sc in ob.get('condition_scopes') or []:src_refs.update(sc['evidence'])
            cat_refs=set(cat)
            for w in props:
                src_refs.update(w['property_evidence']); cat_refs.update([*w['field_evidence'],w['datatype_evidence']])
            log_reason='not_asserted'
            if ob.get('description_evidence') and re.search(
                r'\bevent[- ]driven\b|\bongoing log\b',ob.get('description') or '',re.I):
                src_refs.update(ob['description_evidence'])
                declarations=[f for f in log_forms.get(oid,()) if eligible(f)]
                log_reason='log_capability_only' if declarations else 'unsupported_log_channel'
                if declarations: cat_refs.update(declarations[0]['evidence'])
            route=_text(ob.get('route'))
            if not ob.get('route_evidence') or route in ('','unknown'): reason='route_unverified'
            elif route not in ('edc','both'):reason='non_edc_route'
            elif len(ids)>1:reason='ambiguous_form_identity'
            else:reason='source_identity_only_usage_unverified'
            rows.append(dict(**{k:ob[k] for k in SCOPE[1:]},obligation_id=ob['id'],form_oid=oid,
                condition=ob.get('condition'),condition_scopes=ob.get('condition_scopes') or [],
                identity_basis=('exact_source_catalogue_title' if oid in named else 'two_unique_typed_properties'),
                source_evidence=sorted(src_refs),catalogue_evidence=sorted(cat_refs),
                evidence=sorted(src_refs|cat_refs),property_witnesses=props,reason=reason,log_axis_reason=log_reason,
                review_candidate=reason in {'ambiguous_form_identity','source_identity_only_usage_unverified'},
                review_state='pending',study_applicable=False,clinical_signoff=False))
    return dict(schema='form-considerations/1',study_id=ledger.get('study_id'),version=ledger.get('version'),rows=rows)

def append_decision_witnesses(trace, emitted, ledger, library):
    """Append only independent nonselected evidence; never override/duplicate selector refusals."""
    from .ingest import _route
    existing={(oid,axis,w["obligation_id"]) for (oid,axis),ws in trace.items() for w in ws}
    obs={ob["id"]:ob for ob in ledger.get("obligations",[]) if ob.get("id")}
    for candidate in build_form_considerations(ledger,library)["rows"]:
        oid,axis,obid=(candidate[k] for k in ("form_oid","encounter_id","obligation_id"))
        key=(oid,axis,obid)
        if (oid,axis) in emitted or key in existing: continue
        ob=obs[obid]
        if not ob.get("route_evidence"): continue
        reason=candidate["reason"]
        # Contradictory synthetic/malformed route declarations are not independent veto evidence.
        if reason=="non_edc_route" and _route(ob.get("source"))!="vendor": continue
        if reason=="route_unverified" and (not ob.get("source") or _route(ob["source"])!="unknown"): continue
        if re.search(r"\b(?:not|never|without|instead of|neither)\b", " ".join(
             ob.get(k) or "" for k in ("activity_name","concept","description","condition")),re.I): continue
        if reason in ("non_edc_route","route_unverified"):
            code="EXPLICIT_NON_EDC_ROUTE" if reason=="non_edc_route" else "UNRESOLVED_SOURCE_ROUTE"
            summary="Independent form-identity witness at this occurrence; its source route cannot authorize EDC use."
        elif candidate["identity_basis"]=="two_unique_typed_properties":
            code="NONSELECTED_TYPED_FORM_WITNESS"
            summary="Two distinct source-to-field property agreements at this occurrence; not emitted by the frozen selector."
        else:
            code="NONSELECTED_EXACT_FORM_TITLE"
            summary="Exact source-to-catalogue title witness at this occurrence; not emitted by the frozen selector."
        witness={k:candidate[k] for k in ("design_id","timeline_id","instance_id","activity_id","condition",
            "condition_scopes","obligation_id","source_evidence","catalogue_evidence","identity_basis",
            "property_witnesses","clinical_signoff","log_axis_reason")}
        witness.update(reason_code=code,reason=summary,trace_kind="independent_identity_diagnostic",
                       concept_id=ob.get("concept_id"),source_encounter_id=axis,score=None,contenders=[])
        trace[(oid,axis)].append(witness)
        existing.add(key)
