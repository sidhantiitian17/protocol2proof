from hashlib import sha256
from io import BytesIO
import json
import math
import unittest
from unittest.mock import patch
from zipfile import ZipFile

try:
    import pandas as pd
except ImportError:
    pd=None

from protocol2proof.draft_design import DESIGN
from protocol2proof.draft_quality import datasets, NUMBERS

def fixture():
    domains={}
    for name,cols in DESIGN.items():
        domain=name[5:]
        a={key:(-17 if key in NUMBERS else "Source authored practice example") for key in cols}
        a.update(STUDYID="SYNTH-XPT-001",DOMAIN=domain)
        b={**a, **{c:None for c in cols if c in NUMBERS}, cols[-1]:""}
        domains[name]=(cols,[a,b])
    return datasets("SYNTH-XPT-001","1.0",domains)

def rewrite(source, change):
    out=BytesIO()
    with ZipFile(BytesIO(source)) as before,ZipFile(out,"w") as after:
        for name in before.namelist():
            d=json.loads(before.read(name))
            if name=="tv.json":change(d)
            after.writestr(name,json.dumps(d))
    return out.getvalue()

@unittest.skipIf(pd is None, "opt-in XPT run requires pandas")
class Bridge(unittest.TestCase):
    def test_all_five_app_datasets_roundtrip(self):
        from protocol2proof.xpt_bridge import convert_archive
        original=fixture()
        output,receipt=convert_archive(original)
        self.assertEqual(set(output),{c[5:].lower()+".xpt" for c in DESIGN})
        self.assertEqual(receipt["source_zip_sha256"],sha256(original).hexdigest())
        self.assertEqual(receipt,convert_archive(original)[1])
        for d in receipt["datasets"]:
            self.assertEqual(d["rows"],2)
            self.assertEqual(d["xpt_sha256"],sha256(output[d["xpt_filename"]]).hexdigest())
            frame=pd.read_sas(BytesIO(output[d["xpt_filename"]]),format="xport",encoding="ascii")
            self.assertEqual(len(frame),2)
            with ZipFile(BytesIO(original)) as z:
                src=json.loads(z.read(d["source_filename"]))
            self.assertEqual(list(frame.columns),[c["name"] for c in src["columns"]])
            self.assertEqual(d["dataset_json_metadata"],{k:v for k,v in src.items() if k!="rows"})
            for i,column in enumerate(src["columns"]):
                for j,record in enumerate(src["rows"]):
                    value=frame.iloc[j,i]
                    if column["dataType"]=="integer" and record[i] is None:
                        self.assertTrue(math.isnan(value))
                    else:self.assertEqual(value,record[i])

    def test_declared_lengths_numeric_bounds_and_labels(self):
        from protocol2proof.xpt_bridge import convert_archive
        def widen(d):
            d["columns"][3]["length"]=199
            d["rows"][0][2]=(1<<53)-1
            d["rows"][0][4]=-1<<53
        out,_=convert_archive(rewrite(fixture(),widen))
        with pd.read_sas(BytesIO(out["tv.xpt"]),format="xport", iterator=True,encoding="ascii") as rd:
            self.assertEqual(rd.member_info["set_name"],"TV")
            self.assertEqual(rd.member_info["label"],"Trial Visits")
            self.assertEqual(rd.fields[3]["field_length"],199)
            self.assertEqual(rd.fields[3]["label"],b"Visit Name")
            self.assertEqual(rd.fields[2]["field_length"],8)
            frame=rd.read()
            self.assertEqual(frame["VISITNUM"].iloc[0],(1<<53)-1)
            self.assertEqual(frame["VISITDY"].iloc[0],-1<<53)

    def test_refuses_nonrepresentable_or_drifted_input(self):
        from protocol2proof.xpt_bridge import convert_archive, ConversionRefused
        cases=(
             lambda x:x["rows"][0].__setitem__(3,"Café"),
             lambda x:x["rows"][0].__setitem__(3,"text "),
             lambda x:x["rows"][0].__setitem__(3," text"),
             lambda x:x["rows"][0].__setitem__(3,None),
             lambda x:x["rows"][0].__setitem__(2,1<<53|1),
             lambda x:x["rows"][0].__setitem__(2,True),
             lambda x:x["rows"][0].__setitem__(2,1.5),
             lambda x:x["rows"][0].__setitem__(1,"TA"),
             lambda x:x["rows"][0].append("extra"),
             lambda x:x["columns"][3].__setitem__("length",3),
             lambda x:x["columns"][3].__setitem__("label","x"*41),
             lambda x:x["columns"][3].__setitem__("dataType","date"),
             lambda x:x.__setitem__("records",1),
             lambda x:x.__setitem__("comment","unmapped extension"),
             lambda x:x["columns"][3].__setitem__("format","unmapped extension"),
        )
        for edit in cases:
            with self.subTest(edit=edit),self.assertRaises(ConversionRefused):
                convert_archive(rewrite(fixture(),edit))

    def test_missing_domain_duplicate_and_failed_readback_never_partial(self):
        from protocol2proof.xpt_bridge import convert_archive, ConversionRefused
        with self.assertRaises(ConversionRefused):convert_archive(b"not a zip")
        original=fixture()
        out=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(out,"w") as z:
            for name in a.namelist()[:-1]:z.writestr(name,a.read(name))
        with self.assertRaises(ConversionRefused):convert_archive(out.getvalue())
        out=BytesIO()
        with ZipFile(BytesIO(original)) as a,ZipFile(out,"w") as z:
            for name in a.namelist():z.writestr(name,a.read(name))
            with self.assertWarns(UserWarning):z.writestr("tv.json","{}")
        with self.assertRaises(ConversionRefused):convert_archive(out.getvalue())
        with patch("pandas.read_sas",side_effect=ValueError("independent reader refused")):
            with self.assertRaisesRegex(ConversionRefused,"Independent pandas"):
                convert_archive(original)

    def test_zip_receipt_kept_outside_engine_directory(self):
        from protocol2proof.xpt_bridge import package
        original=fixture()
        archive=package(original)
        self.assertEqual(archive,package(original))
        with ZipFile(BytesIO(archive)) as z:
            self.assertEqual(len(z.namelist()),6)
            manifest=json.loads(z.read("receipt.json"))
            for row in manifest["datasets"]:
                self.assertEqual(sha256(z.read("xpt/"+row["xpt_filename"])).hexdigest(),row["xpt_sha256"])
