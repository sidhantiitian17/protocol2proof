# Authenticated approved design downloads

1. Get the current activity review hash from the scoped `decision-snapshot` endpoint.
2. Fetch `approved-artifacts?snapshot_sha256=PIN&preview=true` in the same authenticated workspace. The preview is not an attachment and returns `generation_sha256`.
3. Download `approved-artifacts?snapshot_sha256=PIN&generation_sha256=GEN`, optionally adding `&format=xlsx`. Both formats identify the same generation. Workbooks have metadata, eight artifact sheets, and a separate Unresolved sheet.
4. A snapshot change or technical row state/revision change returns HTTP 409. Obtain a new preview rather than reusing the old link. Unpinned downloads, unsupported formats, and conflicting preview arguments return HTTP 422. Replies are not cached.

The server binds the current source, activity decision manifest, technical review tokens/revisions, scoped workspace, and resulting design projection. A generation digest describes the report, not a workbook byte signature or authorization token. XLSX cells use literal strings. Artifact rows require current approved activity lineage and eligible technical review, with additional exact form permission for eCRF and CDASH. Unresolved rows stay outside approved data sheets; neither format confers clinical, sponsor, or regulatory approval.

Two separate sheets, Reviewed CRF and Schedule Candidates, expose current reviewer-selected links including links absent from the strict compiler's artifact rows. Those scheduled candidates are evidence for further visit-specific review, not signed cells. Neither reviewer selection alone nor an empty technical sheet implies standards conformity.

Within the same supported Python, openpyxl, and zlib toolchain, identical generated reports produce identical workbook bytes: member order and ZIP metadata are fixed, and workbook creation/modification metadata use a fixed date. Worksheet XML, provenance, and business values are not rewritten. This is not a cross-toolchain byte-identity or digital-signature guarantee.
