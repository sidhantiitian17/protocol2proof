# Pin a local operational build configuration

A single operator-selected JSON object configures one to sixteen **registered** study/version pairs, report family visibility and an operational backlog budget. A deterministic digest identifies the allowed configuration, not a human operator. It affects the reporting job; it does **not** alter the compiler inputs or loosen validation. The budget counts unresolved draft rows in **all eight families across all selected studies**, even where the visible report only shows one family. It is not a clinical threshold or readiness/approval grade.

Example (synthetic data, no network):

```sh
cat > config.json <<'JSON'
{"schema":"p2p.ops.v1","selections":[{"study":"lantern","version":"1"}],"show_families":["dta","ecrf"],"max_unresolved_rows":0}
JSON
python -m protocol2proof.operational_config --pin < config.json
# Record/approve that digest, then use it independently on the job:
python -m protocol2proof.operational_config --expect-sha256 APPROVED_DIGEST < config.json
```

Exit 0 = within declared backlog budget; 1 = over; 2 = invalid config, source or stale pin. Whitespace, object order and set-like selection order are not semantic. A changed selection, source pin, visible family set or budget needs a new config digest. Report includes each build's digest, its source digest, the semantic config digest, and a digest of the report. This is **not** a complete build provenance/signature mechanism or a schema conformance certificate.

The CLI defaults to the synthetic registry even if the machine has a private kit configured. A private run requires the operator-only CLI flag `--use-configured-kit`, existing `P2P_LOCAL_KIT`, and original `source_sha256` for every non-synthetic study/version selected. Use only local, authorized, de-identified design data. This does not grant or expand access to archive members; compile only through the existing registry. The JSON configuration cannot supply paths, URLs, output filenames, alternative archive member names, clinical rules, executable code, matching weights or approval states. Evidence sources, non-synthetic sponsor templates, identity controls and clinical scoring have separate review paths.
