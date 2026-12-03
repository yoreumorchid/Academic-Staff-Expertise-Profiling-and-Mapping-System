# Design and verification plan (DESIGN-01)

Version 2026-11-14. This closes the design documentation task, not operational
or UC acceptance. Test-file presence means available coverage, not a passing
execution in this session. Report source is unavailable: transfer to Requirements,
System Design, Deployment and Evaluation when restored.

## Requirement traceability

All rows require the relevant actor's main and failure flow in QA-01. The table
names existing verification assets and explicitly retains missing results.

| Problem / UC | Implementation | Verification and current result |
|---|---|---|
| Controlled onboarding: UC-1/2 | `routes_auth`, `routes_admin`, Auth | Security and demo-account tests; live approval/rejection/email acceptance pending. |
| Identity and recovery: UC-3/4 | `routes_auth`, auth dependencies, Auth | Focused HTTP/PostgreSQL recovery, failure/recovery, expiry and one-time-link cases: `tests/api/test_notification_delivery.py`. Real inbox/browser acceptance remains pending. |
| Notifications: UC-5 | Notification service | Bounded request-time SMTP retries and persisted terminal state/count: same focused API file. Live SMTP-provider/inbox acceptance and restart recovery are not established by substituted-provider tests. |
| Role-appropriate navigation: UC-6 | Dependencies, layouts, Dashboard/AdminHome | Backend permission tests exist; unfamiliar-user role/view recognition remains UI-01. |
| Discover staff: UC-7 | `routes_profile`, StaffDirectory/Profile | `test_staff_search`; workload search latency remains PERF-02. |
| Fresh expertise generation: UC-8 | Harvest, external APIs, NLP, Celery | Seven fresh pilot profiles prepared; paging regression 8 passed. Human accuracy and full queue recovery remain pending. |
| Missing abstract: UC-9 | `routes_profile_publications`, Publications | Verify supplement ownership, empty/invalid input and resulting tags in QA-01; no complete acceptance claimed. |
| Academic background: UC-10 | `routes_profile_background`, Background | Verify ownership, date validation and save/reopen in QA-01. Existing use-case encryption claim needs implementation evidence or correction. |
| Human tag refinement: UC-11 | `routes_profile_expertise`, Tags | Minimum-tag transaction regression: 2 passed; full browser save/reload and concurrent edit acceptance remain. |
| Synchronization: UC-12 | `routes_sync`, sync_queue, tasks, SyncStatusGuard | First-login / sync-queue tests exist; multi-user submissions, process interruption and quarterly completion remain SYNC-01. |
| Specifications: UC-13 | `routes_mapping`, Mapping | Upload-limit / document-representation tests; representative course/grant material and user acceptance remain. |
| Staff matching: UC-14 | Mapping service / Mapping | Independent relevance judgements and ranking evaluation remain MAP-01; explanations are not relevance truth. |
| Global evidence: UC-15 | `routes_benchmarking`, global benchmarking | Global/internal tests exist; administrator scope/coverage review remains BENCH-03. |
| Peer overview: UC-16 | Peer extraction/filtering / document preview | Peer/chunk tests exist; real permitted document review remains PEER-02. |
| Relative priorities: UC-17 | Combined gap service / Gap | Combined-gap tests exist; administrator interpretation and naming remain BENCH-03. |
| Customized CV: UC-18 | `routes_export`, Export | `test_staff_cv_export`; final rendered user-selected content acceptance remains QA-01. |

Source modules are under `backend/app/`, pages under `frontend/src/`, tests under
`backend/tests/`. These are traceability pointers, not an additional requirement
framework. Record actual commands/results against these rows during QA-01.

## Components and deployment

```mermaid
flowchart LR
  U[Browser: React / Zustand] --> W[Web frontend / API proxy]
  W --> A[FastAPI modular monolith]
  A --> P[(PostgreSQL: users, evidence, job state)]
  A --> R[(Redis broker)]
  R --> C[Celery worker: same application services]
  B[Celery Beat] --> R
  C --> P
  C --> O[ORCID / OpenAlex]
  C --> L[Configured LLM endpoint]
  C --> M[Local model cache]
```

The API, worker and scheduler are separate processes of one application, not
independent business microservices. PostgreSQL retains authoritative state;
Redis transports work. The frontend polls durable job records. This supports
restart-visible progress without adding another queue or push protocol.
API-facing analytical services may also call external providers; the diagram
highlights the sync path, not an assertion that every expensive endpoint is
already queued. HTTPS, restore/rollback drills and production worker deployment
remain DEPLOY-01 gates. Windows solo workers are local-test configuration only.

```mermaid
sequenceDiagram
  participant UI as Browser
  participant API as FastAPI
  participant DB as PostgreSQL
  participant Q as Redis/Celery
  participant W as Worker
  UI->>API: Request synchronization
  API->>DB: Create queued SyncJob and commit
  Note over API,DB: Partial unique index: one queued/running job per user
  alt Active job already exists
    API-->>UI: Conflict with existing job information
  else Job created
    API->>Q: Publish job ID
    alt Broker submission fails
      API->>DB: Persist failed status
      API-->>UI: Structured failure
    else Published
      API-->>UI: Job response
      Q->>W: Deliver job ID
      W->>DB: Persist running state and stage progress
      W->>W: Fetch, extract, normalize and persist
      W->>DB: Terminal success / no-new-data / failure
      loop Until terminal result
        UI->>API: Poll job
        API->>DB: Read durable status
        API-->>UI: Stage or terminal result
      end
    end
  end
```

Commit precedes publish: a process crash between them can strand a queued job;
this is a recovery-test case, not an exactly-once guarantee. Worker retries and
database duplicate prevention reduce duplicate execution but do not prove
crash recovery. Queue failure persistence is distinct from NLP batch completeness.
Keep recovery evidence under SYNC-01 before increasing worker concurrency.

## Declared workload and targets before PERF-02

These are **proposed acceptance scenarios**, not an official FCSIT census or
measured capacity. Use synthetic profiles, publications and tags, isolated from
real respondent data. Record hardware, process counts, database size, source
mode, model cache state and application revision for every run.

| Dimension | Initial faculty scenario | Stress exploration (not promised capacity) |
|---|---:|---:|
| Registered academic profiles | 100 | 300 |
| Publications per profile | 100 (10,000 total) | 300 (90,000 total) |
| Tags per profile | 30 | 50 |
| Concurrent authenticated sessions | 10 | 30 |
| Concurrent sync submissions, distinct users | 5 | 10 |
| Repeated submissions for one user | 5 | 10 |
| Quarterly eligible profiles | 100 | 300 |

Freeze these initial targets before measuring: staff-directory/search/detail
requests p95 <= 1 second and error rate < 1% over a 10-minute steady workload
after 1-minute warm-up; job submission p95 <= 2 seconds; exactly one active job
per same-user burst; all distinct-user submissions have a durable job or an
explicit error. Record request count, endpoint mix (40% directory, 40% search,
20% detail), think time (2 seconds/session), achieved throughput and full latency
distribution. Sessions are not simultaneous requests. Authenticate before the
timed browsing loop; measure login separately if needed.

For queue experiments, record submission latency, queue wait, execution time,
failure/retry count and batch makespan separately. Initial quarterly completion
target: all 100 eligible jobs reach a terminal state within 12 hours with one
worker; report unsuccessful jobs rather than counting failure as completed
profiling. This is a planning target, not an extrapolated promise from seven
research profiles. Use deterministic local provider fixtures for repeatable
queue-load tests and a separately labelled small live-provider sample; do not
claim fixture throughput predicts external API or LLM capacity. Do not run a
100-person live LLM experiment merely to fill this table.

Optimize only after the measured bottleneck is identified. SQL filtering and
pagination precede indexes; indexes precede narrow caches when justified.
Additional workers need measured memory/provider limits and recovery evidence.
Horizontal scale, vector indexes and other infrastructure remain future work.
