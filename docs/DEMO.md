# Five-minute demo

Start the app with the kit and AI on, then run **Build with AI** once for DIAB-401 before you present. With `--ai-cache`, the next build takes seconds.

| Time | Do this | Say this |
| --- | --- | --- |
| 0:00 | Open DIAB-401 | "37 activities became forms, fields, checks and SDTM variables. No typing." |
| 0:30 | Select **HbA1c** | "One click shows its visits, its endpoints, its form and every output that depends on it." |
| 1:00 | Press **Build with AI** | "The library has no form for ten needs in this study. The model fills the gaps, and each suggestion is checked and labelled AI." |
| 1:45 | Select a form marked **New**, then **SDTM variables** | "The new form now has CDASH variables and SDTM targets." |
| 2:15 | Press **Clear**, enter your name and approve the exact matches | "A person decides. Each decision is recorded." |
| 2:45 | Ask: *Which visits collect HbA1c?* | "The answer cites its sources. If the protocol has no answer, it says so." |
| 3:15 | Press **Try a change**. Set Visit 7 to ±7 days | "These teams and outputs are affected, and I can download the regenerated drafts." |
| 4:00 | Open CARD-501 version 2.0 and tick **Changes since 1.0** | "The amendment is marked in the graph, before and after." |
| 4:30 | **More options → Download study package** | "Ten workbooks in the library's own layout, with lineage for every component." |

**If the model is unavailable:** everything except Build with AI and written answers still works. Say so and carry on.

**Likely questions**

- *Why not let the model do everything?* Rules already match the two sample Collation Lists, and they give the same answer every time. The model is used where rules leave a gap.
- *What stops it inventing things?* Its answers must fit a fixed format, use variables that exist in the library or the standard, and cite supplied text. Anything else is refused.
- *Is it clinically validated?* No. It produces drafts for reviewers.
- *Is there a fuller graph?* Yes. Choose **••• → Full workspace → Planning & lineage**, then type a name such as *HbA1c* and select it. The left side shows what it comes from, and the right side shows what depends on it. Select any box to move to it. It follows one item at a time and does not draw the whole study as one network.

![Detailed lineage for one activity of an invented study](images/lineage-map.png)

- *How would you add electronic signatures under 21 CFR Part 11?* We have the first part, in a separate service. **It is not Part 11 compliant**, and it holds invented studies unless an operator configures otherwise.

| | Today |
| --- | --- |
| Main app | Reviewer names are typed, not verified |
| Shared service (`shared_workbench.py`) | HTTPS, one account per person, reviewer and viewer roles, access per study version. The server records who decided |
| Still needed for Part 11 | Signing in again to sign, the meaning of each signature, a tamper-evident audit trail, single sign-on or MFA, record retention and formal validation |

Set it up with [SHARED-SYNTHETIC.md](SHARED-SYNTHETIC.md) before the demo if you plan to show it.
