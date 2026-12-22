# Optional XPORT v5 compatibility rehearsal

The [Verisian SQL engine v1.0.0 source](https://github.com/verisianHQ/cdisc-rules-engine/tree/4a734105540a83f1df80d061df5049bd4b6bda4d) reads XPT or SAS7BDAT; it skips Dataset-JSON. The distinct upstream [CDISC pandas engine](https://github.com/cdisc-org/cdisc-rules-engine/blob/main/docs/quick-start.md) supports Dataset-JSON 1.1 without conversion. Use this bridge only to rehearse the first route with **locally authored, synthetic trial-design data**. This bridge is not a general exporter, not clinical review, and not a regulator-ready XPT submission.

Run with Python and the optional independent reader pandas (tested version: 2.2.3) in an isolated environment:

```sh
python -m protocol2proof.xpt_bridge synthetic-trial-design.zip synthetic-xpt-rehearsal.zip --synthetic-fixture
python -m unittest discover -s tests -p test_xpt_bridge.py
```

The output ZIP contains five datasets in `xpt/` and a separate `receipt.json`. If operating an authorized, correctly pinned engine separately, point its data directory at the extracted `xpt/` folder and select `-ft xpt`. No engine is installed or run by this command. Keep both the original ZIP and receipt: the XPT does not contain Dataset-JSON OIDs, the source timestamp, or a provenance ledger. Receipt binds the original ZIP, individual source JSON members, metadata, row counts, and individual XPT hashes. It does **not** authenticate authors, prove approval, or upgrade authority.

The bridge accepts the application's Dataset-JSON 1.1 TA/TE/TV/TI/TS layout, numeric integers within exact portable-reader bounds and ordinary missing, printable ASCII strings with no leading/trailing whitespace, and bounded labels/declared column widths. It refuses unknown metadata, non-representable text/numbers, partial source sets, or mismatched row/order/type/name/label/width/value recovery. None are silently padded, truncated, transliterated, case converted, coerced, or interpreted as clinical rules. XPORT storage padding itself uses the format's space padding and does not represent input text. Tests use independent pandas XPORT load; unsupported input exits 2 before writing the output archive. A round-trip is compatibility evidence only, never evidence that any SDTM conformance rule was executed.

The record layout is based on the [SAS XPORT v5 technical paper](https://support.sas.com/content/dam/SAS/support/en/technical-papers/record-layout-of-a-sas-version-5-or-6-data-set-in-sas-transport-xport-format.pdf). No sponsor, kit or subject data is included.

## What has actually been exercised

The source pin above is the release target listed by [CDISC](https://www.cdisc.org/ja/node/10022).
The Linux x86-64 / Python 3.12 wheel lock in `tools/core-sql-linux-py312.lock` covers
the 55 binary distributions for this rehearsal only; their SHA-256 digests were compared
with the non-yanked files published on PyPI. Neither these packages nor the engine are
dependencies of the web application. Source-download provenance and a wheel hash are
not claims that the upstream code is free of defects.

Two fixed cases go through the application's own Dataset-JSON exporter. Both contain
one invented record per domain. The only change in the mutation is TA.ETCD: its element
no longer appears in TE. The pinned SDTMIG 3.4 package assigns this condition to
CORE-000173 for TA; a useful differential result must observe the actual rule succeeding
in baseline TA and recording a finding in mutation TA. The other four XPTs must be identical.
The baseline is not represented as a complete, clinically valid submission.

The isolated development run reached PostgreSQL initialization. The host refused
creation of a Unix-domain socket before the engine evaluated a rule. **No real rule result
was observed on this host**; passes, findings, skips and execution errors are unavailable,
not zeros. The upstream dictionary lists 562 SDTMIG 3.4 rule IDs; that's an inventory,
not an executed count. Round-trip and parser tests are separate evidence. Neither
engine startup, an exit code, nor a synthetic negative control confers clinical or
sponsor approval.

`protocol2proof.core_check` remains the separate legacy Pandas-format adapter; do not
point it at the SQL release. In particular, **never** configure the SQL experiment with
the address of an existing PostgreSQL database. Only a disposable per-run instance and
invented data are appropriate here.

### Independent execution on an authorized machine

`tools/core-sql-manual.sh` is a **manual-only** runner for these two invented cases.
It is not a production endpoint or an automatic pull-request workflow. On an approved
Linux/amd64 host with a working rootless container runtime, pre-load a trusted official
Python 3.12 Debian image by immutable digest; acquire the pinned public git objects and
hash-matching wheels separately. The runner performs **no pulls**. Run from the project
repository with paths to that public checkout and wheelhouse:

```sh
bash tools/core-sql-manual.sh /path/to/verified/public/verisian /path/to/wheelhouse python@sha256:<verified_digest>
```

Use the actual pinned image digest in place of the placeholder. The non-root container
has no external network, host database, private workspace or credentials mounted. Its
disposable database and reports stay in temporary storage; only aggregate diagnostics are
printed. Exit 0 means the **specific mutation** was detected, not that every rule passed.
Missing engine, wrong input identity or missing target evidence is not success. No
hosted run was triggered by the implementation of this rehearsal.
