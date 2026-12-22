"""Render a local reviewed draft into eight pinned, header-only sponsor worksheets.
The caller supplies a trusted current reviewed draft, not HTTP-submitted attestations.
"""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from xml.etree.ElementTree import fromstring

from openpyxl import load_workbook
from .export import SHEETS, _write_line
from .sponsor_workbook import workbook


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned_object(raw, expected):
    if type(raw) is not bytes or len(raw)>1024*1024 or digest(raw)!=expected:
        raise ValueError("Metadata pin mismatch or input too large")
    def unique(pairs):
        result=dict(pairs)
        if len(pairs)!=len(result): raise ValueError("Duplicate profile key")
        return result
    data=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(data,dict): raise ValueError("Expected object")
    return data


def validate_template(raw, expected):
    if type(raw) is not bytes or len(raw)>4*1024*1024 or digest(raw)!=expected:
        raise ValueError("Template digest mismatch or input too large")
    # Accept plain .xlsx only, not attachments, relationship redirects or macros.
    pattern=r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|xl/(?:workbook|styles|sharedStrings)\.xml|xl/_rels/workbook\.xml\.rels|xl/theme/theme[0-9]+\.xml|xl/worksheets/sheet[0-9]+\.xml)"
    with ZipFile(BytesIO(raw)) as z:
        infos=z.infolist()
        if len(infos)>40 or len({i.filename for i in infos})!=len(infos) or sum(i.file_size for i in infos)>12*1024*1024:
            raise ValueError("Oversized or ambiguous workbook")
        for i in infos:
            if not re.fullmatch(pattern,i.filename): raise ValueError("Unsupported template component")
            b=z.read(i)
            if b"<!DOCTYPE" in b.upper() or b"<!ENTITY" in b.upper() or b"\x00" in b:
                raise ValueError("Unsupported XML encoding or declaration")
            if i.filename.endswith(".rels"):
                if any(e.get("TargetMode")=="External" for e in fromstring(b)):raise ValueError("External relationship")
            if i.filename.startswith("xl/worksheets/"):
                allowed={"worksheet","sheetPr","outlinePr","pageSetUpPr","dimension","sheetViews","sheetView","selection",
                         "sheetFormatPr","cols","col","sheetData","row","c","is","t","v","pageMargins"}
                if any(e.tag.rsplit("}",1)[-1] not in allowed for e in fromstring(b).iter()):
                    raise ValueError("Unsupported template feature; use simple header-only sheets")
    book=load_workbook(BytesIO(raw),keep_links=False)
    if len(book.worksheets)!=8 or book.defined_names:
        book.close();raise ValueError("Eight plain worksheets without defined names required")
    return book


def deliver(draft, template, profile_bytes, *, profile_sha256, build_id):
    p=pinned_object(profile_bytes,profile_sha256)
    axes=("study_id","version")
    if (p.keys()!={"schema",*axes,"template_sha256","families"} or p["schema"]!="p2p.sponsor-template.v1"
        or any(p[k]!=draft[k] for k in axes) or build_id!=draft.get("build_id") or not build_id
        or draft.get("draft_only") is not True or draft.get("clinical_signoff") is not False
        or not isinstance(p["families"],dict) or p["families"].keys()!=SHEETS.keys()):
        raise ValueError("Profile, study, build or family inventory mismatch")
    target=validate_template(template,p["template_sha256"])
    evidence=workbook(draft)
    source=load_workbook(BytesIO(evidence),read_only=True)
    family_report={}; expected_values={}
    try:
        if {v.get("sheet") for v in p["families"].values() if isinstance(v,dict)}!=set(target.sheetnames):
            raise ValueError("Profile sheet names do not match template")
        for family,canonical_name in SHEETS.items():
            binding=p["families"][family]
            if not isinstance(binding,dict) or binding.keys()!={"sheet","columns"}: raise ValueError("Invalid sheet binding")
            ws=target[binding["sheet"]];cols=binding["columns"]
            if (ws.max_row!=1 or ws.max_column>128 or ws.sheet_state!="visible" or not isinstance(cols,dict)
                or any(not isinstance(v,str) or not v.strip() for pair in cols.items() for v in pair)):
                raise ValueError("Expected blank, visible, mapped header-only sheet")
            names=tuple(c.value for c in ws[1])
            if any(c.data_type not in ("s","inlineStr") for c in ws[1]) or len(set(names))!=len(names) or set(names)!=cols.keys():
                raise ValueError("Header names differ or are ambiguous")
            data=iter(source[canonical_name].values);headers=next(data);mapped=tuple(cols[n] for n in names)
            if len(set(mapped))!=len(mapped) or not set(mapped)<=set(headers):raise ValueError("Unrecognized or repeated source column")
            indices=[headers.index(n) for n in mapped];expected=[]
            for idx,row in enumerate(data,2):
                projection=tuple(row[j] for j in indices)
                if not any(v is not None for v in projection): raise ValueError("Completely blank projection would hide a source row")
                _write_line(ws,idx,projection);expected.append(projection)
            expected_values[ws.title]=[names,*expected]
            family_report[family]={"sheet":ws.title,"rows":len(expected),"not_projected":sorted(set(headers)-set(mapped))}
        out=BytesIO();target.save(out)
    finally:
        source.close();target.close()
    xlsx=out.getvalue();checked=load_workbook(BytesIO(xlsx),read_only=True)
    try:
        for n,want in expected_values.items():
            if list(checked[n].values)!=want:raise ValueError("Written workbook differs from source projection")
    finally:checked.close()
    empty=[f for f,v in family_report.items() if not v["rows"]]
    report={"schema":"p2p.sponsor-export-report.v1","study_id":draft["study_id"],"version":draft["version"],
            "build_id":build_id,"profile_sha256":profile_sha256,"template_sha256":p["template_sha256"],
            "xlsx_sha256":digest(xlsx),"evidence_sha256":digest(evidence),"families":family_report,
            "all_families_populated":not empty,"empty_families":empty,"clinical_signoff":False,
            "unresolved_rules":len(draft.get("unresolved_rules",[])),"sponsor_acceptance":"not_verified"}
    bundle=BytesIO()
    with ZipFile(bundle,"w",ZIP_DEFLATED) as z:
        z.writestr("sponsor-draft.xlsx",xlsx);z.writestr("reviewed-evidence.xlsx",evidence)
        z.writestr("validation.json",json.dumps(report,indent=2,sort_keys=True))
    return bundle.getvalue()


def bounded(path, cap):
    with Path(path).open("rb") as fp: raw=fp.read(cap+1)
    if len(raw)>cap:raise ValueError("Input exceeds cap")
    return raw


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for opt in ("draft","draft-sha256","build-id","template","profile","profile-sha256","out"):
        parser.add_argument("--"+opt,required=True)
    a=parser.parse_args()
    try:
        raw=bounded(a.draft,16*1024*1024)
        if digest(raw)!=a.draft_sha256:raise ValueError("Reviewed draft pin mismatch")
        data=deliver(json.loads(raw),bounded(a.template,4*1024*1024),bounded(a.profile,1024*1024),
                     profile_sha256=a.profile_sha256,build_id=a.build_id)
        with Path(a.out).open("xb") as out:out.write(data)
    except (ValueError,KeyError,TypeError,OSError,BadZipFile) as e:parser.exit(2,f"Refused: {e}\n")

if __name__=="__main__":main()
