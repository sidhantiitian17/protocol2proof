# Evidence desk design brief

Reader: a clinical data manager deciding whether a generated draft has an auditable source. The desk is read-only and synthetic. Its dominant interaction is select a draft → inspect exactly the evidence returned. No model or approval button.

Desktop: masthead | blue study strip | counts
         obligation index             | evidence inspector
         artifact family index        | selected artifact
         amendment + verification evidence

Narrow: single column in reading order; select a record jumps to the inspector. Do not hide evidence to fit a screen. Navigation remains semantic even without JavaScript.

Tokens: ink #172d33, paper #faf9f5, paper edge #c6ceca, deep blue #173e67, rust #923f24, teal #076260. System serif display + system sans labels + monospace identifiers. Rectangular rows, restrained numbering and print-like rules distinguish evidence from decoration. Dense on desktop without shrinking body type.

Pre-build critique: a tile dashboard would bury obligations under invented performance indicators. Use one continuous study worksheet instead. Keep sourced page/section/quote next to the selected output and mark missing details explicitly. Critical states get a word, not just colour. Count only real arrays. All generated outputs remain review-only; avoid clinical or regulatory claims.
