# Run the local review workbench

Requires Python 3.12. From the repository root, in a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m uvicorn protocol2proof.api:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/**. No account, secret, browser upload or external model
is required. The browser reads the local JSON API. Both demo versions are compiled
from nested source at request time; they are not canned API responses.

| Request | Result |
| --- | --- |
| `GET /api/demo?version=1` | Original LANTERN draft, with a deliberately unresolved external test mapping |
| `GET /api/demo?version=2` | Recompiled amendment: a wider follow-up window and an additional scheduled score, plus row-level diff vs v1 |
| `python -m protocol2proof.service --demo 2` | Same structured build in the terminal, no server needed |

Programmatic entry point: `compile_study(protocol_dict, library_dict)` in
`protocol2proof.service`. It returns `study` (source obligations and pointers),
`artifacts` (eight row families and warnings), `verification` (structural checks),
and `comparison` (absent/null until compared). A supported caller can also feed
`demo.other_protocol()` and `demo.library()` into that function for an independently
authored synthetic study, ORBIT, with a different schedule and a rolling log.

Both protocols and the tiny reference library are synthetic. Missing references,
unsupported mappings and missing vendor codes must remain visible for review.
A successful structural check is **not** proof that clinical rules are valid,
a document is submission-ready, or a human has signed off. Do not use the demo
as a validated clinical system or put confidential participant data in it.
