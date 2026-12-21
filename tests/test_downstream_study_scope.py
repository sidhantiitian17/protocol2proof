"""Negative controls independent of the generator, all records invented."""
from copy import deepcopy
import unittest

from protocol2proof import demo
from protocol2proof.review import verify
from test_downstream_assurance import compile_fixture

def library():
    lib=demo.library()
    lib["dmp"][0]["threshold"]=5
    lib["sdtm"]=[dict(id="score",concept="Comfort score",domain="QS",variable="QSORRES",
                      approved=True,origin="CRF",method="Direct",evidence=["fixture:score"])]
    return lib

def asserted(arts):
    return set([(fam,field) for fam,field in (("sdtm","mapping_id"),("reports","report_id"),("dmp","threshold"),("dta","vendor_code"))
            if any(r.get(field) is not None for r in arts[fam])])

class DownstreamStudyScope(unittest.TestCase):
    def test_sdtm_target_predicate_matches_domain_and_actual_testcode_or_refuses(self):
        for where,expected in [('QSTESTCD EQ "COMFORT"',True),('QSTESTCD = "COMFORT"',True),
                ('QSTESTCD EQ "OTHER"',False),('LBTESTCD EQ "COMFORT"',False),('QSTESTCD EQ "COMFORT" OR 1=1',False),
                ("",False)]:
            with self.subTest(where=where):
                lib=library();lib["sdtm"][0]["where"]=where
                study,arts=compile_fixture(lib)
                self.assertEqual(expected,("sdtm","mapping_id") in asserted(arts))
                self.assertTrue(verify(study,arts,lib)["ok"])
                if expected:
                    row=next(r for r in arts["sdtm"] if r.get("mapping_id"))
                    self.assertEqual(where,row.get("target_where"))
                    row["target_where"]='QSTESTCD EQ "INCORRECT"'
                    self.assertIn("sdtm",{i["family"] for i in verify(study,arts,lib)["issues"]})
                if not expected:
                    _,unrestricted=compile_fixture(library())
                    self.assertIn("sdtm",{i["family"] for i in verify(study,unrestricted,lib)["issues"]})

    def test_study_and_version_are_exact_constraints_for_each_original_record(self):
        base=library();study,unrestricted=compile_fixture(base);allclaims=asserted(unrestricted)
        self.assertEqual(4,len(allclaims))
        for patch,expected in [({"study_id":study["study_id"],"study_version":study["version"]},allclaims),
                ({"study_id":"FOREIGN"},set()),({"study_version":"outside-scope"},set()),
                ({"study_id":None},set()),({"study_version":False},set())]:
            with self.subTest(patch=patch):
                lib=deepcopy(base)
                for fam in ("dmp","reports","vendor_tests","sdtm"):lib[fam][0].update(patch)
                _,scoped=compile_fixture(lib)
                self.assertEqual(expected,asserted(scoped))
                self.assertTrue(verify(study,scoped,lib)["ok"])
                if not expected:
                    self.assertFalse(any(row.get("item_id") for row in scoped["dmp"]))
                    self.assertTrue({"dmp","reports","dta","sdtm"} <= {i["family"] for i in verify(study,unrestricted,lib)["issues"]})
