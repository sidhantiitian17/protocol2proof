"""Study-local route and axis evidence for *review suggestions* only.

A site EDC summary is not an EDC copy of the vendor's raw dataset. A form
which supports logging is not thereby assigned to every visit. Neither helper
performs identity retrieval, exports mappings or grants clinical approval.
"""
import re


def _text(value):
    return ' '.join(value.casefold().split()) if isinstance(value, str) else ''


def _citations(row, key):
    refs = row.get(key)
    if isinstance(refs, list) and refs and all(isinstance(r, str) and r.strip() for r in refs):
        return refs
    return []


_LOCAL = re.compile(r'edc\s*\(\s*(?:local|site|investigator)\s+(?:read|capture|assessment)\s*[,;]\s*'
                    r'(?:central|external)\s+(?:over[- ]?read|review|adjudication)\s*\)')
_VIDEO = re.compile(r'edc\s*;\s*video reviewed centrally\s*\(external\)')
_SUMMARY = re.compile(r'(?:[a-z][a-z0-9-]* ){1,5}(?:vendor|reader|laboratory)\s*\(external\) summary entered in edc')
_NONASSERTION = re.compile(r'\b(?:no|not|never|if|unless|except|without|neither|may|possibly|pending|'
                           r'optional|rather|instead|only if|either|or)\b')
_EXTERNAL = re.compile(r'\b(?:video|external|central(?:ly)?|vendor|raw|adjudicat\w*)\b')


_SPECIMENS = r'(?:serum|urine|saliva|plasma|blood)'
_SPECIMEN_SOURCE = re.compile(
    rf'(?P<external>{_SPECIMENS}): central laboratory; (?P<local>{_SPECIMENS}): edc \(local\)')
_CONDITIONAL_ROUTE = re.compile(
    rf'only for (?P<population>[a-z][a-z -]{{1,72}})\. (?P<external>{_SPECIMENS}) '
    rf'(?P<external_test>tests?|assays?|hcg) at (?P<anchor>screening|baseline) '
    rf'\(central laboratory\); (?P<local>{_SPECIMENS}) (?P<local_test>tests?|assays?|hcg) '
    r'at other indicated visits \(local\)\.')
# Closed syntax: a recognizable week is not an affirmative visit if the rest
# says "cancelled" or carries any unparsed condition. Day 1 / Cycle 1 Day 1
# can be baseline; only accept a later day or cycle without another anchor.
_POSITIVE = r'[1-9][0-9]*'
_LATER = r'(?:[2-9]|[1-9][0-9]+)'
_CYCLE_DAY = rf'cycle {_POSITIVE} day {_POSITIVE}'
_TIMEPOINT = rf'(?:(?:week|month) {_POSITIVE}|day {_LATER}|cycle {_LATER}(?: day {_POSITIVE})?)'
_BENIGN = rf'(?:eot|end of treatment|primary endpoint|safety follow[- ]up|{_CYCLE_DAY})'
_FOLLOWUP = re.compile(rf'(?:visit {_POSITIVE} *[-–—:] *)?{_TIMEPOINT}'
                       rf'(?: \({_BENIGN}\)| safety follow[- ]up)?')


def _local_specimen(ob):
    """Protocol says which specimen at this scheduled follow-up, not whether a patient qualifies."""
    declaration = _SPECIMEN_SOURCE.fullmatch(_text(ob.get('source')))
    if not declaration or declaration['external'] == declaration['local']:
        return None
    if not all(ob.get(k) for k in ('id','activity_id','design_id','timeline_id','instance_id','encounter_id')):
        return None
    visit = _text(ob.get('visit_label'))
    if not _FOLLOWUP.fullmatch(visit):
        return None
    scopes = ob.get('condition_scopes')
    if not isinstance(scopes,list) or len(scopes)!=1 or not isinstance(scopes[0],dict):
        return None
    scope = scopes[0]
    targets = [i for i in (ob.get('activity_id'),ob.get('concept_id')) if isinstance(i,str) and i]
    if (not _citations(scope,'evidence') or not _citations(ob,'evidence') or scope.get('context_ids') or
            scope.get('text') != ob.get('condition') or not isinstance(scope.get('applies_to'),list) or
            not set(scope['applies_to']).intersection(targets)):
        return None
    statement = _CONDITIONAL_ROUTE.fullmatch(_text(scope['text']))
    if (not statement or _NONASSERTION.search(statement['population']) or
            any(statement[k]!=declaration[k] for k in ('external','local')) or
            statement['external_test'].removesuffix('s')!=statement['local_test'].removesuffix('s')):
        return None
    specimen = declaration['local']
    return specimen if _text(ob.get('specimen')) in ('',specimen) else None


def supplemental_route_refs(ob):
    """Condition and occurrence references accompanying a newly resolved review route."""
    if _text(ob.get('route'))=='unknown' and _citations(ob,'route_evidence') and _local_specimen(ob):
        return sorted(set(_citations(ob,'route_evidence')+_citations(ob,'evidence')+
                          _citations(ob['condition_scopes'][0],'evidence')))
    return []


def permits_edc_review(ob, form=None):
    """Two-stage check: coarse obligation eligibility, then individual form scope.

    For unknown routes only complete affirmative statements qualify. Vendor
    summary-only scope additionally requires the *same named summary* on both
    sides, not shared keywords or a generic 'summary' label.
    """
    if not _citations(ob, 'route_evidence'):
        return False
    route = _text(ob.get('route'))
    if route in ('edc', 'both'):
        return True  # existing normalized route, including specimen-scoped evidence
    if route != 'unknown':
        return False
    source = _text(ob.get('source'))
    specimen = _local_specimen(ob)
    if specimen:
        if form is None:
            return True
        title = _text(form.get('form_name'))
        named = set(re.findall(rf'\b{_SPECIMENS}\b',title))
        return (_text(form.get('specimen')) in ('',specimen) and
                not named.difference({specimen}) and not _EXTERNAL.search(title))
    if _NONASSERTION.search(source):
        return False
    if _LOCAL.fullmatch(source) or _VIDEO.fullmatch(source):
        return form is None or not _EXTERNAL.search(_text(form.get('form_name')))
    if not _SUMMARY.fullmatch(source):
        return False
    concept = _text(ob.get('concept'))
    tokens = set(re.findall(r'[a-z0-9]+', concept))
    if ('summary' not in tokens or not tokens - {'summary','metrics','results','report','data','clinical'}
            or not ob.get('concept_id') or not _citations(ob, 'evidence')):
        return False
    return form is None or _text(form.get('form_name')) == concept


_HYBRID = re.compile(r'(?:complete|record) (?:the )?(?P<name>[\w][\w /-]{0,100}?) '
                     r'at (?:this|the scheduled) visit and '
                     r'(?:log|record) (?:each|every) (?:episode|event|dose) between visits[.]?')


def supplemental_axes(ob, form):
    """Return extra usage witnesses for an explicitly dual scheduled/log instruction.

    This intentionally bounded positive parser does not copy a schedule, project
    a log into a different visit, or generalize a restricted source instruction.
    """
    if (not permits_edc_review(ob, form) or form.get('is_log') is not True or
            ob.get('condition') or ob.get('condition_scopes') or not form.get('form_oid') or
            not all(ob.get(k) for k in ('id','design_id','timeline_id','instance_id','encounter_id','activity_id'))):
        return {}
    refs = [_citations(ob,k) for k in ('evidence','route_evidence','description_evidence')]
    refs.append(_citations(form,'evidence'))
    if not all(refs):
        return {}
    description = _text(ob.get('description'))
    match = _HYBRID.fullmatch(description)
    if not match or _NONASSERTION.search(description):
        return {}
    title = match['name']
    source_labels = {_text(ob.get('activity_name'))}
    if ob.get('concept_id'):
        source_labels.add(_text(ob.get('concept')))
    if title != _text(form.get('form_name')) or title not in source_labels:
        return {}
    evidence = sorted({r for group in refs for r in group})
    return {axis:list(evidence) for axis in ('LOGS', ob['encounter_id'])}
