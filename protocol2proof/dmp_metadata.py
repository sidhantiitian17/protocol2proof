"""Cite library instructions as reading material; never parse them as clinical rules."""
import re
from openpyxl.utils import get_column_letter

COLUMNS = {
    "DMP_Items": {
        "ItemID":"item_id","ReportID":"report_id","Type":"item_type","LibraryLevel":"library_level",
        "PrimaryDomain":"primary_domain","CrossDomains":"cross_domains","Cross Form":"cross_form",
        "Data Review Check":"review_instruction","Additional considerations":"considerations",
        "Query Text / Action":"query_action","Role":"responsible_role","Suggested frequency":"frequency",
        "Review tool":"review_tool","Type of Issue":"issue_type","Version":"revision",
        "Threshold/Range":"threshold_prose",
    },
    "ReviewReports": {
        "ReportID":"report_id","Report":"title","Purpose":"purpose","Category":"category",
        "Data source":"source","Frequency":"frequency","Reviewer":"reviewer_role",
        "Typical filter / visits":"visit_filter","LibraryLevel":"library_level","Version":"revision",
    },
}


def cited_cells(title, header, row, filename, number, digest):
    """Fields retain raw values, exact input cell and original workbook identity."""
    names = COLUMNS[title]
    return {names[h]:dict(value=row[h],pointer=f"{filename}#{title}!{get_column_letter(col)}{number}",
                          workbook_sha256=digest)
            for col,h in enumerate(header,1) if h in names and h in row}


def _bound_cells(record, files, title):
    cells={}
    for name,cell in record.get("review_metadata",{}).items():
        if name not in COLUMNS[title].values() or not isinstance(cell,dict): continue
        ptr=cell.get("pointer");digest=cell.get("workbook_sha256")
        if not isinstance(ptr,str) or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest): continue
        book, _, loc=ptr.partition("#")
        m=re.fullmatch(re.escape(title)+r"![A-Z]{1,3}([1-9][0-9]*)",loc)
        if files.get(book)==digest and m and f"{book}#{title}!{m[1]}" in record.get("evidence",[]):
            cells[name]=cell
    return cells


def packet(item, report, files):
    item_cells=_bound_cells(item,files,"DMP_Items")
    report_cells=_bound_cells(report,files,"ReviewReports") if report else {}
    required=["CITE_STUDY_APPLICABILITY", "CONFIRM_STUDY_REVIEWER"]
    if "cross_form" in item_cells: required.append("CONFIRM_CROSS_FORM_SCOPE")
    if "cross_domains" in item_cells: required.append("CONFIRM_CROSS_DOMAIN_SCOPE")
    if item.get("threshold_text") is not None: required.append("SUPPLY_TYPED_THRESHOLD_CONTEXT")
    if "visit_filter" in report_cells: required.append("CONFIRM_REPORT_FILTER")
    if not report: required.append("RESOLVE_REPORT_OR_DOCUMENT_NO_REPORT")
    return dict(status="requires_study_evidence",item_metadata=item_cells,report_metadata=report_cells,
                required_evidence=required)
