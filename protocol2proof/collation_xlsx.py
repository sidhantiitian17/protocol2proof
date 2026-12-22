"""Normalize a custodian-prepared long-format XLSX without guessing identities."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError, fromstring
from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries

from openpyxl import load_workbook
from .collation_diagnostic import _cells
from .library import MAX_BOOK, MAX_XML
from .recall_dev import canonical, digest

HEADER=("study","version","source_sha256","role")
COLUMNS=("design_id","activity_id","form_oid","axis","encounter_id","occurrence_id","condition_ids","state")


_MAIN="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_UNSUPPORTED={"autoFilter","sortState","mergeCells","sheetProtection","tableParts","drawing",
              "legacyDrawing","dataValidations","conditionalFormatting","extLst","oleObjects"}


def _physical_bounds(xml):
    root=fromstring(xml)
    if root.tag!=_MAIN+"worksheet" or any(
        el.tag.rsplit("}",1)[-1] in _UNSUPPORTED for el in root.iter()
    ):
        raise ValueError("unsupported worksheet feature")
    dims=root.findall(_MAIN+"dimension")
    containers=root.findall(_MAIN+"sheetData")
    if len(dims)!=1 or len(containers)!=1:
        raise ValueError("worksheet needs one explicit dimension and data area")
    left,top,right,bottom=range_boundaries(dims[0].attrib["ref"])
    if (left,top)!=(1,1) or not right or not bottom or right>8 or bottom>12000 or right*bottom>50000:
        raise ValueError("invalid physical worksheet bound")
    rows=set();coords=set()
    for col in root.findall(f".//{_MAIN}col"):
        if col.get("hidden","0") not in {"0","false"}:
            raise ValueError("hidden columns are unsupported")
    for row in containers[0]:
        index=row.get("r","")
        if (row.tag!=_MAIN+"row" or not re.fullmatch(r"[1-9][0-9]{0,4}",index)
            or row.get("hidden","0") not in {"0","false"}):
            raise ValueError("hidden or unindexed worksheet row")
        number=int(index)
        if number in rows or number>bottom or not list(row):
            raise ValueError("duplicate, empty, or out-of-range worksheet row")
        rows.add(number)
        for cell in row:
            ref=cell.get("r","")
            if cell.tag!=_MAIN+"c" or not re.fullmatch(r"[A-H][1-9][0-9]{0,4}",ref):
                raise ValueError("unsupported or unindexed worksheet cell")
            rr,cc=coordinate_to_tuple(ref)
            if (rr!=number or cc>right or (rr,cc) in coords or
                    any(child.tag==_MAIN+"f" for child in cell)):
                raise ValueError("duplicate, formula, or out-of-range worksheet cell")
            coords.add((rr,cc))
    if (not coords or rows!=set(range(1,bottom+1)) or max(c for _,c in coords)!=right
        or len(list(root.iter(_MAIN+"c")))!=len(coords)
        or len(list(root.iter(_MAIN+"row")))!=len(rows)):
        raise ValueError("declared and physical worksheet dimensions disagree")


def _values(sheet,width):
    if sheet.max_column!=width or not sheet.max_row or sheet.max_row>12000 or sheet.max_row*width>50000:
        raise ValueError("worksheet bounds or shape invalid")
    for row in sheet.iter_rows():
        if any(c.data_type in {"f","e"} for c in row):
            raise ValueError("formulas and spreadsheet errors cannot establish identities")
        yield tuple(c.value for c in row)


def normalize_workbook(raw, *, expected_workbook_sha256, expected_source_sha256):
    if (len(raw)>MAX_BOOK or digest(raw)!=expected_workbook_sha256 or
        not isinstance(expected_source_sha256,str) or not re.fullmatch("[a-f0-9]{64}",expected_source_sha256)):
        raise ValueError("workbook bytes or size mismatch")
    try:
        with ZipFile(BytesIO(raw)) as zip_file:
            members=zip_file.infolist()
            if (len(members)>256 or len({m.filename for m in members})!=len(members)
                or sum(m.file_size for m in members)>16*1024*1024):
                raise ValueError("workbook archive exceeds bounds")
            physical=0
            for m in members:
                name=m.filename.lower()
                if m.file_size>MAX_XML or "vbaproject" in name or "externallinks" in name or m.flag_bits&1:
                    raise ValueError("unacceptable workbook archive member")
                if name.endswith((".xml",".rels")):
                    xml=zip_file.read(m)
                    lower=xml.lower()
                    if b"<!doctype" in lower or b"<!entity" in lower:
                        raise ValueError("unsupported workbook declaration")
                    if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                        _physical_bounds(xml)
                        physical+=1
            if physical!=2:
                raise ValueError("requires exactly two verified physical worksheets")
        book=load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    except (BadZipFile, KeyError, OSError, ParseError) as err:
        raise ValueError("not a readable workbook") from err
    try:
        if (set(book.sheetnames)!={"Identity","Cells"} or len(book.sheetnames)!=2
            or any(book[name].sheet_state!="visible" for name in book.sheetnames)) :
            raise ValueError("requires the explicit long-format Identity and Cells sheets")
        meta=list(_values(book["Identity"],len(HEADER)))
        if len(meta)!=2 or meta[0]!=HEADER:
            raise ValueError("unknown Identity sheet layout")
        study,version,source,role=meta[1]
        if (not isinstance(study,str) or not study.strip() or not isinstance(version,str) or not version.strip()
            or source!=expected_source_sha256 or role not in ("prediction","reference")):
            raise ValueError("invalid workbook identity or source pin")
        content=_values(book["Cells"],len(COLUMNS))
        if next(content,None)!=COLUMNS:
            raise ValueError("unknown Cells sheet layout")
        cells=[]
        for values in content:
            row=dict(zip(COLUMNS,values))
            if not isinstance(row["condition_ids"],str):
                raise ValueError("conditions require an explicit JSON array; use [] for unconditional")
            row["condition_ids"]=json.loads(row["condition_ids"])
            cells.append(row)
        report=dict(schema="collation-cells/1",role=role,study=study,version=version,
                    source_sha256=source,cells=cells)
        _cells(report,(study,version,source),role)
        return canonical(report)
    finally:
        book.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("workbook",type=Path)
    p.add_argument("--workbook-sha256",required=True)
    p.add_argument("--source-sha256",required=True)
    a=p.parse_args()
    try:
        with a.workbook.open("rb") as book:
            raw=book.read(MAX_BOOK+1)
        data=normalize_workbook(raw,expected_workbook_sha256=a.workbook_sha256,expected_source_sha256=a.source_sha256)
    except (OSError,ValueError,RecursionError):
        p.error("workbook normalization failed: validate the exact-ID sheets and pins")
    import sys
    sys.stdout.buffer.write(data)


if __name__=="__main__":main()
