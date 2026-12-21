"""Study-local evidence report; generated suggestions never become reference labels."""
from pathlib import Path
import os
import platform
import openpyxl
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import re

from openpyxl import load_workbook

from .candidate_matrix import build_candidate_matrix
from .export import SHEETS, build_workbook


def digest(obj):
    raw=json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    return sha256(raw).hexdigest()


def check_projection(compiled: dict, workbook: bytes) -> dict:
    """Compare row IDs and obligation links in every exported family, not clinical content."""
    book=load_workbook(BytesIO(workbook),read_only=True,data_only=False)
    try:
        projection={}
        for family,sheet in SHEETS.items():
            values=iter(book[sheet].values)
            fields=next(values)
            key,links=fields.index("id"),fields.index("obligation_ids")
            actual=[(row[key],json.loads(row[links])) for row in values]
            expected=[(row["id"],row["obligation_ids"]) for row in compiled["artifacts"][family]]
            if actual!=expected:
                raise ValueError("Workbook projection disagrees with compiled family")
            projection[family]=actual
        return {"matched_families":len(projection),"total_families":len(SHEETS),
                "row_count":sum(map(len,projection.values())),"projection_sha256":digest(projection)}
    finally:
        book.close()


UNLINKED=(
    ("standards_silver","Standards silver","A terminology or specialization match is not sponsor approval."),
    ("public_metadata","Public metadata comparator","A schedule match is not a visit-to-form label."),
    ("multi_source","Independent source agreement","Separate sources must describe the same version and mapping."),
    ("expert","Expert-adjudicated sample","Local decisions do not establish reviewer identity or expertise."),
    ("organizer","Organizer blind score","No scoring workbook is opened or inferred here."),
)


def evidence_ladder(catalog, study: str, version: str, pin: str) -> dict:
    compiled=catalog.view(study,version)
    build=catalog.build(study,version)
    ledger=build["ledger"]
    if not re.fullmatch(r"[0-9a-f]{64}",pin) or any(b.get("protocol_sha256")!=pin for b in
            (compiled["source_binding"],build["source_binding"])):
        raise ValueError("Selected study protocol no longer matches this report request")
    matrix=build_candidate_matrix(ledger,build["library"])
    obs={ob["id"] for ob in ledger["obligations"]}
    candidate_ids={oid for r in matrix["rows"] for oid in r["obligation_ids"]}
    if len(obs)!=len(ledger["obligations"]) or not candidate_ids<=obs:
        raise ValueError("Inconsistent occurrence scope")
    synthetic=build["source_binding"]["protocol_hash_basis"]=="canonical_synthetic_json"
    first=dict(id="synthetic_roundtrip",title="Synthetic workbook round-trip",status="not_applicable",
               description="Only authored synthetic protocols are exercised here.")
    if synthetic:
        first.update(check_projection(compiled,build_workbook(compiled)),status="measured",
                     description="Compared exported row IDs and obligation links with the compiler output. This tests serialization, not clinical correctness.")
    rungs=[first,*[dict(id=k,title=t,status="no_linked_score",description=d) for k,t,d in UNLINKED]]
    metrics=dict(obligation_count=len(obs),candidate_cells=len(matrix["rows"]),candidate_covered_obligations=len(candidate_ids),
                 no_candidate_obligations=len(obs-candidate_ids),strict_draft_rows=len(build["artifacts"]["collation"]),
                 independently_reviewed_available=0,clinical_accuracy=None,justified_abstentions=None,silent_omissions=None)
    run=dict(study_alias=study,version_alias=version,source_basis=build["source_binding"]["protocol_hash_basis"],
             python_version=platform.python_version(),openpyxl_version=openpyxl.__version__,
             independent_reproduction=False,package_py_sha256=digest({
                 p.name:sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob("*.py")}))
    record=dict(run=run,schema="study-evidence-ladder/1",study_id=ledger["study_id"],version=ledger["version"],source_sha256=pin,
                library_sha256=digest(build["library"]),artifact_sha256=digest(build["artifacts"]),
                candidate_sha256=digest(matrix),source_kind="synthetic" if synthetic else "participant",
                metrics=metrics,rungs=rungs,clinical_signoff=False)
    from .evidence_attachment import attach_local
    return attach_local({**record,"record_sha256":digest(record)},os.environ)


def report_html(r: dict) -> str:
    """Escaped, printable snapshot. No external styles, scripts, or aggregated private rows."""
    m=r["metrics"]
    coverage=f'{m["candidate_covered_obligations"]} / {m["obligation_count"]} obligations with a suggestion'
    summary=(("Review candidates",f'{m["candidate_cells"]} form/visit cells; {coverage}'),
             ("Strict draft",f'{m["strict_draft_rows"]} Collation rows, not independently approved mappings'),
             ("No suggestion",f'{m["no_candidate_obligations"]} / {m["obligation_count"]} obligations; justified abstentions vs silent omissions not scored'),
             ("Independent review","0 independently verified expert adjudications; clinical accuracy not evaluated"))
    lines="".join(f"<dt>{k}</dt><dd>{v}</dd>" for k,v in summary)
    rows=[]
    for row in r["rungs"]:
        result={"no_linked_score":"No linked score for this study version","not_applicable":"Not applicable",
                "measured":f'{row.get("matched_families")} / {row.get("total_families")} families compared; {row.get("row_count")} rows'}[row["status"]]
        rows.append(f'<tr><th scope="row">{escape(row["title"])}</th><td>{escape(result)}</td><td>{escape(row["description"])}</td></tr>')
    pins="".join(f"<dt>{k}</dt><dd><code>{r[k]}</code></dd>" for k in
                 ("source_sha256","library_sha256","artifact_sha256","candidate_sha256","record_sha256"))
    attached=""
    if r.get("linked_evaluations"):
        sections=[]
        for link in r["linked_evaluations"]:
            if link["producer"]=="selection_metrics":
                result="; ".join(f'{key.replace("_"," ")} {link[key][0]}/{link[key][1]}' for key in ("reference_precision","reference_recall","coverage"))
                misses=link["reference_misses"]
                result+=f'; reference misses: {misses["cited_pending"]} cited pending, {misses["silent"]} silent'
            else:
                result=f'{link["selected"]} selected; {link["disagreements"]} disagreements; '+", ".join(f'{key}: {n}' for key,n in link["decisions"].items())
            sections.append(f'<p><strong>{escape(link["evaluation_mode"])}</strong>: {escape(result)}. {escape(link["limit"])}<br>Run SHA-256: <code>{link["run_sha256"]}</code></p>')
        attached="<h2>Owner-bound evaluation</h2><p>Study scope asserted by the operator, not by an independent authority. No sponsor or clinical approval.</p>"+"".join(sections)
    from .cell_trace_desk import link
    trace_url=escape(link(r["run"]["study_alias"],r["run"]["version_alias"],r["source_sha256"],r["record_sha256"],html=True),quote=True)
    runner=escape(r["run"]["package_py_sha256"])
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Evidence ladder · Protocol2Proof</title>
<style>body{{font:1rem/1.55 system-ui;color:#173d49;margin:0 auto;padding:1.5rem;max-width:60rem}}h1{{font:2.8rem Georgia;margin:.3rem 0}}table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;vertical-align:top;padding:.55rem;border-bottom:1px solid #c5cccb}}dt{{font-weight:650}}dd{{margin:0 0 .6rem}}code{{overflow-wrap:anywhere}}caption{{text-align:left;font-weight:bold}}@media(max-width:420px){{th,td{{padding:.25rem;font-size:.86rem}}}}</style>
<main><h1>Evidence ladder</h1><p>{escape(str(r["study_id"]))} · Version {escape(str(r["version"]))} · {escape(r["source_kind"])}</p>
<p>One study version, not a pooled score. Technical evidence is not clinical validation.</p>
<h2>Mapping coverage</h2><p><a href="{trace_url}">Inspect the cell decision trace</a></p><dl>{lines}</dl><table><caption>Evidence available for these inputs</caption><thead><tr><th>Evidence type</th><th>Current result</th><th>What it can support</th></tr></thead><tbody>{"".join(rows)}</tbody></table>
{attached}<h2>Record identity</h2><p>SHA-256 over the selected protocol (original bytes or canonical synthetic JSON), normalized inputs, draft outputs and this report. Hashes identify content; they do not authenticate a reviewer.</p><dl>{pins}<dt>Local Python package source fingerprint</dt><dd><code>{runner}</code></dd></dl></main></html>'''
