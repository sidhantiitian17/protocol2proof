"""Read allowlisted participant-library XLSX tables locally. Input and row references stay local."""

from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

from . import dmp_metadata

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

SHEETS = {
    "eCRF_Specification": {"Forms": ("FormOID", "FormName"), "Fields": ("FormOID", "FieldOID"), "Codelists": ("CodelistID","CodedValue","Decode")},
    "CDASH_Metadata": {"Form_Templates": ("Template", "CDASH Variable")},
    "Data_Transfer_Agreement": {"2_DTA_Data_Type": ("DTAID", "Source / Data Type"),
        "3_Biomedical_Concepts": ("DTAID", "ConceptID", "ConceptName", "VendorTestCode")},
    "Data_Management_Plan": {"DMP_Items": ("ItemID", "ReportID")},
    "Report_List": {"ReviewReports": ("ReportID", "Report")},
    "SDTM_Metadata": {"Variables": ("Domain", "Variable", "Label / Description"), "Codelists": ("CodelistID","Term (Submission Value)","Decoded Value")},
    "Edit_Check_Specification": {"EditChecks": ("Check ID", "Target Field", "CRF Form OID")},
}
PREFIXES = ("", "Library/", "Library/Library/")
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_BOOK = 4 * 1024 * 1024
MAX_XML = 8 * 1024 * 1024


def _allowed_names():
    for kind in SHEETS:
        yield kind, [prefix + f"Library_{kind}.xlsx" for prefix in PREFIXES]


def _bounded(stream, limit):
    buf = stream.read(limit+1)
    if len(buf) > limit:
        raise ValueError("Library input size limit exceeded")
    return buf


def _zip_inputs(path):
    if Path(path).stat().st_size > MAX_ARCHIVE:
        raise ValueError("Archive size limit exceeded")
    with ZipFile(path) as archive:
        if len(archive.infolist()) > 2048:
            raise ValueError("Too many archive entries")
        counts = Counter(archive.namelist())
        for kind, names in _allowed_names():
            found = [n for n in names if counts[n]]
            if sum(counts[n] for n in found) > 1:
                raise ValueError(f"Ambiguous workbook: {kind}")
            if found:
                name, = found
                if archive.getinfo(name).file_size > MAX_BOOK:
                    raise ValueError("Workbook size limit exceeded")
                with archive.open(name) as infile:
                    yield kind, name, _bounded(infile, MAX_BOOK)


def _directory_inputs(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a library directory")
    for kind, names in _allowed_names():
        found = []
        for name in names:
            path = root / name
            if any(p.is_symlink() for p in [path, *path.parents] if p.is_relative_to(root)):
                raise ValueError("Symlinks are not permitted in library paths")
            if path.is_file():
                found.append(name)
        if len(found) > 1:
            raise ValueError(f"Ambiguous workbook: {kind}")
        if found:
            name, = found
            with (root / name).open("rb") as infile:
                yield kind, name, _bounded(infile, MAX_BOOK)


def _read_workbook(raw, name, wanted, diagnostics):
    with ZipFile(BytesIO(raw)) as xl:
        parts = xl.infolist()
        if (len(parts) > 256 or len(set(x.filename for x in parts)) != len(parts) or
                sum(x.file_size for x in parts) > 16*1024*1024 or any(x.file_size > MAX_XML for x in parts)):
            raise ValueError(f"{name}: workbook resource limits or duplicate part")
        # These workbooks are metadata, never active Office artifacts.
        for part in parts:
            pn = part.filename.lower()
            if "vbaproject" in pn or "/externallinks/" in pn:
                raise ValueError(f"{name}: active or externally linked workbook")
            if pn.endswith((".xml", ".rels")):
                data = xl.read(part).lower()
                if b"<!doctype" in data or b"<!entity" in data:
                    raise ValueError(f"{name}: XML document type/entity not supported")
    wb = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    try:
        digest=sha256(raw).hexdigest()
        for title, required in wanted.items():
            if title not in wb.sheetnames:
                diagnostics.append(f"{name}: missing table {title}")
                continue
            sheet = wb[title]
            if (sheet.max_row or 0) > 12000 or (sheet.max_column or 0) > 64:
                raise ValueError(f"{name}/{title}: worksheet limits exceeded")
            rows = sheet.iter_rows(values_only=True)
            header = next(rows, ())
            from .scope_schema import unsupported_applicability
            if any(unsupported_applicability(key) for key in header):
                raise ValueError(f"{name}/{title}: unsupported applicability column; refusing lossy import")
            if not set(required).issubset(header) or len([h for h in header if h]) != len({h for h in header if h}):
                diagnostics.append(f"{name}/{title}: missing or duplicate headers")
                continue
            for number, values in enumerate(rows,2):
                if number > 12000 or len(values)>64:
                    raise ValueError("Worksheet size limit exceeded")
                row = {h: v for h, v in zip(header, values) if h and v is not None}
                if row and title=="Fields":
                    raw_headers={"Data Type":"data_type_raw","Codelist/Unit":"codelist_unit_raw"}
                    row["_field_metadata_evidence"]={raw_headers[h]:f"{name}#{title}!{get_column_letter(col)}{number}"
                        for col,h in enumerate(header,1) if h in raw_headers and h in row}
                if row and title in {"Fields","Variables"}:
                    names={"Question Text","Annotation","Collection rule / note","Controlled Terminology","Where Condition",
                           "SDTM Target Domain","SDTM Target Variable","Origin / Source / Method / Comment"}
                    row["_source_cells"]={h:f"{name}#{title}!{get_column_letter(col)}{number}"
                        for col,h in enumerate(header,1) if h in names and h in row}
                if row and title in dmp_metadata.COLUMNS:
                    row["_review_metadata"]=dmp_metadata.cited_cells(title,header,row,name,number,digest)
                if row:
                    yield title, row, f"{name}#{title}!{number}"
    finally:
        wb.close()


def _index(entries, *keys):
    indexed = defaultdict(list)
    for row, pointer in entries:
        key = tuple(row.get(k) for k in keys)
        if all(key):
            indexed[key].append((row, pointer))
    return indexed


def _normalize(inputs):
    tables = defaultdict(list)
    out = dict(collection=[], vendor_tests=[], dmp=[], reports=[], sdtm=[], edit_checks=[],
               collection_semantics_partial=True, diagnostics=[], files={})
    notes = out["diagnostics"]
    for kind, name, raw in inputs:
        out["files"][name] = sha256(raw).hexdigest()
        for title, row, ptr in _read_workbook(raw, name, SHEETS[kind], notes):
            if title=="Codelists":
                # Collection and SDTM may deliberately reuse incompatible list identifiers.
                tables[(kind,title)].append((row,ptr))
            else:
                tables[title].append((row, ptr))
    notes.extend("Missing workbook: " + kind for kind, names in _allowed_names()
                 if not any(n in out["files"] for n in names))
    out["terminology"]={}
    for family,kind,code,decode in (("collection","eCRF_Specification","CodedValue","Decode"),
                                     ("sdtm","SDTM_Metadata","Term (Submission Value)","Decoded Value")):
        vocab={}
        for row,ptr in tables.get((kind,"Codelists"),()):
            list_id=row.get("CodelistID")
            if isinstance(list_id,str) and list_id:
                vocab.setdefault(list_id,[]).append(dict(code=row.get(code),decode=row.get(decode),evidence=[ptr]))
        out["terminology"][family]=vocab
    forms = _index(tables["Forms"], "FormOID")
    templates = _index(tables["Form_Templates"], "Template", "CDASH Variable", "Question Text", "Field Name")
    fields = _index(tables["Fields"], "FormOID", "FieldOID")
    for (oid, fid), matches in fields.items():
        if len(matches) != 1 or len(forms[(oid,)]) != 1:
            notes.append(f"Unresolved form/field identity: {oid}/{fid}")
            continue
        r, ptr = matches[0]
        f, fp = forms[(oid,)][0]
        var, question, label = r.get("CDASH Variable"), r.get("Question Text"), r.get("Short Question Text")
        dom, target = r.get("SDTM Target Domain"), r.get("SDTM Target Variable")
        qualified = f"{dom}.{target}" if dom and target else None
        refs = [ptr,fp]
        aliases = templates[(f["FormName"],var,question,label)]
        if len(aliases) == 1 and aliases[0][0].get("SDTM Target") == qualified:
            refs.append(aliases[0][1])
        out["collection"].append(dict(id=f"{oid}.{fid}",form_oid=oid,field_oid=fid,
            concept=label,question=question,route="EDC",domain=dom,specimen=None,unit=None,test_code=None,
            data_type_raw=r.get("Data Type"),codelist_unit_raw=r.get("Codelist/Unit"),
            field_metadata_evidence=r.get("_field_metadata_evidence",{}),
            acquisition_role=("derived_read_only" if str(r.get("Annotation","")).strip().casefold()=="derived; read-only on the form" else "unspecified"),
            annotation_raw=r.get("Annotation"),collection_note_raw=r.get("Collection rule / note"),
            source_cells=r.get("_source_cells",{}),
            form_name=f.get("FormName"),form_description=f.get("Description"),
            form_keywords=f.get("Keywords"),form_domain=f.get("Primary SDTM Domain"),
            cdash_variable=var,sdtm_target=qualified, library_level=r.get("LibraryLevel") or f.get("LibraryLevel"),
            is_log={"yes":True,"no":False}.get(str(f.get("IsLog")).casefold()), evidence=refs))
    out["cdash_templates"] = [dict(template=r.get("Template"),variable=r.get("CDASH Variable"),
        question=r.get("Question Text"),field_name=r.get("Field Name"),target=r.get("SDTM Target"),
        evidence=[ptr]) for r, ptr in tables["Form_Templates"]]
    for row, ptr in tables["ReviewReports"]:
        if row.get("ReportID"):
            out["reports"].append(dict(id=row["ReportID"],label=row.get("Report"),review_metadata=row.get("_review_metadata",{}),evidence=[ptr]))
    _downstream_catalogues(tables, out)
    unjoined = sum(len(c["evidence"]) < 3 for c in out["collection"])
    coverage={(title if isinstance(title,str) else "/".join(title)):len(rows) for title,rows in tables.items()}
    out["coverage"]=dict(sorted(coverage.items()))
    if unjoined:
        notes.append(f"{unjoined} collection rows lack a unique corroborating CDASH template.")
    notes.extend([
        "Collection semantics are partial: field labels are not certified concept crosswalks. Unknown units, specimens and tests stay unset.",
        "DMP items lack an explicit concept crosswalk and typed threshold units; text is descriptive only.",
        "SDTM metadata describes variables, not study-specific approved mappings.",
        "Edit checks are descriptive templates, not executed rules. Conversion rows are not test registrations.",
    ])
    return out


def _downstream_catalogues(tables, out):
    sources = _index(tables["2_DTA_Data_Type"], "DTAID")
    reg = re.compile(r'([A-Z]{2}):\s*([A-Z]{2})TESTCD\s*=\s*"([A-Z0-9_]+)"')
    for r, ptr in tables["3_Biomedical_Concepts"]:
        if not all(r.get(k) for k in ("ConceptID", "DTAID", "ConceptName", "VendorTestCode")):
            out["diagnostics"].append(f"{ptr}: incomplete vendor test registration")
            continue
        pairs = sources[(r["DTAID"],)]
        src, sourceptr = pairs[0] if len(pairs)==1 else ({}, None)
        match = reg.fullmatch(str(r.get("Dataset Specialization") or "").strip())
        valid = bool(match and match[1] == match[2])
        out["vendor_tests"].append(dict(id=r["ConceptID"],dta_id=r["DTAID"],concept=r["ConceptName"],
            source=src.get("Source / Data Type"),specimen=r.get("Specimen"),unit=r.get("ReportedUnit"),
            domain=match[1] if valid else None,test_code=match[3] if valid else None,
            vendor_code=r["VendorTestCode"],evidence=[p for p in [ptr, sourceptr] if p]))
    for r, ptr in tables["DMP_Items"]:
        if r.get("ItemID"):
            out["dmp"].append(dict(id=r["ItemID"],report_id=r.get("ReportID"),concept=None,
                domain=r.get("PrimaryDomain"),threshold=None,unit=None,threshold_text=r.get("Threshold/Range"),
                review_text=r.get("Data Review Check"),review_metadata=r.get("_review_metadata",{}),evidence=[ptr]))
    for r, ptr in tables["Variables"]:
        if r.get("Domain") and r.get("Variable"):
            out["sdtm"].append(dict(id=f"{r['Domain']}.{r['Variable']}",domain=r["Domain"],
                variable=r["Variable"],where=r.get("Where Condition"),concept=None,label=r.get("Label / Description"),
                terminology_raw=r.get("Controlled Terminology"),source_cells=r.get("_source_cells",{}),
                origin_method_text=r.get("Origin / Source / Method / Comment"),approved=False,evidence=[ptr]))
    for r, ptr in tables["EditChecks"]:
        if r.get("Check ID"):
            out["edit_checks"].append(dict(id=r["Check ID"],form_oid=r.get("CRF Form OID"),
                field_oid=r.get("Target Field"),rule_text=r.get("Condition / Logic (Plain English)"),
                approved=False,evidence=[ptr]))


def load_library(directory):
    """Normalize the seven recognized participant workbooks from a local directory."""
    return _normalize(_directory_inputs(directory))


def load_library_zip(path):
    """Read only exact participant-library members, in memory; never extract the ZIP."""
    return _normalize(_zip_inputs(path))
