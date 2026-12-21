"""Positive, contradictory, or unknown evidence for a single COSMoS metadata chain.

Not a general SDTM validator. Does not infer study applicability or authorize export.
"""
import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .standard_reference import PIN, PRED, SOURCE_COMMIT, PinnedSpecializations, catalogue_dossiers, _refs

BC_PIN = "666af053e01b9a6a8fa6b9bc8206f71bccc4963c6aca191e5dce4f0390b15e1e"
LIMIT = 16 * 1024 * 1024


class Concepts:
    """Retain logical record IDs for a biomedical concept and exact package witness."""
    def __init__(self, raw, expected_sha256):
        self.digest = hashlib.sha256(raw).hexdigest()
        if len(raw) > LIMIT or self.digest != expected_sha256:
            raise ValueError("BC export size/digest mismatch")
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        keys = reader.fieldnames or []
        if len(keys) != len(set(keys)) or not {'bc_id','ncit_code','package_date','dec_id'} <= set(keys):
            raise ValueError("Unsupported BC export")
        self.records = defaultdict(list)
        for number, row in enumerate(reader, 2):
            if None in row or None in row.values() or not row['bc_id'] or not row['package_date']:
                raise ValueError("Malformed BC record")
            self.records[row['bc_id']].append((number,row['package_date']))


def _version(value):
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]*[.-](?:0|[1-9][0-9]*)', value):
        return None
    return tuple(map(int,re.split(r'[.-]',value)))


def audit(concepts, specs, claim):
    """Checks ONLY reported, single-valued EQ/IN WHERE + target Variable/codelist, at IG version."""
    refs = dict(bc_sha256=concepts.digest, dss_sha256=specs.digest)
    def verdict(status, reason):
        return dict(status=status,reason=reason,references=refs,study_approved=False,
                    scope='non_normative_standard_metadata_only')
    unknown = lambda why: verdict('unknown',why)
    conflict = lambda why: verdict('contradiction',why)
    evidence = claim.get('evidence')
    if not isinstance(evidence,list) or not evidence or any(
        not isinstance(e,dict) or not isinstance(e.get('pointer'),str) or not e['pointer'].strip()
        or not isinstance(e.get('sha256'),str) or not re.fullmatch('[a-f0-9]{64}',e['sha256'])
        for e in evidence):
        return unknown('input_reference_missing')
    refs['input'] = evidence
    for k in ('domain','test_code','variable','group','bc_id'):
        if not isinstance(claim.get(k),str) or not claim[k].strip():
            return unknown('missing_'+k)
    version = _version(claim.get('ig_version'))
    if not version:
        return unknown('missing_or_invalid_ig_version')
    groups = [g for g in specs.index.get((claim['domain'],claim['test_code']),[]) if g[0][1]==claim['group']]
    if len(groups)!=1:
        return unknown('specialization_missing_or_ambiguous')
    key,rows,code = groups[0]
    refs['dss_group']=key[1]
    refs['dss_package_date']=key[3]
    refs['dss_records']=[r['csv_record'] for r in rows]
    if key[2] != claim['bc_id']:
        return conflict('explicit_bc_differs_from_specialization')
    if not concepts.records.get(key[2]):
        return unknown('bc_not_in_pinned_catalogue')
    refs['bc_records']=concepts.records[key[2]]
    low, high = _version(key[4]),_version(key[5])
    if not low or (key[5] and (not high or high < low)):
        return unknown('unusable_version_interval')
    if version<low or (high and version>high):
        return conflict('outside_declared_version_range')
    # Avoid assuming inclusive end-version or certifying later IG releases not named by the pin.
    if version==high or (not high and version>low):
        return unknown('ig_endpoint_or_open_range_not_independently_verified')
    target=[r for r in rows if r['sdtm_variable']==claim['variable']]
    if len(target)!=1 or target[0]['vlm_target']!='Y':
        return unknown('unconfirmed_unique_vlm_target')
    row=target[0]
    refs['target_record']=row['csv_record']
    if not isinstance(claim.get('codelist'),str) or not re.fullmatch(r'C[1-9][0-9]*',claim['codelist']) or not re.fullmatch(r'C[1-9][0-9]*',row['codelist']):
        return unknown('public_codelist_identity_not_established')
    if row['codelist']!=claim['codelist']:
        return conflict('explicit_public_codelist_differs')
    conditions=claim.get('conditions')
    if not isinstance(conditions,dict):
        return unknown('missing_where_values')
    tested=set()
    for pred in (r for r in rows if r['comparator']):
        name=pred['sdtm_variable']
        if name in tested or not isinstance(conditions.get(name),str) or not conditions[name].strip():
            return unknown('ambiguous_or_missing_where_value')
        tested.add(name)
        if pred['comparator']=='EQ' and pred['assigned_value']:
            allowed=[pred['assigned_value']]
        elif pred['comparator']=='IN' and pred['value_list']:
            allowed=pred['value_list'].split(';')
        else:
            return unknown('unsupported_public_predicate')
        if conditions[name] not in allowed:
            return conflict('explicit_where_value_differs')
    if set(conditions)!=tested:
        return unknown('additional_where_not_verified')
    return verdict('conformant','exact_declared_metadata_chain')


def aggregate(lib, bc, specs):
    """Count candidate-only BC bridges separately from fully witnessed study claims."""
    allrows = catalogue_dossiers(lib,specs)
    rows = [x for x in allrows if x['input_kind']=='participant_sdtm_where']
    unique=[x['candidates'][0] for x in rows if len(x['candidates'])==1]
    outcomes=Counter()
    reasons=Counter()
    for row in lib['sdtm']:
        where=row.get('where')
        m=PRED.fullmatch(where) if isinstance(where,str) else None
        if not m or m[1]!=row.get('domain'):
            outcomes['unknown']+=1
            reasons['no_supported_typed_where']+=1
            continue
        # Never promote the candidate's own group, BC, codelist or IG version into input evidence.
        claim=dict(domain=row['domain'],test_code=m[2],variable=row.get('variable'),
                   bc_id=row.get('bc_id'),group=row.get('dss_group'),ig_version=row.get('ig_version'),
                   conditions={m[1]+'TESTCD':m[2]},codelist=row.get('public_codelist_id'),
                   evidence=_refs(lib,row))
        verdict=audit(bc,specs,claim)
        outcomes[verdict['status']]+=1
        reasons[verdict['reason']]+=1
    field_targets={f['field'] for r in rows for f in r.get('target_only_fields',[])}
    return dict(scope='catalogue_only_not_clinical_accuracy',source_commit=SOURCE_COMMIT,
        bc_sha256=bc.digest,dss_sha256=specs.digest,bc_identifiers=len(bc.records),
        dss_records=specs.row_count,sdtm_rows=len(lib['sdtm']),collection_fields=len(lib['collection']),
        qualified=len(rows),candidate_status_counts=dict(Counter(r['status'] for r in rows)),
        unique_candidate_with_bc_in_pinned_catalogue=sum(
            bool(bc.records.get(x['variable']['bc_id'])) for x in unique),
        sdtm_chain_status=dict(outcomes),sdtm_chain_reasons=dict(reasons),
        fields_sharing_target_only=len(field_targets),
        fully_witnessed_metadata_chains=outcomes["conformant"],
        limitation='participant projection lacks independent BC, DSS group and IG version witnesses; no study chain scored',
        clinical_accuracy='not_evaluated')


def main():
    from .library import load_library_zip
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('participant_kit','bc_csv','dss_csv'):
        p.add_argument(name)
    a=p.parse_args()
    def read(path):
        with Path(path).open('rb') as f:
            return f.read(LIMIT+1)
    bc=Concepts(read(a.bc_csv),BC_PIN)
    dss=PinnedSpecializations(read(a.dss_csv),PIN)
    print(json.dumps(aggregate(load_library_zip(a.participant_kit),bc,dss),sort_keys=True))


if __name__=='__main__':
    main()
