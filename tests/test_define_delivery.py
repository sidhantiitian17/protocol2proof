import io,json,os,unittest
from copy import deepcopy
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from test_sponsor_delivery import demo_draft,SHA
from protocol2proof.define_metadata import read_define

def spec_for(d):
    vars={}
    for target,mid,length,label in [("QS.QSORRES","map-s-intake",16,"Fictional response"),
                                    ("LB.LBORRES","map-l-intake",24,"Fictional assay response")]:
        vars[target]=dict(mapping_ids=[mid],label=label,data_type="text",length=length,mandatory="No",order=1,
                          origin_type="Collected",origin_source="Investigator",unit=None,codelist=None)
    doms={k:dict(label="Fictional "+k,structure="One record per fictional test",repeating="Yes",dataset_class="FINDINGS")
          for k in ("QS","LB")}
    return dict(schema="p2p.define-delivery.v1",study_id=d["study_id"],version=d["version"],build_id=d["build_id"],
                study_name="Fictional workbook",study_description="Synthetic metadata only",protocol_name="SYNTH",
                metadata_oid="MD.SYNTH.1",created="2026-01-01T00:00:00Z",sdtmig_version="3.4",domains=doms,variables=vars)

def run(d,p,root=None):
    from protocol2proof.define_delivery import deliver
    raw=json.dumps(p).encode()
    z=ZipFile(io.BytesIO(deliver(d,raw,profile_sha256=SHA(raw),build_id=d["build_id"],schema_root=root)))
    with z:return z.read("define-draft.xml"),json.loads(z.read("validation.json"))

class DefineDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.d=demo_draft()

    def test_exact_projection_and_evidence(self):
        p=spec_for(self.d);xml,r=run(self.d,p)
        meta=read_define(xml,SHA(xml),study_oid=self.d["study_id"],metadata_oid=p["metadata_oid"])
        self.assertEqual({"IG.LB","IG.QS"},set(meta["datasets"]))
        self.assertEqual(["IT.LB.LBORRES"],meta["datasets"]["IG.LB"]["item_oids"])
        self.assertEqual("Collected",meta["items"]["IT.QS.QSORRES"]["origins"][0]["type"])
        self.assertEqual(["map-s-intake"],r["evidence"]["QS.QSORRES"][0]["mapping_ids"])
        self.assertEqual(SHA(xml),r["xml_sha256"]);self.assertEqual("NOT_RUN",r["official_xsd"])
        self.assertEqual([{"mapping_id":"map-l-intake","specimen":"serum","unit":"u/L"}],r["unprojected_lab_metadata"])
        self.assertEqual(["map-s-follow"],r["no_map_exclusions"]);self.assertFalse(r["clinical_signoff"])

    def test_refuse_unsupported_stale_or_unbacked_metadata(self):
        for issue in ("no_source","missing_required","extra_variable","missing_var","where","stale","units","wrong_draft","missing_attestation"):
            d=deepcopy(self.d);p=spec_for(d)
            if issue=="no_source":p["variables"]["LB.LBORRES"]["mapping_ids"]=["map-s-intake"]
            if issue=="missing_required":del p["variables"]["QS.QSORRES"]["data_type"]
            if issue=="extra_variable":p["variables"]["LB.FAKE"]=p["variables"]["LB.LBORRES"]
            if issue=="missing_var":del p["variables"]["QS.QSORRES"]
            if issue=="where":d["rows"][0]["where"]='LBTESTCD EQ "FAKE"'
            if issue=="stale":p["build_id"]="stale"
            if issue=="units":p["variables"]["QS.QSORRES"]["unit"]="invented"
            if issue=="wrong_draft":p["version"]="2"
            if issue=="missing_attestation":del d["rows"][0]["attestation"]
            with self.subTest(issue=issue),self.assertRaises(ValueError):run(d,p)

    def test_corrupt_official_schema_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder,self.assertRaises(ValueError):run(self.d,spec_for(self.d),folder)

    @unittest.skipUnless(os.environ.get("P2P_TEST_XSD_ROOT"),"official XSD package not installed locally")
    def test_genuine_xsd_accepts_xml_and_rejects_shape_mutation(self):
        from protocol2proof.define_delivery import validate_xsd
        root=os.environ["P2P_TEST_XSD_ROOT"];xml,r=run(self.d,spec_for(self.d),root)
        self.assertEqual("PASS",r["official_xsd"])
        mutated=xml.replace(b'ODMVersion="1.3.2"',b'ODMVersion="wrong"')
        self.assertNotEqual(xml,mutated)
        with self.assertRaises(ValueError):validate_xsd(mutated,root)

def qualified_case(d):
    d=deepcopy(d);p=spec_for(d);lb=p["variables"]["LB.LBORRES"]
    row=next(r for r in d["rows"] if r["target"]=="LB.LBORRES")
    row["where"]='LBTESTCD EQ "LANTERN"'
    lb["order"]=2
    lb["value_level"]={"where":row["where"],"qualifier_label":"Fictional assay code",
       "qualifier_order":1,"qualifier_length":8,"qualifier_mandatory":"No",
       "label":"Fictional result for LANTERN only","unit":{"name":"unit per litre","symbol":"u/L"}}
    p["variables"]["QS.QSORRES"]["codelist"]={"name":"Fictional responses","values":["OK","NO"]}
    return d,p

class ValueLevelDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.d=demo_draft()
    def test_pinned_eq_value_clause_and_controlled_terms(self):
        d,p=qualified_case(self.d);xml,r=run(d,p,os.getenv("P2P_TEST_XSD_ROOT"))
        g=read_define(xml,SHA(xml),study_oid=d["study_id"],metadata_oid=p["metadata_oid"])
        self.assertEqual([{"item_oid":"IT.LB.LBTESTCD","comparator":"EQ","values":["LANTERN"]}],g["where_clauses"]["WC.LB.LBORRES"])
        self.assertEqual(["MU.LB.LBORRES"],g["items"]["IT.VL.LB.LBORRES"]["unit_oids"])
        self.assertEqual([],g["items"]["IT.LB.LBORRES"]["unit_oids"])
        self.assertEqual([],g["items"]["IT.LB.LBORRES"]["origins"])
        self.assertEqual(["VL.LB.LBORRES"],g["items"]["IT.LB.LBORRES"]["value_list_oids"])
        self.assertEqual(["OK","NO"],g["codelists"]["CL.QS.QSORRES"]["coded_values"])
        self.assertEqual({"LB.LBTESTCD"},set(r["supporting_qualifiers"]))
        self.assertEqual('LBTESTCD EQ "LANTERN"',r["evidence"]["LB.LBORRES"][0]["where"])
    def test_mismatched_scope_units_and_ct_refused(self):
        for fault in ("wrong-clause","source-code","unit","duplicate-ct","order","domain"):
            d,p=qualified_case(self.d);v=p["variables"]["LB.LBORRES"]["value_level"];row=d["rows"][1]
            if fault=="wrong-clause":v["where"]='LBTESTCD EQ "BAD"'
            if fault=="source-code":row["lab_metadata"]["test_code"]="ANOTHER"
            if fault=="domain":row["where"]=v["where"]='VSTESTCD EQ "LANTERN"'
            if fault=="unit":v["unit"]["symbol"]="mg"
            if fault=="duplicate-ct":p["variables"]["QS.QSORRES"]["codelist"]["values"]=["OK","OK"]
            if fault=="order":v["qualifier_order"]=2
            with self.subTest(fault=fault),self.assertRaises(ValueError):run(d,p)

class RegisteredConditionalEndToEnd(unittest.TestCase):
    def test_repinned_source_from_real_review_through_serialized_define(self):
        from unittest.mock import patch
        from protocol2proof import workbook_tutorial as tut
        from protocol2proof.service import StudyCatalog
        from protocol2proof.workflow import ReviewStore
        (pkg,registry),rules=tut.inputs();pin=pkg["sources"]["standards"];entry=registry[pin["id"]]
        doc=json.loads(entry["data"]);clause='LBTESTCD EQ "LANTERN"'
        next(r for r in doc["records"] if r["id"]=="LB")["where"]=clause
        entry["data"]=json.dumps(doc,sort_keys=True).encode()
        pin["sha256"]=entry["sha256"]=SHA(entry["data"])
        with patch.object(tut,"inputs",return_value=((pkg,registry),rules)):catalog=StudyCatalog()
        key=("lantern-workbook","1");cw=catalog.crosswalk(*key);store=ReviewStore(":memory:")
        for row in cw["rows"]:
            if row["state"] in ("evidence_checked","documented_no_map"):
                store.attest_crosswalk(cw,build_id=cw["build_id"],review_key=row["review_key"],reviewer="Synthetic",
                                       reason="Synthetic QA only",attest=True)
        d=catalog.reviewed_sponsor_draft(*key,store.crosswalk_view(cw),cw["build_id"])
        self.assertEqual(clause,next(r for r in d["rows"] if r["target"]=="LB.LBORRES")["where"])
        _,p=qualified_case(d);xml,report=run(d,p,os.getenv("P2P_TEST_XSD_ROOT"))
        self.assertEqual(report["source_manifest"]["standards"]["sha256"],pin["sha256"])
        self.assertIn(b"<CheckValue>LANTERN</CheckValue>",xml)
