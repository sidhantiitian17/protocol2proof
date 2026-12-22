"""Original synthetic dictionaries; catalogue equality is never a sponsor mapping."""
import tempfile
import unittest
from pathlib import Path
from test_library import workbook
from protocol2proof.library import load_library
from protocol2proof import crosswalk_prep as prep

class DictionaryEvidenceTests(unittest.TestCase):
    def load(self, *, raw="C1", target="C1", source_terms=None, target_terms=None, annotation=None):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); root=Path(tmp.name)
        (root/"Library_eCRF_Specification.xlsx").write_bytes(workbook({
            "Forms":[["FormOID","FormName"],["F","Synthetic"]],
            "Fields":[["FormOID","FieldOID","Short Question Text","Codelist/Unit","SDTM Target Domain","SDTM Target Variable","Annotation","Collection rule / note"],["F","VALUE","Comfort score",raw,"QS","QSSCORE",annotation,"Original source rule"]],
            "Codelists":[["CodelistID","CodedValue","Decode"],*(source_terms if source_terms is not None else [["C1","A","Alpha"],["C1","B","Beta"]])]}))
        (root/"Library_SDTM_Metadata.xlsx").write_bytes(workbook({
            "Variables":[["Domain","Variable","Label / Description","Controlled Terminology","Where Condition"],["QS","QSSCORE","Score",target,'QSTESTCD EQ "SYN"']],
            "Codelists":[["CodelistID","Term (Submission Value)","Decoded Value"],*(target_terms if target_terms is not None else [["C1","A","Alpha"],["C1","B","Changed"],["C1","C","Gamma"]])]}))
        return load_library(root)

    def test_same_named_lists_stay_separate_and_terms_remain_pinned_to_source(self):
        lib=self.load()
        packet=prep.field_evidence_packet(lib,"F","VALUE")
        self.assertEqual(("dictionary_only",False,False),(packet["scope"],packet["importable"],packet["sme_accepted"]))
        self.assertEqual("value_pairs_differ",packet["targets"][0]["comparison"])
        self.assertEqual('QSTESTCD EQ "SYN"',packet["targets"][0]["where"])
        self.assertEqual([("A","Alpha"),("B","Beta")],[(r["code"],r["decode"]) for r in packet["source_list"]["terms"]])
        target=packet["targets"][0]["terminology"]
        self.assertEqual("Changed",target["terms"][1]["decode"])
        self.assertEqual(lib["files"]["Library_SDTM_Metadata.xlsx"],target["terms"][1]["evidence"][0]["source_sha256"])
        self.assertEqual("Library_SDTM_Metadata.xlsx#Codelists!3",target["terms"][1]["evidence"][0]["pointer"])
        self.assertEqual("Library_eCRF_Specification.xlsx#Fields!D2",packet["source_list"]["declared_at"][0]["pointer"])
        self.assertEqual("Library_SDTM_Metadata.xlsx#Variables!D2",target["declared_at"][0]["pointer"])
        self.assertEqual("Original source rule",packet["collection_note"]["value"])
        self.assertEqual("Library_eCRF_Specification.xlsx#Fields!H2",packet["collection_note"]["evidence"][0]["pointer"])

    def test_exact_raw_codes_only_and_duplicate_or_unresolved_terms_do_not_certify(self):
        for lib,expected in [
            (self.load(target_terms=[["C1","A","Alpha"],["C1","B","Beta"]]),"identical_value_pairs_only"),
            (self.load(target_terms=[["C1","A","Alpha"],["C1","A","Other"]]),"not_comparable"),
            (self.load(raw="mg"),"not_comparable"),(self.load(raw="c1"),"not_comparable"),
            (self.load(source_terms=[["C1",1,"First"]],target_terms=[["C1","1","First"]]),"value_pairs_differ")]:
            p=prep.field_evidence_packet(lib,"F","VALUE")
            self.assertEqual(expected,p["targets"][0]["comparison"])
            self.assertFalse(p["sme_accepted"])
        with self.assertRaises(ValueError): prep.field_evidence_packet(lib,"F","UNKNOWN")

    def test_source_declared_derived_field_is_visible_but_not_an_acquisition_proposal(self):
        lib=self.load(annotation="Derived; read-only on the form")
        c=lib["collection"][0]
        self.assertEqual("derived_read_only",c["acquisition_role"])
        self.assertEqual("derived_read_only",prep.field_evidence_packet(lib,"F","VALUE")["acquisition_role"])
        ob=dict(id="demo",route="EDC",concept="Comfort score",domain="QS",evidence=["fixture:protocol"])
        out=prep.prepare_crosswalk(dict(study_id="s",version="1",obligations=[ob]),lib)
        self.assertFalse(out["rows"][0]["candidates"])

    def test_preparation_respects_plural_visit_scope_and_unsupported_restrictions(self):
        lib=self.load()
        ob=dict(id="demo",route="EDC",concept="Comfort score",domain="QS",encounter_id="early",evidence=["fixture:protocol"])
        for restrictions,valid in (({"encounter_ids":["late"]},False),({"encounter_ids":["early"]},True),
                                   ({"encounter_ids":[]},False),({"visit_scope":"subset"},False)):
            with self.subTest(restrictions=restrictions):
                local={**lib,"collection":[{**lib["collection"][0],**restrictions}]}
                out=prep.prepare_crosswalk(dict(study_id="s",version="1",obligations=[ob]),local)
                self.assertEqual(valid,bool(out["rows"][0]["candidates"]))

    def test_http_packet_is_read_only_and_separate_from_study_decisions(self):
        from protocol2proof.api import create_app
        from fastapi.testclient import TestClient
        api=TestClient(create_app())
        from protocol2proof import demo
        field=demo.library()["collection"][0]
        params={k:field[k] for k in ("form_oid","field_oid")}
        before=api.get("/api/history").json()
        response=api.get("/api/field-evidence",params=params)
        self.assertEqual(200,response.status_code)
        self.assertEqual("dictionary_only",response.json()["scope"])
        self.assertFalse(response.json()["importable"])
        self.assertEqual(405,api.post("/api/field-evidence",json=params).status_code)
        self.assertEqual(before,api.get("/api/history").json())
