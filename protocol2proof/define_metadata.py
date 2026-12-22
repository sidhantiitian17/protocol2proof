"""Pinned Define-XML 1.0/2.0/2.1 metadata graph; no observation parser or link fetching."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from xml.parsers import expat

ODM13 = "{http://www.cdisc.org/ns/odm/v1.3}"
ODM12 = "{http://www.cdisc.org/ns/odm/v1.2}"
MAX_BYTES = 16 * 1024 * 1024
PROFILE = "protocol2proof.define-metadata.v1"


def safe_metadata_tree(raw):
    # Refuse DTDs before entity expansion regardless of UTF encoding. A parsed
    # tree is created only after size/depth/node and ClinicalData checks pass.
    if not isinstance(raw,bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Expected bounded metadata bytes")
    parser = expat.ParserCreate(namespace_separator=" ")
    depth, count = 0, 0
    def start(tag, attrs):
        nonlocal depth, count
        depth += 1
        count += 1
        if depth > 80 or count > 160_000 or tag.rsplit(" ",1)[-1] in {"ClinicalData","SubjectData","ItemData"}:
            raise ValueError("Not a supported metadata-only document")
    def end(tag):
        nonlocal depth
        depth -= 1
    def forbid(*args):
        raise ValueError("DTD/entities forbidden")
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = parser.ExternalEntityRefHandler = forbid
    parser.StartElementHandler, parser.EndElementHandler = start, end
    try:
        parser.Parse(raw, True)
        tree = ET.fromstring(raw)
    except (expat.ExpatError,ET.ParseError) as exc:
        raise ValueError("Invalid XML") from exc
    odm = next((n for n in (ODM12,ODM13) if tree.tag == n+"ODM"),None)
    if not odm or any(child.tag != odm+"Study" for child in tree):
        raise ValueError("Only study metadata containers are supported")
    return tree,odm


def attr(node,key):
    value = node.get(key)
    if not value or not value.strip():
        raise ValueError("Missing "+key)
    return value


def index(nodes,key="OID"):
    result={}
    for node in nodes:
        oid=attr(node,key)
        if oid in result:
            raise ValueError("Duplicate "+key)
        result[oid]=node
    return result


def references(node, tag, key, targets):
    result=[]
    for child in node.findall(tag):
        oid=attr(child,key)
        if oid not in targets:
            raise ValueError("Unresolved "+key)
        result.append(oid)
    return result


def only(mapping,key):
    if key not in mapping:
        raise ValueError("Unknown study or metadata OID")
    return mapping[key]


def read_define(raw,expected_sha256,*,study_oid,metadata_oid):
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=expected_sha256:
        raise ValueError("Metadata file exceeds cap or external SHA-256 does not match")
    root,odm=safe_metadata_tree(raw)
    study=only(index(root.findall(odm+"Study")),study_oid)
    md=only(index(study.findall(odm+"MetaDataVersion")),metadata_oid)
    choices=[(f"{{http://www.cdisc.org/ns/def/v{v}}}",v) for v in (("1.0",) if odm == ODM12 else ("2.0","2.1"))]
    matches=[(ns,md.get(ns+"DefineVersion")) for ns,v in choices
             if re.fullmatch(re.escape(v)+r"(?:\.\d+)?",md.get(ns+"DefineVersion",""))]
    if len(matches)!=1:
        raise ValueError("Unsupported Define version/namespace combination")
    ns,version=matches[0]
    tags={"items":odm+"ItemDef","groups":odm+"ItemGroupDef","vl":ns+"ValueListDef",
          "wc":ns+"WhereClauseDef","ct":odm+"CodeList"}
    tables={k:index(md.findall(tag)) for k,tag in tags.items()}
    units=index(study.findall(odm+"BasicDefinitions/"+odm+"MeasurementUnit"))
    leaves=index(md.iter(ns+"leaf"),"ID")
    acrf=set()
    for annotated in md.findall(ns+"AnnotatedCRF"):
        acrf.update(references(annotated,ns+"DocumentRef","leafID",leaves))

    def origin(node):
        docs=[]
        for leaf_id,ref in zip(references(node,ns+"DocumentRef","leafID",leaves),node.findall(ns+"DocumentRef")):
            pages=[{k:p.get(k) for k in ("Type","PageRefs","FirstPage","LastPage","Title") if k in p.attrib}
                   for p in ref.findall(ns+"PDFPageRef")]
            docs.append({"leaf_id":leaf_id,"declared_acrf":leaf_id in acrf,"pages":pages})
        return {"type":node.get("Type"),"source":node.get("Source"),"documents":docs}

    items={oid:{"name":attr(it,"Name"),"data_type":attr(it,"DataType"),
                "unit_oids":references(it,odm+"MeasurementUnitRef","MeasurementUnitOID",units),
                "codelist_oids":references(it,odm+"CodeListRef","CodeListOID",tables["ct"]),
                "value_list_oids":references(it,ns+"ValueListRef","ValueListOID",tables["vl"]),
                "legacy_origin":it.get("Origin") if odm == ODM12 else None,
                "origins":[] if odm == ODM12 else [origin(o) for o in it.findall(ns+"Origin")]} for oid,it in tables["items"].items()}
    def item_refs(parent):
        return [{"item_oid":oid,"where_oids":references(ref,ns+"WhereClauseRef","WhereClauseOID",tables["wc"])}
                for oid,ref in zip(references(parent,odm+"ItemRef","ItemOID",items),parent.findall(odm+"ItemRef"))]
    groups={}
    for oid,g in tables["groups"].items():
        members=item_refs(g)
        groups[oid]={"name":attr(g,"Name"),"item_oids":[r["item_oid"] for r in members],"item_refs":members}
    if not groups or not items:
        raise ValueError("Missing dataset/variable metadata")
    lists={}
    for oid,vl in tables["vl"].items():
        lists[oid]=item_refs(vl)
    checks={}
    for oid,wc in tables["wc"].items():
        conditions=[]
        for rc in wc.findall(odm+"RangeCheck"):
            item=attr(rc,ns+"ItemOID")
            vals=[v.text for v in rc.findall(odm+"CheckValue")]
            if item not in items or not vals or any(v is None for v in vals) or rc.find(odm+"FormalExpression") is not None:
                raise ValueError("Unresolved or unsupported where-clause condition")
            conditions.append({"item_oid":item,"comparator":attr(rc,"Comparator"),"values":vals})
        if not conditions:
            raise ValueError("Unresolved or empty where clause")
        checks[oid]=conditions
    terms={oid:{"name":c.get("Name"),"data_type":c.get("DataType"),
                "coded_values":[attr(t,"CodedValue") for t in c if t.tag in (odm+"CodeListItem",odm+"EnumeratedItem")],
                "external_dictionary_declared":c.find(odm+"ExternalCodeList") is not None}
           for oid,c in tables["ct"].items()}
    return {"schema":PROFILE,"source_sha256":expected_sha256,"study_oid":study_oid,"metadata_oid":metadata_oid,
            "define_version":version,"datasets":groups,"items":items,"value_lists":lists,"where_clauses":checks,
            "codelists":terms,"units":{oid:attr(u,"Name") for oid,u in units.items()},"acrf_leaf_ids":sorted(acrf),
            "document_leaves":{k:{"href":v.get("{http://www.w3.org/1999/xlink}href")} for k,v in leaves.items()},
            "visit_form_occurrences":[],"clinical_signoff":False}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file",type=Path);cli.add_argument("--sha256",required=True)
    cli.add_argument("--study-oid",required=True);cli.add_argument("--metadata-oid",required=True)
    cli.add_argument("--summary",action="store_true",help="Only source fingerprint and graph counts")
    args=cli.parse_args()
    with args.file.open("rb") as fp:
        data=read_define(fp.read(MAX_BYTES+1),args.sha256,study_oid=args.study_oid,metadata_oid=args.metadata_oid)
    if args.summary:
        data={k:(len(v) if isinstance(v,(dict,list)) else v) for k,v in data.items()}
    print(json.dumps(data,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
