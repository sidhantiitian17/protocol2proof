"""Read-only projection of considered form/visit candidates. No reference labels in generation."""
from hashlib import sha256
from html import escape
import re
from urllib.parse import urlencode

from .blind_validation import digest


def _require(test):
    if not test:
        raise ValueError("Inconsistent cell-trace scope, provenance or counts")


def _identity(row):
    v=(row.get("form_oid"),row.get("encounter_id"))
    _require(all(isinstance(k,str) and k.strip() for k in v))
    return v


def _locators(values):
    _require(isinstance(values,list) and values and all(isinstance(x,str) and x.strip() for x in values))
    # Export only bounded pointer-shaped coordinates, never field contents, narrative, or absolute local paths.
    def coordinate(value):
        if len(value)<=1024 and (re.fullmatch(r"/(?:study|visits|studyDesigns)(?:/[A-Za-z0-9_.~%-]+)+",value) or
                re.fullmatch(r"[\w .()-]+\.(?:xlsx|json)#(?:/[\w.~/-]+|[\w .()-]+![A-Z]{0,3}[0-9]+)",value) or
                re.fullmatch(r"(?:fixture|protocol|cat|catalogue|p):[\w./-]+",value)):
            return value
        return "locator-sha256:"+sha256(value.encode()).hexdigest()
    return sorted({coordinate(x) for x in values})


def project(base, matrix, trace):
    for source in (matrix,trace):
        _require((source["study_id"],source["version"])==(base["study_id"],base["version"]) and
                 source["clinical_signoff"] is False and source["review_only"] is True and isinstance(source["rows"],list))
    _require(trace.get("schema")=="candidate-decision-trace/1")
    seen=set()
    rows=[]
    for r in matrix["rows"]:
        k=_identity(r);_require(k not in seen);seen.add(k)
        rows.append({"form_oid":k[0],"encounter_id":k[1],"status":"emitted_review_candidate"})
    for r in trace["rows"]:
        k=_identity(r); _require(k not in seen and r.get("clinical_signoff") is False and
                                isinstance(r.get("witnesses"),list) and r["witnesses"]); seen.add(k)
        reasons=[]
        for w in r["witnesses"]:
            code=w.get("reason_code"); _require(isinstance(code,str) and re.fullmatch(r"[A-Z][A-Z0-9_]{1,80}",code))
            reasons.append(dict(code=code,source=_locators(w.get("source_evidence")),catalogue=_locators(w.get("catalogue_evidence"))))
        rows.append({"form_oid":k[0],"encounter_id":k[1],"status":"considered_not_emitted","reasons":reasons})
    m=base["metrics"]
    _require(m["candidate_cells"]==len(matrix["rows"]) and type(m["strict_draft_rows"]) is int and m["strict_draft_rows"]>=0)
    counts=dict(emitted_review_cells=len(matrix["rows"]),considered_not_emitted_cells=len(trace["rows"]),
                strict_draft_rows=m["strict_draft_rows"],reference_universe=None,unlinked_reference_cells=None,
                independently_adjudicated_insufficient=None)
    result=dict(schema="review-cell-desktop/1",study_id=base["study_id"],version=base["version"],protocol_sha256=base["source_sha256"],
                build_sha256=base["record_sha256"],decision_trace_sha256=digest(trace),candidate_matrix_sha256=digest(matrix),
                counts=counts,rows=rows,clinical_signoff=False,review_only=True)
    return {**result,"record_sha256":digest(result)}


def for_study(catalog,study,version,protocol_sha256,build_id):
    from .candidate_matrix import build_candidate_matrix,build_candidate_decision_trace
    from .evidence_ladder import evidence_ladder
    base=evidence_ladder(catalog,study,version,protocol_sha256)
    _require(base["record_sha256"]==build_id)
    bound=catalog.build(study,version)
    matrix=build_candidate_matrix(bound["ledger"],bound["library"])
    trace=build_candidate_decision_trace(bound["ledger"],bound["library"])
    _require(base["candidate_sha256"]==digest(matrix))
    return project(base,matrix,trace)


def link(study,version,protocol_sha256,build_id,*,html=False):
    route="/api/cell-trace/report" if html else "/api/cell-trace"
    return route+"?"+urlencode(dict(study=study,version=version,protocol_sha256=protocol_sha256,build_id=build_id))


def render(r,download_url):
    counts=r["counts"]
    summaries=[
        ("Emitted review candidates",counts["emitted_review_cells"],"Distinct proposed form/visit or log cells; not approvals."),
        ("Considered, not emitted",counts["considered_not_emitted_cells"],"A matcher decision with both protocol and catalogue citations. Not a clinical determination."),
        ("Strict draft",counts["strict_draft_rows"],"Collation rows; not necessarily distinct form/visit cells."),
        ("Unlinked reference cells",None,"Not measured: no exact reference comparison was used to generate this trace."),
        ("Independently adjudicated insufficiency",None,"Not measured: an automated reason or self-attested ballot is not an independent clinical label.")]
    summary="".join(f'<dt>{name}: <strong>{n if n is not None else "Not measured"}</strong></dt><dd>{description}</dd>' for name,n,description in summaries)
    rendered=[]
    for row in r["rows"]:
        coords=[]
        for w in row.get("reasons",[]):
            coords.append(f'<details><summary>{escape(w["code"])}</summary><p>Protocol: {escape(", ".join(w["source"]))}<br>Catalogue: {escape(", ".join(w["catalogue"]))}</p></details>')
        label="Considered, not emitted" if coords else "Emitted for review"
        rendered.append(f'<tr><th scope="row">{escape(row["form_oid"])}</th><td>{escape(row["encounter_id"])}</td><td>{label}{"".join(coords)}</td></tr>')
    body="".join(rendered) or '<tr><td colspan="3">No considered or emitted cells in this run. This does not establish that no forms are needed.</td></tr>'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cell decision trace · Protocol2Proof</title><style>body{{font:1rem/1.5 system-ui;color:#193c48;margin:1.5rem auto;padding:0 1rem;max-width:56rem}}
h1{{font:2.5rem Georgia}}dt{{margin-top:1rem}}dd{{margin:0}}table{{border-collapse:collapse;table-layout:fixed;width:100%}}td,th{{text-align:left;vertical-align:top;padding:.4rem;border-bottom:1px solid #abb;overflow-wrap:anywhere}}a,code{{overflow-wrap:anywhere}}</style>
<main><h1>Cell decision trace</h1><p>{escape(str(r["study_id"]))} · Version {escape(str(r["version"]))}</p>
<p>These are decisions the matcher actually considered, not all possible clinical obligations. No clinical accuracy or justified-abstention rate is inferred.</p>
<dl>{summary}</dl><h2>Form and visit decisions</h2><table><thead><tr><th>Form</th><th>Visit or log</th><th>Outcome and evidence</th></tr></thead><tbody>{body}</tbody></table>
<p><a href="{escape(download_url,quote=True)}" download="private-cell-trace.json">Download cell trace (JSON)</a></p>
<p>Build SHA-256: <code>{r["build_sha256"]}</code><br>Trace record SHA-256: <code>{r["record_sha256"]}</code></p></main></html>'''
