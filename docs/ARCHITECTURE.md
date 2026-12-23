# Protocol2Proof — Engineering Architecture & Low-Level Design

| Document property | Value |
|---|---|
| Baseline | v0.32 source-binding repair, commit `70ef798` |
| Scope | Local draft workbench, strict compiler, optional AI and separate synthetic shared service |
| Audience | Software engineers, reviewers, maintainers and technical evaluators |
| Status | As-built prototype design plus explicitly identified production-readiness recommendations |

[Back to README](../README.md) · [Requirement map](REQUIREMENTS.md) · [Limitations](LIMITATIONS.md) · [Runbook](RUN.md)

> This document describes software architecture, not qualification for clinical or regulatory use. Diagrams model implemented behavior unless marked conceptual or proposed. Clinical validity, full CDISC CORE conformance, validated operations and independent expert review remain outstanding.

## 1. Architectural decisions and boundaries

| Decision | Rationale | Trade-off |
|---|---|---|
| Modular Python monolith | Single local installation; clear domain modules; no network required for deterministic generation | No independent horizontal scaling of services |
| Rule-first processing | Reproducible library reuse and explicit gaps | Rules are configuration and catalogue dependent |
| Optional LLM adapters | Add suggestions without making a provider a prerequisite | Latency, cost, output ambiguity, and egress must be controlled |
| Append-only review events | Retain decision history and detect stale work | SQLite and in-process locks are not a distributed ledger |
| Source-pinned artifacts | Bind decisions to the selected protocol version and dependency hashes | Changes can cause conservative re-review |
| Local default; separate shared service | Avoid exposing unauthenticated local tooling to a network | Shared service has a narrower synthetic dataset and scope |

### 1.1 Runtime topology

```mermaid
flowchart TB
    subgraph Host["Single local machine / trusted operator"]
        Browser["Browser · home.html / home.js"]
        Boot["judge_setup.py"]
        Launcher["__main__.py · isolated child launcher"]
        subgraph Process["Uvicorn + FastAPI"]
            API["api.create_app"]
            Catalog["StudyCatalog"]
            Desk["DraftDesk"]
            Core["Core · optional"]
            Strict["compile_study"]
            API --> Catalog
            API --> Desk
            Desk --> Catalog
            Catalog --> Strict
            API --> Core
            Core --> Desk
        end
        Kit[("Invented kit or selected ZIP")]
        Store[("SQLite · mapping decisions / values")]
        Cache["Optional CLI model-response cache"]
        Boot --> Launcher --> API
        Browser <-->|"HTTP loopback only"| API
        Catalog --> Kit
        Desk <--> Store
        Core -.-> Cache
    end
    Provider["Selected cloud API / logged-in CLI / local model"]
    Core -.->|"explicitly enabled and authorized"| Provider
    subgraph Separate["Separate opt-in synthetic HTTPS service"]
        Shared["shared_workbench"]
        Auth["Account + workspace / study-version grants"]
        SharedDB[("Workspace-specific SQLite")]
        Shared --> Auth
        Shared --> SharedDB
    end
```

The default judge launcher starts an isolated Python child with a synthetic ZIP when no kit is supplied. It does not propagate arbitrary environment variables; direct-provider credentials cross through a private input pipe. The local API restricts Host and mutating request origins; it is not a multi-tenant service. The separate HTTPS service does not mount the local API or accept private participant kits.

## 2. Component design (LLD)

### 2.1 Runtime components and dependencies

```mermaid
classDiagram
    direction TB
    class StudyCatalog {
        +list()
        +view(study, version)
        +build(study, version)
        +register(study, version, payload, digest)
        +source(study, version, pointer)
        +compare(study, version, otherStudy, otherVersion)
    }
    class DraftDesk {
        +items(study, version)
        +view(study, version, reviewed, rules_only)
        +package(study, version, reviewed)
        +lineage_map(study, version, element)
        +planning_preview(study, version, body)
        +changes(study, version, since)
    }
    class MappingStore {
        +history(study)
        +add(study, version, decisions)
    }
    class ValueStore {
        +history(study, version)
        +add(study, version, reviewer, entries, expected_revision)
    }
    class Core {
        +start(study, version)
        +status(study, version)
        +answer(study, version, question)
        +design(study, version)
        +fields(study, version)
        +cases(study, version)
    }
    class Codex {
        +ask(task, study, payload)
        +prompt(task, body)
        +command(task, folder)
        +environment()
    }
    class Claude
    class Antigravity
    class Local
    class JudgeClient {
        -request(task, body)
        -output(response)
    }
    DraftDesk --> StudyCatalog : reads source
    DraftDesk --> MappingStore : lazily initialized
    DraftDesk --> ValueStore : lazily initialized
    Core --> DraftDesk : reads gaps and saves suggestions
    Core --> Codex : common client interface
    Codex <|-- Claude
    Codex <|-- Antigravity
    Codex <|-- Local
    Codex <|-- JudgeClient
```

The diagram intentionally omits private members unrelated to the build path; Python utility modules remain functions rather than fictitious service classes.

| Module | Key class/function | Inputs → outputs / invariant |
|---|---|---|
| `service.py` | `StudyCatalog`, `compile_study` | Source selection and normalized library; strict artifacts + verification, never approval |
| `ingest.py` | `load_protocol` | USDM payload → typed ledger, explicit identities, schedule and warnings |
| `library.py` | `load_library_zip` | Bounded library archive → normalized catalogue and diagnostics |
| `reconcile.py` | `compare_docx` | Word source + ledger → reconciliation details |
| `collection.py`, `downstream.py` | `build_collection`, `build_downstream` | Ledger and catalogue → collection and downstream artifact families |
| `review.py` | `verify`, `compare` | Ledger/artifacts/citations → consistency findings and differences |
| `study_drafts.py` | `DraftDesk`, `suggest`, `build` | Study + library + configured rules + scoped decisions → candidate tables and lineage |
| `draft_proposals.py` | `proposals`, `metadata`, `fill` | Unresolved fields → proposed metadata and gap suggestions |
| `draft_values.py` | `ValueStore`, `check_values` | Validated entries + revision → append-only field/value events |
| `ai_core.py` | `Core`, `fits`, `supported` | Structured task + scoped evidence → validated suggestions or refusal |
| `ai_guard.py` | `bound_statement`, `lost_conditions`, `cdash_related` | Candidate words and typed evidence → conservative support check |
| `draft_lineage_map.py` | `build`, `focus` | Source and draft nodes → directed adjacency and focused upstream/downstream reach |
| `draft_whatif.py` | `preview`, `options` | Source-pinned edit → hypothetical document; no persisted amendment |
| `delivery.py` | `package`, `trace` | Draft tables, history, quality and lineage → XLSX package |

### 2.2 Two independent build paths

```mermaid
flowchart TD
    P["Selected protocol"] --> C["StudyCatalog"]
    L["Normalized library"] --> C
    C --> A["Strict compiler · compile_study"]
    C --> B["Reviewable draft · DraftDesk"]
    A --> I["ingest.load_protocol"]
    I --> K["collection.build_collection"]
    K --> D["downstream.build_downstream"]
    D --> V["review.verify"]
    V --> R["Strict draft / readiness blockers"]
    B --> M["suggest + study_items"]
    M --> S["with_state · scoped review history"]
    S --> F["build · form, field, visit and metadata rows"]
    F --> G["draft_values + new-field proposals"]
    G --> Q["draft_quality · open items"]
    Q --> T["Lineage and workbook delivery"]
```

The strict compiler and draft desk use separate review paths and must not be presented as interchangeable approval systems.

## 3. Protocol intake and draft generation

### 3.1 Intake

Local launch selects either the invented demo kit or a supplied archive. A separate upload path accepts a single USDM protocol version, rejects invalid IDs and conflicting duplicate versions (an identical re-upload is a no-op), and stages the source before registration. Uploaded protocol versions are limited to eight at up to 32 MB each; source data is in memory until shutdown. Direct judge API egress is restricted to initial permitted studies.

```mermaid
sequenceDiagram
    actor U as Reviewer
    participant W as Browser UI
    participant A as FastAPI
    participant I as draft_intake.open_protocol
    participant C as StudyCatalog
    participant D as DraftDesk
    U->>W: Choose USDM JSON
    W->>A: POST /api/study-draft/protocol
    A->>I: Bounded raw body
    I->>I: Parse, check version and references
    alt Invalid or conflicting duplicate source
        I-->>A: IntakeRefused
        A-->>W: HTTP 400
    else Source is admissible
        I->>D: Validate staged draft view
        I->>C: Register source with identity and digest
        C-->>A: Study/version available
        A-->>W: Intake result
    end
```

### 3.2 Draft calculation and review

```mermaid
sequenceDiagram
    actor U as Reviewer
    participant W as home.js
    participant A as study_drafts routes
    participant D as DraftDesk
    participant C as StudyCatalog
    participant M as MappingStore
    participant V as ValueStore
    U->>W: Select study and version
    W->>A: GET /api/study-draft
    A->>D: view(study, version)
    D->>C: Read source and bind library/rules
    D->>D: suggest + study_items, pin dependencies
    D->>M: history(study)
    M-->>D: Ordered decision events
    D->>D: Derive latest state, stale flags and review token
    D->>V: history(study, version)
    V-->>D: Ordered value events
    D->>D: Build tables, attach proposals/quality/lineage
    D-->>A: Preview, items, gaps and open issues
    A-->>W: Bounded JSON view
    U->>W: Review item and approve or reject
    W->>A: POST /api/study-draft/decisions
    A->>D: Recompute current view
    A->>A: check_decisions + dependency pin
    A->>M: add(study, version, decisions)
    alt Token or latest sequence changed
        M-->>A: Conflict
        A-->>W: HTTP 409 reload required
    else Current validated snapshot
        M->>M: BEGIN IMMEDIATE, append events
        A-->>W: Recorded count
        W->>A: Refresh draft
    end
```

Matching is rule and catalogue driven. Exact eligible matches can be batch-approved. New forms, modifications, rejected candidates and ambiguous selections require individual judgment; an explicit reason is needed for rejection or material override. A source, rules, library or selected dependency change can invalidate prior decisions. The local reviewer name is self-declared, not authenticated.

## 4. Persistence, identity and auditability

### 4.1 Physical SQLite tables (local draft path)

```mermaid
erDiagram
    mapping_decisions {
        INTEGER id PK
        TEXT ts
        TEXT study
        TEXT version
        TEXT key
        TEXT action
        TEXT forms
        TEXT new_name
        TEXT new_log
        TEXT reviewer
        TEXT reason
        INTEGER bulk
        TEXT dep_hash
        TEXT parts
        TEXT modification
    }
    draft_values {
        INTEGER id PK
        TEXT ts
        TEXT study
        TEXT version
        TEXT key
        TEXT value
        TEXT basis
        TEXT reviewer
    }
```

These are the actual local draft tables in `MappingStore` and `ValueStore`. No physical foreign key joins these tables; `study`, `version`, keys and digest-based receipts bind their application scope. A strict-workflow store and the separate authenticated shared service have distinct persistence contracts.

| Data | Authority / storage | Lifetime and safeguards |
|---|---|---|
| Source protocol + library | Selected ZIP, normalized input/cache or registered memory source | Source digest and stable identities; original ZIP not modified |
| Derived views | In-process cache and regenerated tables | Version and source scoped; not the authoritative decision record |
| Mapping events | `mapping_decisions` | Append-only triggers; latest sequence checked within write transaction |
| Supplied value events | `draft_values` | Append-only triggers; expected revision checked within write transaction |
| Value review receipt | Special value-review event and basis digest | Snapshot reviewed only if receipt equals current calculated basis |
| AI job state | In-memory map keyed by study/version | Lost on restart; saved values can remain if the operator has configured persistence |
| Output files | Generated in response or downloaded | Labelled draft, reviewed-local or hypothetical as appropriate; external retention is operator-owned |

Stores default to SQLite `:memory:`. Explicitly configured legacy local runtime can use `P2P_REVIEW_DB`; the isolated judge launcher does not inherit this variable. This is not tamper-evident audit storage. A trusted operator can access files; production backup and controls require separate implementation.

### 4.2 Conceptual domain relationships (not database tables)

```mermaid
erDiagram
    STUDY ||--o{ PROTOCOL_VERSION : contains
    PROTOCOL_VERSION ||--o{ ACTIVITY : defines
    PROTOCOL_VERSION ||--o{ VISIT : schedules
    PROTOCOL_VERSION ||--o{ ENDPOINT : declares
    ACTIVITY ||--o{ OCCURRENCE : appears_as
    VISIT ||--o{ OCCURRENCE : contains
    ACTIVITY ||--o{ MAPPING_CANDIDATE : proposes
    MAPPING_CANDIDATE }o--o{ FORM : references
    FORM ||--o{ FIELD : contains
    FIELD ||--o{ TARGET_PROPOSAL : maps_to
    MAPPING_CANDIDATE ||--o{ REVIEW_EVENT : reviewed_by
    PROTOCOL_VERSION ||--o{ ARTIFACT : yields
    ARTIFACT ||--o{ LINEAGE_RECORD : cites
```

Relationships reflect evidence-bearing associations rather than blanket guarantees. A form's presence does not prove every field was collected at a specific activity; lineage must preserve exact occurrence and source scope. Endpoints and artifacts must be linked where supported, not by a fabricated universal association.

### 4.3 Review lifecycle (conceptual states)

```mermaid
stateDiagram-v2
    [*] --> Suggested
    Suggested --> Approved : explicit human approval
    Suggested --> Rejected : human rejection with reason
    Suggested --> Suggested : AI recommendation only
    Approved --> Stale : dependency pin changes
    Rejected --> Suggested : reconsideration
    Stale --> Suggested : reload and review
    Approved --> ReviewedExportEligible : all blocking items resolved
    ReviewedExportEligible --> Stale : input or decision invalidates receipt
    ReviewedExportEligible --> [*] : local reviewed package generated
```

The final export state is derived eligibility, not a persisted approval or clinical sign-off. Value review requires a separate current snapshot; AI suggestions are not reviewed values. Non-blocking open items can remain in a reviewed local rehearsal.

## 5. AI orchestration and answer guard

### 5.1 Build job

```mermaid
sequenceDiagram
    participant W as Browser
    participant A as AI route
    participant C as Core
    participant D as DraftDesk
    participant P as Provider adapter
    participant G as Schema / semantic guards
    participant V as ValueStore
    W->>A: POST /api/study-draft/ai
    A->>A: Verify enabled provider and authorized study
    A->>C: start(study, version)
    C->>D: Validate current draft and gaps
    C->>C: Reuse active job or start background thread
    A-->>W: Job state and steps
    loop Design, fields, cases, eligibility text
        C->>P: Structured task with bounded evidence
        P-->>G: Candidate response
        alt Invalid, unsupported or conflicting
            G-->>C: Refusal or unresolved item
        else Valid draft suggestion
            G-->>C: Candidate with source/basis
            C->>V: Append AI-labelled value if not superseding human input
        end
    end
    W->>A: GET /api/study-draft/ai
    A->>C: status(study, version)
    A-->>W: running / done / partial / failed
```

The current implementation uses daemon threads and a bounded `ThreadPoolExecutor`, configured via `ai/config.json`. It is not a durable job queue. `Core.start` deduplicates an active job per study/version in-process. The provider supplies structured responses; actual writes pass validations and preserve human-supplied entries. API retry behavior and live/simulated evidence are in [AI core](AI-CORE.md).

### 5.2 Grounded questions

```mermaid
flowchart TD
    Q["Reviewer question"] --> R["draft_ask search and local fallback"]
    R --> E{"Model enabled and scoped evidence found?"}
    E -- No --> X["Return local excerpts"]
    E -- Yes --> P["Send selected labelled passages and question"]
    P --> S["Check structured response"]
    S --> B["Resolve cited source IDs"]
    B --> T["Typed relation / quantity / timing / qualifiers"]
    T --> J{"Sentence supported?"}
    J -- No --> N["Drop sentence; count refusal"]
    J -- Yes --> K["Retain sentence + renumbered citations"]
    N --> F{"Any supported sentences?"}
    K --> F
    F -- No --> X
    F -- Yes --> A["Return grounded answer and sources"]
```

`Core.answer` selects source passages with `draft_ask.search`, calls the configured client and keeps only sentences accepted by `supported` / `ai_guard.bound_statement`. The repair requires subject/record-specific bindings and preserved conditional qualifiers; unsupported joins are withheld. Invalid provider responses or provider failure can return a surfaced error, rather than a fabricated answer. The guard is conservative and is not formal semantic entailment. See [v0.32 repair](ANSWER-GUARD-REPAIR.md).

### 5.3 Data egress matrix

| Runtime mode | What can leave the host | Guard |
|---|---|---|
| Offline / rules-only | No model traffic | Default; explicit `--offline` overrides API configuration |
| Direct model API | Selected authorized passages or task inputs | Explicit configuration/consent; selected initial study scope; special sample-kit opt-in |
| Logged-in CLI | Model tasks and selected excerpts | Explicit CLI invocation and selected provider; provider terms apply |
| Local model adapter | Inputs to configured local model endpoint | Operator-run local server; no cloud provider intended |
| Shared synthetic service | Browser-to-service HTTPS traffic | Exact fictional study grants, separate accounts and sessions |

Never use a cloud provider for patient or sponsor-confidential data. Enable only authorized illustrative data and review provider retention terms.

## 6. Lineage, amendments and delivery

### 6.1 Dependency graph

```mermaid
flowchart LR
    V["Visit ID"] --> O["Activity occurrence"]
    A["Activity ID"] --> O
    C["Collection condition"] --> O
    O --> S["Collation row"]
    A --> M["Mapping candidate"]
    L["Library form / field ID"] --> M
    M --> F["Draft form"]
    F --> D["Draft field"]
    D --> SD["CDASH / SDTM proposal"]
    D --> EC["Edit check / test case"]
    EP["Endpoint ID"] --> Q["Quality / critical-data review"]
    A --> Q
    S --> AR["Artifact lineage record"]
    SD --> AR
    EC --> AR
    Q --> AR
```

Arrows indicate potential evidence-backed relationships; an edge is emitted only when the actual source supports it. Upstream and downstream traversal use directed adjacency and explicit identifiers in `draft_lineage_map.build` and `focus`. Missing or truncated provenance remains visible rather than inventing a link.

### 6.2 Hypothetical change flow

```mermaid
sequenceDiagram
    actor U as Reviewer
    participant A as Draft API
    participant D as DraftDesk
    participant W as draft_whatif
    participant E as Source projection / delivery
    U->>A: GET /api/study-draft/what-if
    A->>D: preview_choices
    D-->>U: Source pin and allowed edit choices
    U->>A: POST /api/study-draft/what-if (edit + source_sha256)
    A->>D: planning_preview
    D->>W: preview original source and proposed edit
    alt Stale or ambiguous edit
        W-->>A: WhatIfRefused
        A-->>U: Error, no source mutation
    else Valid hypothetical
        W-->>D: Modified document in memory
        D->>E: Project before/after without prior approvals
        E-->>D: Artifact differences / impacted teams
        D-->>U: Hypothetical result and binding hash
    end
```

A real version comparison identifies changed facts by type and stable ID, detects affected rows and requests reconfirmation as necessary. A hypothetical preview never registers a protocol, carries approvals or replaces its base source.

### 6.3 Package generation gate

```mermaid
flowchart TD
    R["GET package.zip · requested scope"] --> V["DraftDesk.view"]
    V --> G{"Reviewed scope?"}
    G -- No --> B["Build draft-labelled package"]
    G -- Yes --> H{"Blocking open items?"}
    H -- Yes --> E["HTTP 409 · resolve review items"]
    H -- No --> S["Reviewed projection; withhold unreviewed values"]
    S --> B2["Build locally reviewed package"]
    B --> D["delivery.package"]
    B2 --> D
    D --> X["Generate ten XLSX workbooks and ZIP"]
```

The package includes eCRF, Collation, DTA, Edit Checks, DMP, Reports, CDASH, SDTM, Lineage and Open Items. A locally reviewed export is not regulator-ready; independent clinical review and external conformance remain necessary.

## 7. HTTP contracts and error handling

All routes below refer to the **local** API. Except catalogue listing and intake, draft routes require `study` and `version` query parameters. Examples are for synthetic data. The API disables interactive Swagger/ReDoc; its OpenAPI JSON is available at `/openapi.json` on the loopback server.

| Method / path | Request | Successful response | Important failure |
|---|---|---|---|
| GET `/api/studies` | None | Studies, versions, launch mode | Source configuration failure |
| POST `/api/study-draft/protocol` | Raw USDM JSON file body | Registered study/version result | 400 invalid or conflicting duplicate source |
| GET `/api/study-draft` | Query scope | Available flag, items, forms, quality, bounded table rows | Unavailable flag for unsupported library; 404 unknown scope |
| POST `/api/study-draft/decisions` | Reviewer, reason, items containing key, action, dep_hash and optional forms/new-form details | Recorded count | 400 invalid, 404 unknown item, 409 stale |
| GET/POST `/api/study-draft/values` | Query or revision-scoped value entries | Gaps/current values or write result | Invalid/stale value refusal |
| POST `/api/study-draft/values/review` | Current value receipt and reviewer reason | Review record | Stale receipt or invalid input |
| GET/POST `/api/study-draft/ai` | Query or JSON body | Availability/job status | 409 disabled or unavailable |
| POST `/api/study-draft/ask` | Question and optional local/search mode | Cited answer or source excerpts | 400 invalid request; 409 unavailable; 502 provider failure |
| GET `/api/study-draft/map` | Optional element selector | Element list or focused lineage | 404 unknown element |
| GET `/api/study-draft/changes` | `since` version | Change and review impact | 409 unavailable |
| GET/POST `/api/study-draft/what-if` | Options, or source digest and edit | Hypothetical preview | 400 invalid change |
| GET `/api/study-draft/package.zip` | `scope=draft` or `scope=reviewed` | ZIP attachment | 400 invalid scope; 409 review blocked |

Illustrative human decision payload (replace the placeholder key and digest using the current draft response):

```json
{
  "reviewer": "Synthetic reviewer",
  "reason": "Reviewed the linked source and candidate",
  "items": [
    {
      "key": "<current item key>",
      "dep_hash": "<current dependency token>",
      "action": "approve"
    }
  ]
}
```

The API derives the expected sequence from its current view; the store checks it again in the transaction. Clients must reload after 409 rather than replay stale decisions. This is optimistic concurrency for local review, not a guarantee of globally idempotent command execution.

## 8. Operational and security design

| Concern | Implemented prototype behavior | Required before actual production |
|---|---|---|
| Identity and access | Loopback-only local; separate synthetic HTTPS service with account grants | SSO/MFA, governed RBAC, credential lifecycle and authorization review |
| Transport | Loopback HTTP for local; configured TLS for separate shared service | Approved certificate lifecycle and private ingress architecture |
| Secret handling | Local regular `.env`, isolated launcher, direct API secret pipe | Managed secrets, rotation, audit and provider controls |
| Input validation | Bounded inputs, archive/schema/reference checks, dependency tokens | Independent adversarial testing and formal validation of accepted formats |
| Audit | Append-only SQLite events, revision checks | External immutable/tamper-evident records, authenticated identities, retention and compliance validation |
| Durability | In-memory defaults; optional local database path with operator management | Backup/restore drills, recovery objectives, durable jobs and failure replay |
| Observability | Server logs and visible job/refusal states | Structured redacted logs, metrics/tracing, alerting, runbooks and defined SLOs |
| Performance | Modular local process; bounded parallel model calls | Workload baselines, concurrency tests and measured capacity targets |
| Clinical assurance | Draft labels, review gates, conservative validation | Independent domain experts, validated workflows, full conformance and sponsor acceptance |

No production SLA, RTO/RPO, security certification, Part 11 compliance or live multi-tenant capability is claimed. Production changes are recommendations, not implemented components.

## 9. Test strategy and maintenance

| Test layer | Purpose | Reproducible entry point |
|---|---|---|
| Python unit/integration | Protocol normalization, reconciliation, review, artifacts and AI constraints | `python -m unittest discover -s tests -v` |
| JS unit tests | Graph rendering, review behavior, shared UI regressions | `node --test web/tests/*.test.mjs tests/shared_reviewed_download.test.cjs tests/shared_amendment_ui.test.cjs` |
| Answer-guard regression | Typed relation and source-binding positive/negative controls | `python -m unittest discover -s tests -p test_guard_typed_relations.py -v` |
| Shared service | Grants and authenticated review | `python -m unittest discover -s tests -p test_shared_workbench.py -v` |
| Browser / integration | UI journeys and startup | See [CI](CI.md) and [shared deployment](SHARED-SYNTHETIC.md) |

Re-run the relevant suites when modifying source selection, rule configuration, hashes, review states or export contracts. The historical model benchmark and source-binding repair are separate evidence sets. Do not relabel v0.31 saved-answer results as v0.32 performance.

### Suggested production-readiness milestones (not yet delivered)

1. Establish validated data classification, threat model and approval responsibilities.
2. Obtain independent clinical and CDISC expert review on a controlled study.
3. Demonstrate measured performance and external conformance on an independent holdout.
4. Establish authenticated deployment, durable job management, audit retention and recoverability with tested operational procedures.
5. Complete sponsor and regulatory validation before any clinical use.

## 10. Further reference

- [Engine notes](ENGINE-NOTES.md), [study drafts](study-drafts.md) and [operational configuration](operational-configuration.md)
- [AI core](AI-CORE.md), [answer guard repair](ANSWER-GUARD-REPAIR.md), [benchmark](BENCHMARK.md) and [evaluation](EVALUATION.md)
- [Shared synthetic workspace](SHARED-SYNTHETIC.md), [CORE evidence](CORE.md), [known limitations](LIMITATIONS.md)
