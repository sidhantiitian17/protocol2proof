import hashlib, io, json, unittest
from openpyxl import Workbook
from protocol2proof import demo, crosswalk
from protocol2proof.ingest import load_protocol
from protocol2proof.library import _read_workbook
from protocol2proof.scope_schema import supported_scope_keys
from protocol2proof.service import compile_study,FAMILIES
from protocol2proof.review import verify
from protocol2proof.crosswalk_prep import prepare_crosswalk

class ExplicitApplicability(unittest.TestCase):
    def test_wrong_or_unverifiable_scope_never_generates_or_verifies(self):
        p=demo.protocol(); baseline=compile_study(p,demo.library())
        artifacts={k:baseline["artifacts"][k] for k in FAMILIES}
        self.assertTrue(verify(baseline["study"],artifacts,demo.library(),source_payload=p)["ok"])
        self.assertTrue(any(r.get("field_oid") for r in artifacts["ecrf"]))
        for key in ("arm_id","epoch_id","population","cohort_id","studyArmId","Treatment Arm","analysis_population"):
            for v in ("wrong",None,False,[],{"id":"?"}):
                with self.subTest(key=key,value=v):
                    lib=demo.library(); lib["collection"][0][key]=v
                    self.assertFalse(supported_scope_keys(lib["collection"][0]))
                    self.assertFalse(any(r.get("field_oid") for r in compile_study(p,lib)["artifacts"]["ecrf"]))
                    self.assertFalse(verify(baseline["study"],artifacts,lib,source_payload=p)["ok"])

    def test_operator_pins_do_not_override_unsupported_scope(self):
        l=load_protocol(demo.protocol())
        for kind in crosswalk.KINDS:
            pkg,reg=crosswalk.synthetic_crosswalk(); pin=pkg["sources"][kind]; entry=reg[pin["id"]]
            doc=json.loads(entry["data"])
            for row in doc["records"]: row["arm_id"]="foreign"
            entry["data"]=json.dumps(doc).encode()
            pin["sha256"]=entry["sha256"]=hashlib.sha256(entry["data"]).hexdigest()
            with self.subTest(kind=kind),self.assertRaisesRegex(ValueError,"applicability"):
                crosswalk.evaluate_crosswalk(l,pkg,reg)

    def test_xlsx_input_cannot_drop_unsupported_column(self):
        wb=Workbook(); ws=wb.active; ws.title="Fields"
        ws.append(["FormOID","FieldOID","Population"]); ws.append(["F","I","adults"])
        blob=io.BytesIO(); wb.save(blob); wb.close()
        with self.assertRaisesRegex(ValueError,"applicability"):
            list(_read_workbook(blob.getvalue(),"synthetic",{"Fields":("FormOID","FieldOID")},[]))
