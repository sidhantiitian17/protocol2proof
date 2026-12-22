# Exclusive item-level collection instructions

A library instruction such as “Collect at screening only.” or “Screening only.” is a veto on that **field**, not a direction to administer the form at every screening visit. The draft matcher requires a cited rule cell, a sourced and identified occurrence, and an unambiguous screening label. Missing visits, re-screening, and combined labels do not pass. It abstains on additional qualifications or unsupported phases and recognized but unparsed collection prohibitions. “Required at post-baseline assessments” is a conditional requirement, not a prohibition on collection elsewhere. This does not parse all clinical free text.

A permitted field still needs the existing independent mapping evidence. Other fields on the same form retain their own scope. The verifier checks the original source restriction: stale out-of-scope assignments and lost rule citations on field reuse fail verification. No new sponsor usage, independent approval, or recall gain follows from this filter.

Synthetic regression: `PYTHONPATH=tests python -m unittest test_exclusive_collection_visit`.
