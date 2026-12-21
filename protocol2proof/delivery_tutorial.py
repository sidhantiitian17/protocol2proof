"""End-to-end fictional export walkthrough. Never signs or opens a private study."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from openpyxl import Workbook

from .define_delivery import deliver as define
from .sponsor_delivery import deliver as sponsor,digest
from .service import StudyCatalog
from .workflow import ReviewStore

def encode(obj):
    return json.dumps(obj,sort_keys=True,indent=2).encode()

def fixture_inputs(draft):
    # Deliberately hand-authored sample metadata, not inferred from any patient or standard catalogue.
    bindings={
        "ecrf":{"Form":"form_oid","Item":"field_oid","Disposition":"state","No-map reason":"reason"},
        "cdash":{"Form":"form_oid","CDASH field":"cdash_variable"},
        "collation":{"Form":"form_oid","Scheduled":"scheduled","Log":"log"},
        "dta":{"Transfer":"dta_id","Vendor identifier":"vendor_code"},
        "sdtm":{"Target":"target","Origin":"origin","Method":"method","Condition":"where"},
        "edit_checks":{"Rule":"rule_id","Comparator and value":"threshold"},
        "dmp":{"Plan item":"item_id","Rule":"rule_id"},
        "reports":{"Report":"report_id","Rule":"rule_id"}}
    wb=Workbook();wb.remove(wb.active);families={}
    for k,col in bindings.items():
        sheet=wb.create_sheet("Sponsor "+k)
        col={"Obligation":"obligation_id",**col}
        sheet.append(list(col));sheet.column_dimensions["A"].width=52
        families[k]={"sheet":sheet.title,"columns":col}
    buf=BytesIO();wb.save(buf);wb.close();template=buf.getvalue()
    sp={"schema":"p2p.sponsor-template.v1","study_id":draft["study_id"],"version":draft["version"],
        "template_sha256":digest(template),"families":families}
    metadata={}
    for t,mid,width,label in (("QS.QSORRES","map-s-intake",16,"Fictional comfort response"),
                              ("LB.LBORRES","map-l-intake",24,"Fictional assay result")):
        metadata[t]=dict(mapping_ids=[mid],label=label,data_type="text",length=width,order=1,mandatory="No",
                         origin_type="Collected",origin_source="Investigator",unit=None,codelist=None)
    dp={"schema":"p2p.define-delivery.v1","study_id":draft["study_id"],"version":draft["version"],
        "build_id":draft["build_id"],"metadata_oid":"MD.LANTERN.1","created":"2026-01-01T00:00:00Z",
        "study_name":"Fictional Lantern","study_description":"Original synthetic workbook export tutorial",
        "protocol_name":"SYNTH-LANTERN","sdtmig_version":"3.4","variables":metadata,"domains":{
        k:{"structure":"One result per fictional test","repeating":"Yes","dataset_class":"FINDINGS","label":"Fictional "+k}
        for k in ["QS","LB"]}}
    return template,encode(sp),encode(dp)


def _mark_simulation(data):
    out=BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(out,"w",ZIP_DEFLATED) as dst:
        for name in src.namelist():
            raw=src.read(name)
            if name=="validation.json":
                record=json.loads(raw)
                record.update(synthetic_demonstration=True,review_provenance="simulated")
                raw=encode(record)
            dst.writestr(name,raw)
    return out.getvalue()


def synthetic_outputs(schema_root=None):
    catalog=StudyCatalog();store=ReviewStore(":memory:")
    try:
        key=("lantern-workbook","1");cw=catalog.crosswalk(*key)
        if cw["study_id"]!="SYNTH-LANTERN-WORKBOOK" or cw["scope"]!="synthetic_example":
            raise ValueError("Walkthrough requires bundled fictional study")
        for row in cw["rows"]:
            if row["state"] in ("evidence_checked","documented_no_map"):
                store.attest_crosswalk(cw,build_id=cw["build_id"],review_key=row["review_key"],reviewer="Synthetic demonstration",
                                       reason="Simulated example only; not human signoff",attest=True)
        build=cw["build_id"];d=catalog.reviewed_sponsor_draft(*key,store.crosswalk_view(cw),build)
    finally:
        store.close()
    t,sp,dp=fixture_inputs(d)
    b=sponsor(d,t,sp,profile_sha256=digest(sp),build_id=build)
    x=define(d,dp,profile_sha256=digest(dp),build_id=build,schema_root=schema_root)
    return {"sponsor-template.xlsx":t,"sponsor-profile.json":sp,"define-profile.json":dp,
             "reviewed-draft.json":encode(d),"sponsor-bundle.zip":_mark_simulation(b),"define-bundle.zip":_mark_simulation(x)}


def run(folder,schema_root=None):
    outputs=synthetic_outputs(schema_root)
    b=outputs["sponsor-bundle.zip"];x=outputs["define-bundle.zip"]
    build=json.loads(outputs["reviewed-draft.json"])["build_id"]
    # Don't overwrite earlier evidence. Outputs are constructed and verified before any write.
    folder.mkdir(mode=0o700)
    for name,raw in outputs.items():
        with (folder/name).open("xb") as f:f.write(raw)
    with ZipFile(BytesIO(x)) as xf, ZipFile(BytesIO(b)) as bf:
        return {"build_id":build,"synthetic":True,"regulatory_approval":False,"clinical_signoff":False,
                "files":{n:digest(raw) for n,raw in outputs.items()},"official_xsd":json.loads(xf.read("validation.json"))["official_xsd"],
                "family_rows":{k:v["rows"] for k,v in json.loads(bf.read("validation.json"))["families"].items()}}

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",required=True,type=Path,help="New local directory");cli.add_argument("--schema-root",type=Path)
    a=cli.parse_args()
    try:print(json.dumps(run(a.out,a.schema_root),indent=2))
    except (ValueError,KeyError,OSError) as e:cli.exit(2,f"Refused: {e}\n")

if __name__=="__main__":main()
