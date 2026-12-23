# Answer guard repair (v0.32)

The v0.31 saved-answer replay is historical. The raw responses are not included in this repository, so the repaired answer guard has not been rescored on them. No new live model inference or private study data is needed to run these synthetic regression tests.

## Problem

Independent synthetic verification reproduced unsupported assertions accepted by v0.31 despite its green CI: a quantity reassigned between subjects, missing collection conditions, status reassigned to another form/visit, incorrect endpoint timepoints and vendor specimen, and conjunction across two distinct activity records. Follow-up tests used the actual protocol-facts-to-passages formatter and found plural record kinds and missing population/edit qualifiers could bypass earlier typed dispatch.

## Repair

- Bind claims to complete typed fields or form–visit–mark tuples. Distinct records' words cannot supply each other's values.
- Require the actual generated protocol kinds, and preserve population and conditional qualifiers. Unrecognized structured patterns abstain rather than use a broad lexical join.
- Restrict joins to source-identified review-item records of the supported kinds; a shared display title is not sufficient.
- Preserve eligible simple, exact source statements and structured range examples. When a paraphrase cannot be validated, the interface shows evidence passages instead.

## Reproducible verification

```sh
python -m unittest discover -s tests -p test_guard_typed_relations.py -v
PYTHONPATH=tests python -m unittest test_claim_integrity test_judge_check -v
python -m unittest discover -s tests -v
node --test web/tests/*.test.mjs tests/shared_reviewed_download.test.cjs tests/shared_amendment_ui.test.cjs
```

The permanent synthetic tests include negative and positive controls and actual fact/passage construction. An independent reviewer replayed a frozen 18-example matrix through both direct and local answer paths (36 route assertions), then an additional 11-example producer-to-answer matrix through both (22 assertions), and 4/4 heading controls (reject declarative headings that omit population conditions; keep neutral headings), all passed on the final reviewed source. The integrated answer-guard blob is `08e7e431a175ecbdfad728316c8a774edcfdb337`. Total 62/62 route assertions. This is a deliberately targeted regression check, not a field accuracy estimate.

The new guard is a conservative rule-based check, not a proof of semantic entailment. More correct paraphrases can be withheld. The entire prototype is draft-only, independent clinical expert review and full CDISC conformance remain pending, and no clinical or regulatory use is claimed.

See [historical benchmark](BENCHMARK.md), [evaluation strategy](EVALUATION.md) and [limitations](LIMITATIONS.md).
