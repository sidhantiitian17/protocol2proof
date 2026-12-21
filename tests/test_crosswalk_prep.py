"""Synthetic analyst-facing dossier; no workbook contents or clinical assertions."""
import unittest
from copy import deepcopy
from protocol2proof import demo
from protocol2proof.ingest import load_protocol
from protocol2proof import crosswalk_prep as prep

def setup():
    ledger, library = load_protocol(demo.protocol()), demo.library()
    lib, protocol = "Synthetic.xlsx", "a"*64
    library['files'] = {lib:protocol}
    def ptr(n): return [f"{lib}#Dictionary!{n}"]
    library['collection'][0]['evidence'] = ptr(2)
    vendor=library['vendor_tests'][0]
    vendor.update(dta_id='SYN-DTA', evidence=ptr(3))
    library['sdtm'] = [dict(id='LB.LBORRES',domain='LB',variable='LBORRES',where=q,evidence=ptr(i)) for i,q in
        enumerate(['LBTESTCD EQ "LANTERN"', 'LBTESTCD EQ "OTHER"',None,'LBTESTCD EQ "LANTERN" OR 1=1'],11)]
    library['sdtm'] += [dict(id='QS.QSORRES',domain='QS',variable='QSORRES',where=None,evidence=ptr(20))]
    return ledger,library

def row(p, concept, channel='vendor'):
    return next(r for r in p['rows'] if r['scope']['concept']==concept and r['channel']==channel)

class PrepareTests(unittest.TestCase):
    def test_registered_assay_to_conditioned_metadata_is_hint_not_approval(self):
        ledger,lib=setup()
        dossier=prep.prepare_crosswalk(ledger,lib)
        r=row(dossier,'Lantern assay')
        self.assertEqual('candidate',r['state'])
        c,=r['candidates']
        self.assertEqual('SYN-LAN-01',c['metadata']['vendor_code'])
        self.assertEqual(['LBTESTCD EQ "LANTERN"'],[t['where'] for t in c['targets']])
        self.assertEqual('a'*64,c['evidence'][0]['source_sha256'])
        self.assertIn('RELEASED_MAPPING_SPEC',r['missing'])
        self.assertFalse(dossier['counts']['evidence_checked'])
        self.assertEqual('unresolved',row(dossier,'Twilight panel')['state'])

    def test_edc_target_requires_catalogued_variable_and_nonconflicting_where(self):
        ledger,lib=setup();r=row(prep.prepare_crosswalk(ledger,lib),'Comfort score','EDC')
        self.assertEqual(['QS.QSORRES'],[t['target'] for t in r['candidates'][0]['targets']])
        lib['collection'][0]['sdtm_target']='QS.UNLISTED'
        self.assertEqual([],row(prep.prepare_crosswalk(ledger,lib),'Comfort score','EDC')['candidates'][0]['targets'])

    def test_conflict_conversion_and_ambiguous_registrations_never_guess(self):
        ledger,lib=setup();vendor=lib['vendor_tests'][0]
        lib['conversions']=[deepcopy(vendor)]
        lib['vendor_tests']=[dict(vendor,specimen='other'),dict(vendor,unit='U/L'),dict(vendor,encounter_id='follow')]
        self.assertEqual('unresolved',row(prep.prepare_crosswalk(ledger,lib),'Lantern assay')['state'])
        lib['vendor_tests']=[vendor,dict(vendor,id='second',vendor_code='ANOTHER')]
        r=row(prep.prepare_crosswalk(ledger,lib),'Lantern assay')
        self.assertEqual(('ambiguous',2),(r['state'],r['candidate_count']))
        self.assertIn('DISAMBIGUATE_ACQUISITION',r['missing'])

    def test_no_citation_or_unknown_route_cannot_suggest(self):
        ledger,lib=setup();lib['vendor_tests'][0]['evidence']=['Missing.xlsx#Q!9']
        self.assertFalse(row(prep.prepare_crosswalk(ledger,lib),'Lantern assay')['candidates'])
        ob=next(x for x in ledger['obligations'] if x['concept']=='Lantern assay')
        ob.update(route='unknown')
        self.assertIn('RESOLVE_ROUTE',row(prep.prepare_crosswalk(ledger,lib),'Lantern assay','unknown')['missing'])

    def test_duplicate_visits_have_separate_keys_but_both_channels_kept(self):
        ledger,lib=setup();ob=ledger['obligations'][0];ob['route']='both'
        ds=prep.prepare_crosswalk(ledger,lib); rows=[r for r in ds['rows'] if r['obligation_id']==ob['id']]
        self.assertEqual({'EDC','vendor'},{r['channel'] for r in rows})
        self.assertEqual(len(ledger['obligations'])+1,ds['counts']['rows'])
        self.assertEqual(len(ds['rows']),len({(r['obligation_id'],r['channel']) for r in ds['rows']}))

class AnalystPreparationTests(unittest.TestCase):
    def test_form_dictionary_is_browsable_even_with_no_exact_field_match(self):
        ledger,lib=setup()
        ob=next(o for o in ledger['obligations'] if o['route']=='EDC')
        ob['concept']='Instrument, not a field label'
        self.assertFalse(next(r for r in prep.prepare_crosswalk(ledger,lib)['rows'] if r['obligation_id']==ob['id'])['candidates'])
        item=lib['collection'][0]
        item.update(data_type_raw='Number',codelist_unit_raw='Points [catalogue text]')
        lib['collection'].append(dict(item,id='administrative',field_oid='SYN.DATE',question='Date?',concept='Date'))
        result=prep.browse_form_fields(lib,item['form_oid'],query='comf')
        self.assertEqual((2,1),(result['field_count'],len(result['rows'])))
        self.assertEqual(('comfort-item','Number','Points [catalogue text]'),tuple(result['rows'][0][k] for k in ('component_id','data_type_raw','codelist_unit_raw')))
        self.assertEqual('dictionary_only',result['scope'])
        self.assertEqual([],prep.browse_form_fields(lib,'unknown')['rows'])

    def test_unreleased_worksheet_binds_scope_and_citations_without_authority_claim(self):
        ledger,lib=setup();pkg=prep.prepare_crosswalk(ledger,lib)
        r=row(pkg,'Lantern assay');c=r['candidates'][0]
        draft=prep.draft_request(pkg,r['obligation_id'],'vendor',candidate_sha256=c['component_sha256'])
        self.assertEqual('draft_evidence_request',draft['status'])
        self.assertEqual(r['obligation_sha256'],draft['obligation_sha256'])
        self.assertEqual(c['evidence'],draft['selected_candidate']['evidence'])
        self.assertEqual(c['targets'],draft['dictionary_hints'])
        self.assertIsNone(draft['to_supply']['released_mapping_ref'])
        self.assertIsNone(draft['to_supply']['sdtm_target'])
        self.assertFalse(draft['importable'])
        with self.assertRaises(ValueError):
            prep.draft_request(pkg,r['obligation_id'],'vendor',candidate_sha256='old')
        r=row(pkg,'Twilight panel')
        self.assertIsNone(prep.draft_request(pkg,r['obligation_id'],'vendor')['selected_candidate'])

class ScopeBoundaryTests(unittest.TestCase):
    def test_placeholder_test_code_and_reused_generic_id_are_not_candidate_evidence(self):
        ledger,lib=setup()
        ob=next(x for x in ledger['obligations'] if x['concept']=='Lantern assay')
        ob['test_code']='C17649'
        lib['vendor_tests'][0].update(concept='Different marker',test_code='C17649')
        self.assertEqual([],row(prep.prepare_crosswalk(ledger,lib),'Lantern assay')['candidates'])

    def test_code_only_does_not_imply_equal_analyte_label(self):
        ledger,lib=setup()
        lib['vendor_tests'][0]['concept']='Long registered label'
        c=row(prep.prepare_crosswalk(ledger,lib),'Lantern assay')['candidates'][0]
        self.assertIn('concept',c['unconfirmed'])
