# Sealed synthetic amendment exercise

ALDERGLASS is a fictional, participant-free source pair and library, not an actual sponsor submission or a clinical validation set. A new EDC visit is required in the amendment; it must not expand a transfer. Two different vendor registrations match a separate conditional reserve activity. The declared contract requires abstention, not a guessed code. No clinical management threshold or applicable SDTM target was supplied.

The input and independently *specified* expected answers were committed together, before running the existing v0.11 compiler on this new case. They were authored by one software tester, not independent clinical reviewers. The case is now visible and is a **regression**, not a reusable unseen evaluation.

## Reproduce the two roles

For the included public sample the manifest SHA-256 is `a4aa56817c8ac388e3e34b755e30fb9ff21f4836e5a68a6c0d2fc2f630918fe6`. For a new exercise the owner freezes all four file hashes, the primary endpoint, and the compiler revision *before* giving the runner the sources. The runner receives just the two protocol JSON files, catalog and manifest; the evaluator keeps the oracle out of that directory. No uploads or remote endpoints are needed.

```sh
P=tests/fixtures/holdout/alderglass
PIN=a4aa56817c8ac388e3e34b755e30fb9ff21f4836e5a68a6c0d2fc2f630918fe6
python -m protocol2proof.sealed_holdout "$P" --manifest-sha256 "$PIN" --predict > prediction.json
sha256sum prediction.json
# Owner records the submitted digest before revealing the oracle or results.
python -m protocol2proof.sealed_holdout "$P" --manifest-sha256 "$PIN" \
  --grade prediction.json --prediction-sha256 DIGEST_RECORDED_BY_OWNER
```

The evaluator only needs the manifest, oracle and submitted prediction bytes. A digest detects mismatches; it does not identify a human or prevent a dishonest operator from replacing both the digest and file. Use independently timestamped, access-controlled commits or equivalent custody for real blind evaluations. Never republish private sources, answers or outputs. The combined convenience command (omit `--predict` and `--grade`) is **not** independently blinded.

## What gets scored

Both revisions go through `compile_study`, the production review store, draft XLSX serialization and XLSX parsing. The grade uses the ledger for scheduled activities and the re-opened workbooks for eCRF fields, Collation, vendor, report, threshold and SDTM values. It also checks the amendment diff, simulated rejection and decision history. The two exports must carry all eight nonempty families; all exported columns/rows must match their draft inputs, including nested data. All 28 checks must pass. Exit 0 means the bounded synthetic observations match the frozen oracle; exit 1 means a scored mismatch; exit 2 means unusable inputs/output, not a failing prediction.

Baseline ALDERGLASS result: 28/28 predefined software assertions; one deliberately unresolved vendor registration blocked, stale decision refused and one simulated rejection recorded. Five amendment schedule cells vs four initially. Results do not measure clinical recall, performance on other studies, arbitrary narrative support, or standards certification. The binary score deliberately does not aggregate clinical importance. Different study shapes (e.g. independent schemas for other review actions) need a separately preregistered contract. Real clinical grading still requires a new withheld study, blinded independent reviewers and authoritative sponsor evidence.

Scope of the oracle: form-field and vendor observations are joined to activity/visit. Report IDs, non-null SDTM targets and numeric thresholds are checked as lists, not general rule→report, source→target or population→threshold tuples. Here the latter two expected lists are empty and the sole report ID is fixed; this cannot detect incorrect permutations in richer datasets. A future holdout with populated links must freeze tuple-level expectations before any predictions. Workbook parity tests detect serialization mismatches, not independently correct clinical links.
