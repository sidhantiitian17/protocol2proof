"""Generate a scoped Define-XML 2.1 metadata draft. No observation datasets.

No external code, terms, labels or specimen/unit defaults are inferred. An
operator-pinned authoring profile supplies metadata absent in the reviewed rows.
"""
import argparse
from collections import defaultdict
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as X
from .define_metadata import read_define, safe_metadata_tree
from .sponsor_delivery import bounded,digest,pinned_object

ODM="http://www.cdisc.org/ns/odm/v1.3"
DEF="http://www.cdisc.org/ns/def/v2.1"
D="{"+DEF+"}"
O="{"+ODM+"}"
XSD_REV="d167a4d2905d19dae615f93e1eb0a39e141bc50b"
XSD_ROOT="schemas/define/2.1/define2-1-0.xsd"
PINS=Path(__file__).parent/"fixtures"/"workbook"/"define_xsd_pins.json"


def validate_xsd(xml:bytes,root):
    """Read only the twelve expected XSD files; grammar resolution uses verified bytes."""
    safe_metadata_tree(xml)
    files={}
    for name,pin in json.loads(PINS.read_bytes()).items():
        try: data=bounded(Path(root)/name,512*1024)
        except OSError as e: raise ValueError("Incomplete official XSD package: "+name) from e
        if digest(data)!=pin:raise ValueError("Changed official schema: "+name)
        files["file:///p2p-xsd/"+name]=data
    class SchemaFiles(X.Resolver):
        def resolve(self,url,pubid,context):
            if url not in files: raise ValueError("Unexpected XSD import")
            return self.resolve_string(files[url],context,base_url=url)
    parser=X.XMLParser(resolve_entities=False,load_dtd=False,no_network=True)
    parser.resolvers.add(SchemaFiles())
    base="file:///p2p-xsd/"+XSD_ROOT
    schema=X.XMLSchema(X.fromstring(files[base],parser,base_url=base))
    if not schema.validate(X.fromstring(xml,parser)):
        raise ValueError("Official XSD rejected XML: "+schema.error_log.last_error.message)
    return {"schema_revision":XSD_REV,"enumerations_version":"2.1.11",
            "schema_manifest_sha256":digest(PINS.read_bytes()),"validator":"lxml/libxml2",
            "libxml_version":".".join(map(str,X.LIBXML_VERSION))}


def fields(obj,keys):
    if not isinstance(obj,dict) or obj.keys()!=set(keys.split()):
        raise ValueError("Unknown or missing authoring-profile property")

def string(v):
    if not isinstance(v,str) or not v.strip() or len(v)>4096:raise ValueError("Expected bounded metadata string")
    return v

def desc(el,label):
    X.SubElement(X.SubElement(el,O+"Description"),O+"TranslatedText",
                 {"{http://www.w3.org/XML/1998/namespace}lang":"en"}).text=string(label)

def indexed_rows(draft,build_id):
    by_target=defaultdict(list);no_map=[]
    seen=set()
    if draft.get("draft_only") is not True or draft.get("clinical_signoff") is not False:
        raise ValueError("Expected local review draft")
    for row in draft["rows"]:
        att=row.get("attestation")
        if (not isinstance(att,dict) or att.get("build_id")!=build_id
            or not row.get("review_key") or att.get("review_key")!=row["review_key"]
            or not row.get("source_evidence") or not row.get("occurrence_scope") or row["mapping_id"] in seen):
            raise ValueError("Missing, duplicate or stale local review/evidence")
        seen.add(row["mapping_id"])
        if row["state"]=="documented_no_map" and row.get("target") is None and row.get("reason"):
            no_map.append(row["mapping_id"]);continue
        if (row["state"]!="evidence_checked" or not re.fullmatch(r"[A-Z]{2}\.[A-Z][A-Z0-9_]{0,7}",row.get("target") or "")
            ):
            raise ValueError("Unreviewed or unsupported value-level or target metadata")
        by_target[row["target"]].append(row)
    if not by_target: raise ValueError("No reviewed dataset targets")
    return by_target,sorted(no_map)


def render(draft,p,build):
    fields(p,"schema study_id version build_id study_name study_description protocol_name metadata_oid created sdtmig_version domains variables")
    if (p["schema"]!="p2p.define-delivery.v1" or not build or build!=draft["build_id"]
        or any(p[k]!=draft[k] for k in ("study_id","version","build_id"))):
        raise ValueError("Study/version/build mismatch")
    rows,no_map=indexed_rows(draft,build)
    variables=p["variables"];domains=p["domains"]
    if (not isinstance(variables,dict) or not isinstance(domains,dict) or variables.keys()!=rows.keys()
        or domains.keys()!={t.split(".")[0] for t in rows}):
        raise ValueError("Metadata must describe every and only reviewed target")
    now=datetime.fromisoformat(p["created"])
    if now.tzinfo is None:raise ValueError("Explicit creation time with offset required")
    doc=X.Element(O+"ODM",nsmap={None:ODM,"def":DEF},attrib={"FileType":"Snapshot","FileOID":"F."+build,
                 "CreationDateTime":p["created"],"ODMVersion":"1.3.2",D+"Context":"Other"})
    study=X.SubElement(doc,O+"Study",OID=string(p["study_id"]));globals_=X.SubElement(study,O+"GlobalVariables")
    for tag,k in [("StudyName","study_name"),("StudyDescription","study_description"),("ProtocolName","protocol_name")]:
        X.SubElement(globals_,O+tag).text=string(p[k])
    md=X.SubElement(study,O+"MetaDataVersion",attrib={"OID":string(p["metadata_oid"]),"Name":p["version"],D+"DefineVersion":"2.1.0"})
    X.SubElement(X.SubElement(md,D+"Standards"),D+"Standard",OID="STD.SDTMIG",Name="SDTMIG",Type="IG",
                 Version=string(p["sdtmig_version"]),Status="Final")
    ev={}; qualifiers={}; where_defs=[]; unit_defs={}; ct_defs={}
    def check_type(v):
        if (v["mandatory"] not in ("Yes","No") or type(v["order"]) is not int or v["order"]<1
            or type(v["length"]) is not int or not 0<v["length"]<=65535 or v["data_type"] not in ("text","integer","float")):
            raise ValueError("Invalid datatype, length, order or mandatory designation")
    def unit_spec(t,u,rs):
        if u is None:return
        fields(u,"name symbol");string(u["name"]);symbol=string(u["symbol"])
        src={r.get("lab_metadata",{}).get("unit") for r in rs}
        if src!={symbol}:raise ValueError("Unit must match all applicable reviewed lab metadata")
        unit_defs[t]=u
    def ct_spec(t,c,v):
        if c is None:return
        fields(c,"name values");string(c["name"]);vals=c["values"]
        if (v["data_type"]!="text" or not isinstance(vals,list) or not 0<len(vals)<=4096
            or any(not isinstance(val,str) or not val.strip() or len(val)>v["length"] for val in vals)
            or len(set(vals))!=len(vals)):raise ValueError("Unsupported or ambiguous pinned codelist")
        ct_defs[t]=c
    for t,v in sorted(variables.items()):
        has_vl="value_level" in v
        fields(v,"mapping_ids label data_type length mandatory order origin_type origin_source unit codelist"+(" value_level" if has_vl else ""))
        check_type(v);ct_spec(t,v["codelist"],v)
        clauses={r.get("where") for r in rows[t]}
        if not has_vl:
            if clauses!={None}:raise ValueError("Value-level condition lacks an exact authoring profile")
            unit_spec(t,v["unit"],rows[t]);continue
        vl=v["value_level"];fields(vl,"where qualifier_label qualifier_order qualifier_length qualifier_mandatory label unit")
        clause=string(vl["where"]);domain=t.split(".")[0]
        m=re.fullmatch(r' *('+domain+r'TESTCD) +(?:EQ|=) +"([A-Za-z0-9_]{1,8})" *',clause)
        if (not m or clauses!={clause} or v["unit"] is not None or any(r.get("lab_metadata",{}).get("test_code")!=m.group(2) for r in rows[t])):
            raise ValueError("Only one source-bound exact same-domain TESTCD equality is supported")
        q=domain+"."+m.group(1)
        if q in variables:raise ValueError("Qualifier collides with separately mapped variable")
        meta={"data_type":"text","mandatory":vl["qualifier_mandatory"],"length":vl["qualifier_length"],"order":vl["qualifier_order"],"label":string(vl["qualifier_label"])}
        check_type(meta)
        if len(m.group(2))>meta["length"] or (q in qualifiers and meta!=qualifiers[q]):raise ValueError("Conflicting qualifier metadata")
        qualifiers[q]=meta;string(vl["label"]);unit_spec(t,vl["unit"],rows[t])
        l=X.SubElement(md,D+"ValueListDef",OID="VL."+t)
        ref=X.SubElement(l,O+"ItemRef",ItemOID="IT.VL."+t,Mandatory=v["mandatory"],OrderNumber="1")
        X.SubElement(ref,D+"WhereClauseRef",WhereClauseOID="WC."+t)
        where_defs.append((t,q,m.group(2)))
    for t,q,val in where_defs:
        w=X.SubElement(md,D+"WhereClauseDef",OID="WC."+t)
        rc=X.SubElement(w,O+"RangeCheck",attrib={"SoftHard":"Soft","Comparator":"EQ",D+"ItemOID":"IT."+q})
        X.SubElement(rc,O+"CheckValue").text=val
    if unit_defs:
        b=X.Element(O+"BasicDefinitions");study.insert(list(study).index(md),b)
        for t,u in sorted(unit_defs.items()):
            mu=X.SubElement(b,O+"MeasurementUnit",OID="MU."+t,Name=u["name"]);sym=X.SubElement(mu,O+"Symbol")
            X.SubElement(sym,O+"TranslatedText",{"{http://www.w3.org/XML/1998/namespace}lang":"en"}).text=u["symbol"]
    for domain in sorted(domains):
        rec=domains[domain];fields(rec,"label structure repeating dataset_class")
        if rec["repeating"] not in ("Yes","No"):raise ValueError("Invalid repeating flag")
        g=X.SubElement(md,O+"ItemGroupDef",attrib={"OID":"IG."+domain,"Domain":domain,"Name":domain,
                    "Repeating":rec["repeating"],D+"Structure":string(rec["structure"]),D+"StandardOID":"STD.SDTMIG"})
        desc(g,rec["label"])
        target_vars=[t for t in variables if t.startswith(domain+".")]
        ordered=[]
        for t in target_vars:
            v=variables[t]
            ids=v["mapping_ids"]
            if (not isinstance(ids,list) or sorted(ids)!=sorted(r["mapping_id"] for r in rows[t])
                or v["mandatory"] not in ("Yes","No")
                or type(v["order"]) is not int or v["order"]<=0 or type(v["length"]) is not int or v["length"]<=0
                or v["data_type"] not in ("text","integer","float") or any(r.get("origin") is None or not r.get("method") for r in rows[t])):
                raise ValueError("Incomplete, contradictory or unsupported variable metadata: "+t)
            ordered.append((v["order"],t))
        ordered.extend((v["order"],q) for q,v in qualifiers.items() if q.startswith(domain+"."))
        if len({o for o,_ in ordered})!=len(ordered):raise ValueError("Ambiguous variable order")
        for idx,t in sorted(ordered):
            X.SubElement(g,O+"ItemRef",ItemOID="IT."+t,Mandatory=(variables|qualifiers)[t]["mandatory"],OrderNumber=str(idx))
        X.SubElement(g,D+"Class",Name=string(rec["dataset_class"]))
    for q,v in sorted(qualifiers.items()):
        qe=X.SubElement(md,O+"ItemDef",OID="IT."+q,Name=q.split(".")[1],DataType="text",Length=str(v["length"]));desc(qe,v["label"])
    for t,v in sorted(variables.items()):
        e=X.SubElement(md,O+"ItemDef",OID="IT."+t,Name=t.split(".")[1],DataType=v["data_type"],Length=str(v["length"]))
        desc(e,v["label"])
        if "value_level" in v:
            X.SubElement(e,D+"ValueListRef",ValueListOID="VL."+t)
            e=X.SubElement(md,O+"ItemDef",OID="IT.VL."+t,Name=t.split(".")[1],DataType=v["data_type"],Length=str(v["length"]))
            desc(e,v["value_level"]["label"])
        if t in unit_defs:X.SubElement(e,O+"MeasurementUnitRef",MeasurementUnitOID="MU."+t)
        if t in ct_defs:X.SubElement(e,O+"CodeListRef",CodeListOID="CL."+t)
        origin=X.SubElement(e,D+"Origin",Type=string(v["origin_type"]),Source=string(v["origin_source"]))
        desc(origin,"; ".join(sorted({string(r["origin"]) for r in rows[t]})))
        ev[t]=[{"mapping_ids":[r["mapping_id"]],**{k:r[k] for k in ("review_key","obligation_id","decision_id",
              "occurrence_scope","source_evidence","method","origin","where")},
                    **{k:r[k] for k in ("lab_metadata","oak_metadata") if r.get(k)}} for r in rows[t]]
    for t,c in sorted(ct_defs.items()):
        cl=X.SubElement(md,O+"CodeList",OID="CL."+t,Name=c["name"],DataType="text")
        for val in c["values"]:X.SubElement(cl,O+"EnumeratedItem",CodedValue=val)
    return X.tostring(doc,encoding="UTF-8",xml_declaration=True,pretty_print=True),ev,no_map,qualifiers


def deliver(draft,profile_bytes,*,profile_sha256,build_id,schema_root=None):
    p=pinned_object(profile_bytes,profile_sha256)
    xml,evidence,no_map,qualifiers=render(draft,p,build_id)
    graph=read_define(xml,digest(xml),study_oid=p["study_id"],metadata_oid=p["metadata_oid"])
    actual={g["name"]+"."+graph["items"][i]["name"] for g in graph["datasets"].values() for i in g["item_oids"]}
    if actual!=set(evidence)|set(qualifiers):raise ValueError("Readback target inventory mismatch")
    checked=validate_xsd(xml,schema_root) if schema_root is not None else {}
    report={**checked,"schema":"p2p.define-report.v1","build_id":build_id,"xml_sha256":digest(xml),"profile_sha256":profile_sha256,
            "official_xsd":"PASS" if checked else "NOT_RUN","clinical_signoff":False,"submission_ready":False,
            "sdtmig_business_rules":"NOT_RUN","source_manifest":draft["source_manifest"],"evidence":evidence,
            "supporting_qualifiers":qualifiers,"no_map_exclusions":no_map,"unprojected_lab_metadata":[{"mapping_id":r["mapping_ids"][0],"specimen":r["lab_metadata"].get("specimen"),
              "unit":r["lab_metadata"].get("unit") if p["variables"][t].get("unit") is None and not (p["variables"][t].get("value_level") or {}).get("unit") else None}
              for t,rr in evidence.items() for r in rr if r.get("lab_metadata")],
            "scope":"Reviewed targets only; no observations or complete dataset claim."}
    out=BytesIO()
    with ZipFile(out,"w",ZIP_DEFLATED) as z:
        z.writestr("define-draft.xml",xml);z.writestr("validation.json",json.dumps(report,sort_keys=True,indent=2))
    return out.getvalue()


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for opt in ("draft","draft-sha256","build-id","profile","profile-sha256","out"):cli.add_argument("--"+opt,required=True)
    cli.add_argument("--schema-root",type=Path,help="Root of exact local CDISC DDE schema checkout, no network resolution")
    a=cli.parse_args()
    try:
        raw=bounded(a.draft,16*1024*1024)
        if digest(raw)!=a.draft_sha256:raise ValueError("Reviewed draft pin mismatch")
        result=deliver(json.loads(raw),bounded(a.profile,1024*1024),profile_sha256=a.profile_sha256,
                       build_id=a.build_id,schema_root=a.schema_root)
        with Path(a.out).open("xb") as f:f.write(result)
    except (ValueError,TypeError,KeyError,OSError) as e:cli.exit(2,f"Refused: {e}\n")

if __name__=="__main__":main()
