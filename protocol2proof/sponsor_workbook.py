"""Local-reviewed usage projections only. These are not clinically approved exports."""
from io import BytesIO

from openpyxl import Workbook
from .export import _add_sheet, _json


def workbook(draft):
    book=Workbook(); book.remove(book.active)
    _add_sheet(book,"Status",("build_id","study_id","version","scope","draft_only","clinical_signoff"),[draft])
    _add_sheet(book,"Source manifest",("kind","id","authority","revision","sha256"),
               [dict(pin,kind=k) for k,pin in sorted(draft["source_manifest"].items())])
    common=("build_id","review_status","clinical_signoff","obligation_id","link_set_id","anchor",
            "mapping_id","decision_id","state","reason","occurrence_scope","occurrence_evidence","source_evidence","evidence","review_key","attestation")
    data={k:[] for k in ("eCRF","CDASH","Collation","DTA","SDTM")}
    columns={"eCRF":("form_oid","field_oid"),"CDASH":("form_oid","field_oid","cdash_variable"),
             "Collation":("form_oid","scheduled","log","contributing_decisions"),"DTA":("dta_id","vendor_code"),
             "SDTM":("channel","form_oid","field_oid","dta_id","vendor_code","target","origin","method","where")}
    occurrences={}
    for item in draft["rows"]:
        r=dict(item,build_id=draft["build_id"],review_status="local_reviewed_draft",clinical_signoff=False)
        if r["channel"]=="EDC":
            data["eCRF"].append(r); data["CDASH"].append(r)
            # A form occurrence is not one occurrence per field. Retain all contributing reviews.
            identity=_json([r.get(k) for k in ("obligation_id","form_oid","anchor","scheduled","log","occurrence_scope")])
            occ=occurrences.get(identity)
            if occ is None:
                occ=occurrences[identity]=dict(r,mapping_id=None,decision_id=None,state=None,reason=None,review_key=[],attestation=[],evidence=[],contributing_decisions=[])
            occ["contributing_decisions"].append({k:r.get(k) for k in ("mapping_id","decision_id","field_oid","state","reason","review_key","attestation")})
            occ["review_key"].append(r["review_key"]); occ["attestation"].append(r["attestation"])
            occ["evidence"]=sorted(set(occ["evidence"]+r["evidence"]))
        else:
            data["DTA"].append(r)
        if r["state"]=="evidence_checked" and r.get("target"):
            data["SDTM"].append(r)
    data["Collation"]=list(occurrences.values())
    for name,records in data.items():
        _add_sheet(book,name,common+columns[name],records)
    proof=("build_id","review_status","clinical_signoff","obligation_id","mapping_id","rule_id","rule_source_sha256","source_evidence","review_key","attestation")
    for key,title in (("edit_checks","Edit Checks"),("dmp","DMP"),("reports","Reports")):
        rows=draft.get("downstream",{}).get(key,[])
        columns=proof+tuple(sorted({k for row in rows for k in row}-set(proof)))
        _add_sheet(book,title,columns,rows)
    _add_sheet(book,"Unresolved rules",("rule_id","status","reason"),draft.get("unresolved_rules",[]))
    out=BytesIO(); book.save(out); book.close(); return out.getvalue()
