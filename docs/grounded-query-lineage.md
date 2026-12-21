# Read-only questions and lineage graph

Choose the study and version explicitly. Source has a byte (or synthetic JSON)
pin; the separate build digest binds the compiled ledger, draft artifact rows
and companion/source binding. Neither one is reviewer approval. The optional
expected source/build pins in the Python API reject mismatches rather than
answering from a new snapshot. A trusted StudyCatalog must create the build;
never accept a client-provided ledger or treat a stored checksum as proof of
clinical validity.

```sh
python -m protocol2proof.grounded_queries --study lantern --version 1 ask 'What is collected at Intake?'
python -m protocol2proof.grounded_queries --study lantern --version 1 lineage > draft-graph.json
```

Four deterministic English intents, with exact study-scoped names:

* **What is collected at Intake?** / Which activities are scheduled at Intake?
* **When is Comfort score collected?** / At which visits is Comfort score collected?
* **Which draft forms are linked to Intake?** (explicitly eCRF draft links only)
* **Which draft outputs depend on OBLIGATION_ID?** (paste the case-sensitive ID)

`answer(build, question, *, expected_sha256=None, expected_build_sha256=None)`
returns scoped occurrences or draft rows, with obligation pointers and their
source witness digests. Existing timeline, instance and condition qualifiers
remain visible on occurrence rows. Empty, conflicting, ungrounded, stale and
too-large queries return an explicit non-success status rather than inventing
an answer. More than 200 rows is not silently truncated. Unsupported questions
(including medical advice) do not trigger a fallback model or any writes.

`lineage(build, *, expected_sha256=None, expected_build_sha256=None)` exports
a deterministic JSON node/edge list over eight draft families: draft rows link
to the actual contributing obligations, which link to protocol coordinate
witnesses. IDs are scoped to this specific build; every edge endpoint exists.
A dangling obligation or missing source witness refuses the graph as a whole.
Limits: 60,000 nodes and 200,000 edges. This is bounded compiler-output
provenance, not a comprehensive clinical ontology, a database service, or
evidence that all forms/visits are clinically applicable. A zero-match answer
means **no match in this compiled evidence**, not “not required.”

No generative model, arbitrary narrative QA, synonym guessing or remote
service is used. Keep private study answers and exported graphs private.

For draft form answers the selected catalogue item ID, exact compiled-item digest and declared library references are distinct from protocol witnesses. No authority or third-party contents are inferred from a reference string. Occurrence rows retain visit timing and conditions; patient applicability is explicitly not established by this lookup.
