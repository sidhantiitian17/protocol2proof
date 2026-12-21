import csv, hashlib, io, unittest
from protocol2proof.standard_reference import PinnedSpecializations, lookup

def fixture(extra=()):
    out=io.StringIO()
    fields="domain vlm_group_id bc_id package_date sdtmig_start_version sdtmig_end_version sdtm_variable comparator assigned_value codelist codelist_submission_value assigned_term value_list data_type origin_type origin_source vlm_target".split()
    w=csv.DictWriter(out,fieldnames=fields);w.writeheader()
    for group,var,cmp,val in [('G','LBTESTCD','EQ','GLUC'),('G','LBSPEC','EQ','SERUM'),('G','LBORRES','',''),*extra]:
        w.writerow(dict(domain='LB',vlm_group_id=group,bc_id='C123',package_date='2025-01-01',sdtmig_start_version='3-2',sdtm_variable=var,comparator=cmp,assigned_value=val,data_type='float' if var=='LBORRES' else '',origin_type='Collected' if var=='LBORRES' else 'Assigned'))
    raw=out.getvalue().encode()
    return raw,hashlib.sha256(raw).hexdigest()

class TestPublicStandard(unittest.TestCase):
    def test_digest_before_lookup(self):
        raw,h=fixture()
        with self.assertRaises(ValueError): PinnedSpecializations(raw+b' ',h)
    def test_explicit_test_and_variable_cited_not_sponsor(self):
        raw,h=fixture(); idx=PinnedSpecializations(raw,h)
        out=lookup(idx,'LB','GLUC','LBORRES', 'SERUM')
        self.assertEqual('unique_reference',out['status'])
        self.assertEqual('float',out['candidates'][0]['variable']['data_type'])
        self.assertIn('csv_record',out['candidates'][0]['variable'])
        self.assertEqual((h,False,False),(out['standard_sha256'],out['sponsor_verified'],out['study_applicable']))
    def test_no_fuzzy_codes_no_specimen_override_no_missing_target(self):
        raw,h=fixture();i=PinnedSpecializations(raw,h)
        for args in [('LB','gluc','LBORRES','SERUM'), ('LB','GLUC','LBORRES','URINE'), ('LB','GLUC','LBSTRESN','SERUM')]:
            self.assertEqual('abstain',lookup(i,*args)['status'])
    def test_ambiguous_specializations_do_not_promote(self):
        raw,h=fixture([('H','LBTESTCD','EQ','GLUC'),('H','LBORRES','','')])
        o=lookup(PinnedSpecializations(raw,h),'LB','GLUC','LBORRES')
        self.assertEqual('ambiguous',o['status']);self.assertEqual(2,len(o['candidates']))
    def test_duplicate_target_is_not_silently_resolved(self):
        raw,h=fixture([('G','LBORRES','','')]);o=lookup(PinnedSpecializations(raw,h),'LB','GLUC','LBORRES')
        self.assertEqual('abstain',o['status'])

    def test_cited_acquisition_field_link_is_dictionary_only_not_study_or_predicate_match(self):
        from protocol2proof.standard_reference import catalogue_dossiers
        raw,h=fixture(); idx=PinnedSpecializations(raw,h)
        lib=dict(files={'source':'a'*64},collection=[dict(id='F.X',sdtm_target='LB.LBORRES',evidence=['source#Fields!2']),dict(id='F.Y',sdtm_target='LB.LBSTRESN',evidence=['source#Fields!3'])],sdtm=[dict(id='LB.LBORRES',domain='LB',variable='LBORRES',where='LBTESTCD EQ "GLUC"',evidence=['source#Variables!2'])])
        p,=catalogue_dossiers(lib,idx)
        self.assertEqual(['F.X'],[f['field'] for f in p['target_only_fields']]);self.assertFalse(p['target_only_fields'][0]['predicate_verified'])
        self.assertEqual('a'*64,p['target_only_fields'][0]['input_refs'][0]['sha256'])

    def test_unmatched_specimen_retains_test_code_hit_only_for_explaining_abstention(self):
        raw,h=fixture();idx=PinnedSpecializations(raw,h)
        o=lookup(idx,'LB','GLUC','LBORRES','URINE','mg/L')
        self.assertEqual(('abstain',1,0),(o['status'],o['test_code_group_count'],len(o['candidates'])))
