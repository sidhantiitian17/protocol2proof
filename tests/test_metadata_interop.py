"""Independent read-back oracle for the fictional workbook; no clinical records."""
import io
import json
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from protocol2proof.api import create_app


class MetadataInterop(unittest.TestCase):
    def test_names_values_and_missing_evidence_roundtrip(self):
        with TestClient(create_app()) as c:
            params = {"study": "lantern-workbook", "version": "1"}
            view = c.get("/api/crosswalk", params=params).json()
            export = dict(params, build_id=view["build_id"])
            def read():
                resp = c.get("/api/metadata-interop.xlsx", params=export)
                self.assertEqual(200, resp.status_code, resp.text[:50] if resp.status_code != 200 else "")
                book = load_workbook(io.BytesIO(resp.content), read_only=True)
                result = {}
                for sheet in book:
                    values = iter(sheet.values)
                    header = next(values)
                    result[sheet.title] = [dict(zip(header, line)) for line in values]
                book.close()
                return result
            self.assertEqual([], read()["Study mappings"])
            for row in view["rows"]:
                if row["state"] == "evidence_checked":
                    response = c.post("/api/crosswalk-review", params=params, json={
                        "build_id":export["build_id"],"review_key":row["review_key"],"reviewer":"Fixture reviewer",
                        "reason":"Verify fictional mappings only","attest":True})
                    self.assertEqual(200, response.status_code)
            data = read()
            mapping, = data["Study mappings"]
            self.assertEqual(("SYNTH-LANTERN-WORKBOOK","e-CRF","SYN_INTAKE","COMFORT_RAW","QS","QSORRES",
                              "condition_add","assign_no_ct","VISIT == 'intake'"),
                             tuple(mapping[k] for k in ("study_number","raw_source_model","raw_dataset","raw_variable",
                                "target_domain","target_sdtm_variable","mapping_algorithm","sub_algorithm","condition_add_raw_dat")))
            self.assertIsNone(mapping["target_sdtm_variable_codelist_code"]) # explicitly not a coded variable
            pending, = data["Unresolved"]
            self.assertEqual(("map-l-intake","oak_metadata_not_declared"),(pending["mapping_id"],pending["reason"]))
            lab, = data["Transfer draft"]
            self.assertEqual(("SYN-DTA","SYN-l-intake","LANTERN","serum","u/L","intake"),
                tuple(lab[k] for k in ("dta_id","vendor_code","test_code","specimen","unit","visit")))
            self.assertEqual((None,None,"not_specified"),(lab["transfer_frequency"],lab["collection_timepoint"],lab["transfer_agreement"]))
            proof, = data["Row evidence"]
            self.assertEqual(export["build_id"],proof["build_id"])
            self.assertFalse(proof["clinical_signoff"])
            self.assertEqual("intake",json.loads(proof["occurrence_scope"])["equals"]["encounter_id"])
            self.assertEqual(409,c.get("/api/metadata-interop.xlsx",params=dict(params,build_id="stale")).status_code)

    def test_explicit_codelist_preserved_and_contradictions_not_exported(self):
        from protocol2proof.metadata_interop import declared_metadata
        from protocol2proof.workbook_tutorial import ROOT
        source = json.loads((ROOT / "mapping_spec.json").read_bytes())["records"]
        base = next(row["oak_metadata"] for row in source if "oak_metadata" in row)
        coded = {**base, "sub_algorithm":"assign_ct","target_sdtm_variable_codelist_code":"SYN-CT-PROBE"}
        self.assertEqual((coded,None),declared_metadata({"oak_metadata":coded}))
        for changed in (dict(coded,target_sdtm_variable_codelist_code=None),dict(base,sub_algorithm="not_declared"),
                        dict(base,target_sdtm_variable_codelist_code="SYN-X"),dict(base,annotation_ordinal=True),
                        dict(base,extra_condition="unknown"),dict(base,condition_add_raw_dat="")):
            with self.subTest(changed=changed):
                value, reason = declared_metadata({"oak_metadata":changed})
                self.assertIsNone(value)
                self.assertTrue(reason)
