"""Independent eight-family workbook readback: actual synthetic HTTP review flow."""
import hashlib
import io
import json
import unittest
from copy import deepcopy
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from protocol2proof.api import create_app
from protocol2proof.export import SHEETS

SHA = lambda b: hashlib.sha256(b).hexdigest()

def demo_draft():
    with TestClient(create_app()) as c:
        params = {"study":"lantern-workbook","version":"1"}
        v=c.get("/api/crosswalk",params=params).json()
        for row in v["rows"]:
            if row["state"] in ("evidence_checked","documented_no_map"):
                assert c.post("/api/crosswalk-review",params=params,json=dict(build_id=v["build_id"],
                    review_key=row["review_key"],reviewer="synthetic",reason="tutorial only",attest=True)).status_code == 200
        return c.get("/api/sponsor-draft",params={**params,"build_id":v["build_id"]}).json()

def profile_template(draft):
    fields={"ecrf":"field_oid","cdash":"cdash_variable","collation":"form_oid","dta":"vendor_code",
            "sdtm":"target","edit_checks":"rule_id","dmp":"rule_id","reports":"rule_id"}
    wb=Workbook();wb.remove(wb.active)
    families={}
    for key,keyfield in fields.items():
        title="Sponsor "+key
        sheet=wb.create_sheet(title);sheet.append(["Evidence key","Value"]);sheet.column_dimensions["B"].width=45
        families[key]={"sheet":title,"columns":{"Evidence key":"obligation_id","Value":keyfield}}
    o=io.BytesIO();wb.save(o);wb.close();template=o.getvalue()
    profile={"schema":"p2p.sponsor-template.v1","study_id":draft["study_id"],"version":draft["version"],
             "template_sha256":SHA(template),"families":families}
    return profile,template

def export(draft,p,t):
    from protocol2proof.sponsor_delivery import deliver
    p=json.dumps(p).encode()
    return deliver(draft,t,p,profile_sha256=SHA(p),build_id=draft["build_id"])

class SponsorDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.d=demo_draft()

    def test_eight_families_real_template_and_report(self):
        p,t=profile_template(self.d);bundle=export(self.d,p,t)
        with ZipFile(io.BytesIO(bundle)) as z:
            report=json.loads(z.read("validation.json"));data=z.read("sponsor-draft.xlsx"); evidence=z.read("reviewed-evidence.xlsx")
        self.assertEqual(SHA(data),report["xlsx_sha256"]);self.assertEqual(SHA(evidence),report["evidence_sha256"])
        self.assertEqual(SHA(t),report["template_sha256"]);self.assertFalse(report["clinical_signoff"])
        book=load_workbook(io.BytesIO(data));self.addCleanup(book.close)
        self.assertEqual(set(book.sheetnames),{f" Sponsor {key}".strip() for key in SHEETS})
        for key,rec in report["families"].items():
            sheet=book["Sponsor "+key];self.assertGreater(rec["rows"],0)
            self.assertIn("attestation",rec["not_projected"])
            self.assertEqual(sheet.max_row-1,rec["rows"]);self.assertEqual(45,sheet.column_dimensions["B"].width)
            self.assertEqual(("Evidence key","Value"),next(sheet.values))
        self.assertEqual({"QS.QSORRES","LB.LBORRES"},{r[1] for r in list(book["Sponsor sdtm"].values)[1:]})
        self.assertNotIn(None,{r[1] for r in list(book["Sponsor sdtm"].values)[1:]})

    def test_mismatch_and_unmapped_column_refuse(self):
        p,t=profile_template(self.d)
        for mutation in ("header","unknown","missing_family","wrong_study","duplicate_source"):
            q=deepcopy(p)
            if mutation=="header": q["families"]["dta"]["columns"]["Vendor"]="vendor_code"
            if mutation=="unknown": q["families"]["dta"]["columns"]["Value"]="not_in_source"
            if mutation=="missing_family": del q["families"]["dta"]
            if mutation=="wrong_study": q["study_id"]="another"
            if mutation=="duplicate_source": q["families"]["dta"]["columns"]["Value"]="obligation_id"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): export(self.d,q,t)
        with self.assertRaises(ValueError):export(self.d,p,t+b"changed")

    def test_reject_nonblank_and_formula_and_report_empty(self):
        p,t=profile_template(self.d);wb=load_workbook(io.BytesIO(t));wb.active["A2"]="=SUM(1,2)"
        out=io.BytesIO();wb.save(out);wb.close();tampered=out.getvalue();p["template_sha256"]=SHA(tampered)
        with self.assertRaises(ValueError): export(self.d,p,tampered)
        p,t=profile_template(self.d);d=deepcopy(self.d);d["rows"]=[]
        with ZipFile(io.BytesIO(export(d,p,t))) as z: r=json.loads(z.read("validation.json"))
        self.assertIn("ecrf",r["empty_families"]);self.assertFalse(r["all_families_populated"])

class DeliveryWalkthrough(unittest.TestCase):
    def test_fresh_local_command_no_private_kit_or_review_db(self):
        import subprocess,sys,tempfile,os
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)/"release"
            env={**os.environ,"P2P_LOCAL_KIT":str(Path(temp)/"not-a-kit"),"P2P_REVIEW_DB":str(Path(temp)/"not-a-db")}
            cmd=[sys.executable,"-m","protocol2proof.delivery_tutorial","--out",str(folder)]
            result=subprocess.run(cmd,capture_output=True,text=True,env=env)
            self.assertEqual(0,result.returncode,result.stderr)
            self.assertFalse((Path(temp)/"not-a-db").exists())
            self.assertFalse(json.loads(result.stdout)["regulatory_approval"])
            for file in ("sponsor-bundle.zip","define-bundle.zip","reviewed-draft.json","sponsor-template.xlsx","sponsor-profile.json","define-profile.json"):
                self.assertTrue((folder/file).is_file(),file)
            self.assertNotEqual(0,subprocess.run(cmd,capture_output=True,env=env).returncode)
