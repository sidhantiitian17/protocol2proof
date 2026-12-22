import unittest
from protocol2proof import scope_schema

class StudyScopeTests(unittest.TestCase):
    def test_study_and_version_constraints_require_exact_canonical_strings(self):
        ledger={"study_id":"Orchid","version":"2"}
        checks=[({},True),({"release_version":"r1"},True),({"study_id":"Orchid","study_version":"2"},True),
                ({"version":"2"},True),({"study_id":"Other","version":"2"},False),
                ({"version":"9","study_version":"2"},False),({"version":2},False),
                ({"study_id":None},False),({"study_id":" "},False),({"study_ids":["Orchid"]},False),
                ({"protocol_version":"2"},False)]
        for row,want in checks:
            with self.subTest(row=row): self.assertIs(scope_schema.study_scope_matches(row,ledger),want)

    def test_scope_is_enforced_in_vendor_build_and_acquisition_target_preparation(self):
        from protocol2proof import demo
        from protocol2proof.downstream import build_downstream
        from protocol2proof.ingest import load_protocol
        from protocol2proof.crosswalk_prep import prepare_crosswalk
        ledger=load_protocol(demo.protocol())
        for patch,want in (({},True),({"study_id":ledger["study_id"],"study_version":ledger["version"]},True),
                           ({"study_id":"Foreign"},False),({"version":"wrong"},False),({"study_scope":None},False)):
            lib=demo.library()
            for entry in lib['collection']+lib['vendor_tests']:entry.update(patch)
            lib['vendor_tests'][0].update(dta_id='SYN')
            result=build_downstream(ledger,{},lib)
            case=next(row for row in result['dta'] if row['concept']=='Lantern assay')
            with self.subTest(patch=patch): self.assertEqual(want,bool(case["vendor_code"]))
            prep=prepare_crosswalk(ledger,lib)
            for c in ('Comfort score','Lantern assay'):
                case=next(r for r in prep['rows'] if r['scope']['concept']==c)
                with self.subTest(patch=patch,concept=c): self.assertEqual(want,bool(case['candidates']))
