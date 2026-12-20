# Evidence desk design brief

Reader: a clinical data manager deciding whether a generated draft has an auditable source. The desk is read-only and synthetic. Its dominant interaction is select a draft → inspect exactly the evidence returned. No model or approval button.

Desktop: masthead | blue study strip | counts
         obligation index             | evidence inspector
         artifact family index        | selected artifact
         amendment + verification evidence

Narrow: single column in reading order; select a record jumps to the inspector. Do not hide evidence to fit a screen. Navigation remains semantic even without JavaScript.

Tokens: ink #172d33, paper #faf9f5, paper edge #c6ceca, deep blue #173e67, rust #923f24, teal #076260. System serif display + system sans labels + monospace identifiers. Rectangular rows, restrained numbering and print-like rules distinguish evidence from decoration. Dense on desktop without shrinking body type.

Pre-build critique: a tile dashboard would bury obligations under invented performance indicators. Use one continuous study worksheet instead. Keep sourced page/section/quote next to the selected output and mark missing details explicitly. Critical states get a word, not just colour. Count only real arrays. All generated outputs remain review-only; avoid clinical or regulatory claims.

## Workbench extension
Use a compact action bar for study/version/export, then a single decision desk split into queue and a labeled form. Distinguish a local draft decision from clinical authorization. Source comparison, cross-study delta, and literal evidence lookup are separate labeled panels. An inspector should never silently fall back from missing local inputs to a mock study. Color is redundant to plain-language states. Form errors and stale state must survive refresh of the queue. Use all original typography/spacing tokens; no dashboards of unverified percentages.
