# Private, blinded form review

This is a local file exchange, not a clinical approval or a central reviewer identity service.
Only use authorized study metadata. Never commit or upload the pack, ballots, or decisions.
The pack contains protocol text and dictionary metadata. Restrict access to the study team.

1. Keep an independent raw protocol and the normalized permitted catalogue. With private file permissions:
   `umask 077; python -m protocol2proof.form_review pack --protocol protocol.json --library library.json > pack.json`.
   Record the canonical SHA-256 printed on stderr in an independent register **before** opening any compiler suggestions.
   This includes every parsed obligation (whether matched or not), an alphabetically keyed form catalogue, and the exact input-byte digest.
   Check that the source schedule is complete yourself: a parser omission is not represented in the denominator.
2. For each of two independent reviewers run
   `python -m protocol2proof.form_review ballot --pack pack.json --pack-pin "$PACK" --reviewer reviewer-A > A.json`.
   Give each reviewer the pack, original evidence and **only their own ballot**. Do not show predictions
   or each other's answers. For each obligation use `classified` plus a dictionary of form OIDs
   labelled `required`, `optional`, `excluded`, or `unknown`. Alternatively use `no_form` for
   an affirmative no-form determination, or `unknown` when evidence is missing (empty choices for both).
   Cite an exact evidence pointer belonging to that obligation and record a rationale. Unlisted
   forms are **unassessed**, not negative. Out-of-dictionary form needs are unknown; explain in the rationale.
3. Freeze each completed ballot's canonical digest independently (canonical JSON: Python `json.dumps(value,
   ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)` encoded UTF-8 and SHA-256).
   Give both ballots to a separate adjudicator. The `disputes` subcommand (same parameters as `settle`, without `--decisions`) exports just the disagreements, their two source-cited votes, and blank resolution rows. The adjudicator records one normal ballot row per disputed obligation,
   including rationale. Use an empty JSON array if all labels and form choices agree.
   `python -m protocol2proof.form_review settle --pack pack.json --pack-pin "$PACK" --first A.json --first-pin "$A" --second B.json --second-pin "$B" --adjudicator reviewer-C --decisions decisions.json > final.json`
4. Freeze the emitted reference digest BEFORE seeing predictions. On unchanged private sources:
   `python -m protocol2proof.form_review score --protocol protocol.json --library library.json --reference final.json --reference-pin "$REF" --pack-pin "$PACK"`.
   Required recall counts obligation/form pairs, not projected visit columns. Known precision counts
   required correct against explicitly excluded emissions. Unassessed emissions, optional emissions
   and unknown obligations are reported separately; do not present known precision as overall precision.
   Re-freeze in a fresh blinded exercise after source or catalogue changes.

Distinct reviewer labels are necessary but **do not verify** identities, training, label quality, actual independence, or when a digest was frozen.
No threshold, state transition, or sponsor authorization follows from this tool. It does not write back to the compiler.
