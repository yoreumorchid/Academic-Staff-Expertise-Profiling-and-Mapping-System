# Expertise Insight

Expertise Insight is an undergraduate Final Year Project (FYP) for building and
searching academic staff expertise profiles, matching staff to course or grant
specifications, and comparing institutional expertise with external academic
signals.

The current product is a working full-stack prototype implemented as a modular
monolith. The immediate objective is to finish and validate the FYP use cases.
The design should remain capable of evolving into a faculty deployment, but
production infrastructure must be added only when a real requirement or
measurement justifies it.

> **Status date:** 2026-11-14
>
> **Current focus:** close supervisor/panel feedback through clearer UI,
> related-work comparison, reproducible NLP/LLM evaluation, user acceptance
> and measured deployment/concurrency evidence.

> **Pilot packaging:** a reproducible single-server Docker deployment and a
> guarded local demo-account importer are now implemented. They remain a
> controlled UAT package—not a production-readiness claim—until the outstanding
> QA, sync-recovery, restore-drill, security, and load evidence is completed.

**Next work:** pilot staff expertise accuracy and acceptance review under
[the fresh-data protocol](backend/evaluation/guides/STAFF_REVIEW_PROTOCOL.md), then
collect responses. LIT-01, METHOD-01 and DESIGN-01 are documented; continue UI and validation work alongside recruitment.
The initial REVIEW-01 mapping below must be updated as evidence arrives.

- [Execution order and completion status](#execution-order-and-status)
- [Supervisor and panel feedback mapping](#feedback-sources-and-scope-boundaries)
- [Task details beginning with Phase 1](#phase-1---prepare-evidence-and-recruit-reviewers)
- [Previously completed implementation](#recorded-completed-implementation)

## Start Here in a New Development Session

Read these files before changing a module:

1. `AGENTS.md` (tracked in this repository) - engineering rules, KISS
   constraints, testing expectations, and the definition of done when this file
   is available in the working environment.
2. This README - current implementation status, decisions, known gaps, and
   ordered TODO tasks.
3. `use_cases.md` - UC-1 through UC-18 product requirements.
4. The route, schema, service, model, migration, frontend caller, and existing
   tests related to the selected task.

Do not infer an interface from this README alone. The runtime code and database
migrations are the implementation source of truth. If the code, use cases, and
FYP report disagree, identify the difference before changing behavior.

For a one-task-per-conversation workflow, choose one unchecked task from
[Development Roadmap](#development-roadmap-one-task-per-session), complete its
acceptance criteria, update this README, and record any required report change.

## Product Scope and Roles

The system has two account identities:

- **Academic Staff** manage publications, expertise tags, academic background,
  synchronization, and portfolio export.
- **Faculty Administrators** receive one or more portfolios that control access:
  Faculty Manager, Head of Department, Deputy Dean (Research), or Deputy Dean
  (Undergraduate/Postgraduate).

An administrator may also provide an ORCID and operate as a dual-role user.
Frontend navigation is generated from role and portfolio data, while backend
dependencies enforce authorization on protected endpoints.

The main user flows are:

1. Register -> administrator approval -> login.
2. First successful login -> durable ORCID/OpenAlex synchronization job.
3. Review publications, supplement missing abstracts, and refine expertise.
4. Maintain academic background and export a PDF/DOCX snapshot.
5. Search staff and match course/grant specifications to ranked staff.
6. Compare expertise with Global topics, review Peer curriculum excerpts and generate Global-only priorities.

## Current Architecture

```text
React/Vite SPA
    |
    | JSON or multipart requests; JWT bearer token
    v
FastAPI /api/v1
    |-- API routes: validation, authorization, HTTP contracts
    |-- Services: business workflows, NLP, mapping, export, external APIs
    |-- Async SQLAlchemy ---------------------------------> PostgreSQL
    |
    | create SyncJob and publish job ID
    v
Redis broker --> Celery worker --> ORCID/OpenAlex + NLP --> PostgreSQL
                     ^
Celery Beat ---------| quarterly schedule

Frontend SyncStatusGuard polls persisted SyncJob state and blocks conflicting
user actions until the job reaches succeeded, no_new_data, or failed.
```

This is intentionally a **modular monolith**, not a microservice system. Routes,
services, tasks, and persistence have useful boundaries, but SQLAlchemy may be
used directly in services. A repository layer, message bus, CQRS, or dependency
injection framework is not currently justified.

### Technology Stack

| Layer | Current technology |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Zustand, React Router |
| API | Python 3.11+, FastAPI, Pydantic v2 |
| Persistence | PostgreSQL, async SQLAlchemy 2, asyncpg, Alembic |
| Background work | Redis 7 broker, Celery worker, Celery Beat |
| Embeddings/NLP | sentence-transformers, SciBERT, scikit-learn, UMAP |
| Optional LLM | LangChain with a provider-neutral OpenAI-compatible client |
| Document parsing | `pypdf` for PDF and `python-docx` for DOCX |
| External data | ORCID and OpenAlex |
| Export | ReportLab PDF and python-docx DOCX generation |

## UAT Status Placement Follow-up - 2026-11-22

Confirmed status now replaces the confirmation button in the action column; the action column
contains only available actions. Removed the information buttons beside Total
Staff, Total Expertise Tags and Top Expertise Areas as requested. Counting rules
are unchanged and remain documented below.

## Dashboard Totals And Compact Controls - 2026-11-22

Dashboard now displays Total Staff and Total Expertise Tags using the existing
internal-overview response. Staff counts active academic staff including dual-role
staff; tags count distinct retained canonical labels across
the whole cohort, not only the top 12 chart rows. Info tips state both definitions.
The staff table heading has 20px separation from its header row. View-switch
buttons and validated badges use smaller typography/padding; publication titles
use 16px type. The abstract filter uses a compact native select and an inset
chevron, with smaller expanded options while preserving native keyboard behavior.

Verified in the existing authenticated Chrome tab: dashboard totals (12 staff,
261 qualifying tags), table spacing, compact view controls, validated badge,
publication titles and expanded filter. Frontend production build passed.
No backend/API/schema changes. UC-6 display and UC-9/11 presentation notes updated;
report UI screenshots should be refreshed when the report is available.

## Search And Navigation UAT Follow-up - 2026-11-22

Implemented and checked in the existing authenticated Chrome tab:

- All Fields searches case-insensitive substrings in names, departments,
  canonical expertise labels, and publication titles/venues/DOIs. It is not a
  linguistic full-text index. Name and All Fields queries now rank exact names,
  whole-word name matches, name substrings, then other-field matches; ties use
  case-insensitive name and ID for stable pagination. Searching `ong` returns
  DR ONG first in the current database and browser.
- The result count is larger, bold and aligned opposite View By. Header identity
  is larger, the brand is green, and dual-role controls read My Academic Profile
  and Faculty Administration. Profile check time/result occupy separate lines
  inside the Personal Information card, keeping the page heading compact.
- Confirmed tags use a green check badge. Publications can be filtered by All
  Publications, Missing Abstract or Abstract Available; current live results are
  38 total, 8 missing and 30 available.
- Dashboard chart and staff-by-department table are separate cards.
- Staff sidebar order: profile, publications, tag refinement, background, export,
  account. Administrative order: dashboard, staff, course mapping, grant mapping,
  benchmarking, gap analysis, registrations, account; only authorized modules
  appear. This moves from understanding expertise to applying it and managing
  administration, without changing portfolio permissions.

Verification: 15 targeted staff-search tests passed, PostgreSQL ranking sample
and live directory query passed, frontend production build passed. Existing
Chrome checks cover search, result count, profile spacing, publication filters,
validated badge, header, navigation and separate Dashboard cards. Final user
acceptance remains open.
No database migration. Report update: UC-7 search ranking, UC-9 abstract filtering,
and interface/navigation usability; the report file was unavailable.

Further UAT review items (observed, not changed in this pass):

- At narrow desktop window widths, the fixed sidebar and header controls crowd
  the content; consider a collapsible sidebar/responsive header.
- Long expertise names are truncated on the chart axis; check whether the hover
  details and full table labels are sufficient or whether wrapped labels help.
- Returning between dual-role views remembers the route, but directory search
  terms and publication filters reset when the page remounts; decide whether
  these temporary filters should also be restored.

## UAT Revision — 2026-11-22

Implemented in source; browser acceptance remains pending:

- Shared heading/control capitalization and stronger table headers; replace visual
  field separators with spacing and navigation arrows with `>`.
- Registration uses six department choices (the four existing labels plus
  Multimedia Computing and Data Science), live password requirement bullets,
  and inline field errors. Email/ORCID conflicts identify the field, including
  insert races; unknown persistence conflicts retain a recoverable general error.
- Reset/change-password, background dates, mapping inputs and abstract inputs
  share inline validation feedback. Incorrect current passwords no longer trigger
  the global expired-session modal.
- Dual-role users alone see separate My Academic Profile / Faculty Administration controls. Header
  identity is separated from switching, and search tag overflow counts stay inline.
- Dashboard removes the repeated overview heading and three secondary cards.
  Bars are non-interactive, details appear beside the pointer, the axis label is
  bold/right-aligned, and Department Counts remains visible as a table.
- Information tips open on hover/focus and close on pointer exit/blur/Escape;
  touch users can open them by tapping and dismiss by moving focus away.
- Pending-registration detail groups, report-history headings, staff cards,
  export controls and colored concise sync status badges are restyled.

Verification: `npm run build` passed; targeted registration-conflict and security
checks passed (12 tests). No schema migration. Browser automation could not
connect (browser access host unavailable); visual acceptance is not claimed.

### UAT Follow-up — Dashboard And Visual Verification

2026-11-22: Dashboard now focuses on coverage and the people behind it. The four
headline statistics, Total column and repeated department counts after bars are
removed. Hover details use one department per line. The table lists staff names,
three initially per cell with Show More/Show Less for longer lists. Counts still
exist in the API for compatibility; staff_names is an additive response field.

Header shows name, logout and (dual-role only) My Academic Profile/Faculty Administration controls. Switching
returns to the last visited page in that view during the mounted session, leaving
shared Account Settings in place. It does not preserve unsaved form drafts.
Information icons are explicitly lowercase and 16px; input labels share stronger
14px/600 typography. Password requirements display green checks when met and
crosses otherwise, with accessible state text.

Visual verification in Chrome at a 1536x816 window using isolated local synthetic
data: dashboard layout and name lists, multiline hover details, small lowercase
info icon, empty/partial/all-met password states, grant-form label hierarchy and
Admin > Staff > Admin returning to Research Grant Mapping were observed.
This is UI verification, not live faculty-data or full UAT acceptance.
Targeted internal-expertise tests: 6 passed. Frontend production build passed.
Report sections affected: UC-6 Navigation/Dashboard, Data Presentation,
UC-1/4 Password Feedback and Usability Evaluation. No database migration.

### Staff-page UAT Follow-up — 2026-11-22

Profile check time and no-change result occupy separate lines. Sync history uses
New Data Added (green) and No New Data (neutral), separates the Tags/time columns,
and names the timestamp Finished Time. Buttons use a 600-weight Segoe UI/Arial
stack. Sidebar items reserve the active border width and stay on one line.
Export options form a compact, vertically centered toolbar. View By controls are
larger. Publications missing abstracts appear first, retaining the API's year
ordering within each group. Publication/tag introductions are short capability
summaries in small muted text; duplicate tag validation markers and redundant
background/account instructions are removed. Origin displays System-generated/Staff-added; confirmation is a separate state.

Dashboard now groups by canonical_label, not parent_label. This exposes specific
capabilities such as Software Testing separately from Requirements Engineering,
rather than merging both into Software Engineering. domain and parent_label remain
stored; no tag data, mapping formula or benchmark vectors were rewritten. Existing
canonical tags can themselves be broad (Software Engineering exists with no parent),
so this is not a rigorously uniform taxonomy level. Do not silently discard those
staff or claim the frequency chart establishes a strategic staffing gap.

Verification used the user's existing authenticated Chrome tab on localhost:5173,
not synthetic fixtures: Export alignment, selected sidebar labels, tag descriptions
and source labels, missing-abstract-first publications, profile timestamp line breaks,
green/neutral history statuses, Finished Time spacing, enlarged View By and live
Dashboard were inspected. Existing six internal-expertise tests and the new specific-
tag aggregation test passed; production frontend build passed. No migration.
Report handoff: UC-6 dashboard granularity/limitations, UC-9 ordering, UC-11 tag
feedback and Usability Evaluation. Formal human acceptance remains open.

### Next UAT Checks And Decisions

- [ ] Registration: staff, pure administrator and dual-role registration; all six
  department options; missing/invalid fields; existing email and ORCID; correction
  and resubmission. Confirm current four department spellings match faculty usage.
- [ ] Header: long names, multiple portfolios, narrow laptop widths, single-role
  versus dual-role, and long search tags with a visible overflow count.
- [ ] Dashboard: tooltip visibility on top/bottom rows, horizontal table scrolling,
  zero counts, many departments, and matching chart/table totals.
- [ ] Pending Registrations: compare pure-admin, staff and dual-role details;
  ensure actions remain easy to associate with the correct person.
- [ ] Info tips: pointer entry/exit, Tab, Escape and touch; inspect right-edge
  tooltips and containers that might clip them on small screens.
- [ ] Export: automatic selection versus manual selection. Candidate follow-up:
  disable or hide manual choices while automatic selection is on, to avoid the
  impression that both modes are combined. Current behavior awaits user review.
- [ ] Similar explanatory copy remains in Publications (page and supplement
  dialog), Account Settings and Export selection sections. Decide which copy to
  remove or relocate to contextual information tips.
- [x] Removed staff profile confidence percentages (2026-12-13); numbered expertise lists: decide
  whether these imply an unsupported rank/accuracy interpretation; consider
  neutral lists or contextual definitions.
- [ ] Peer-upload and CSV-import multi-file/row errors: review whether a compact
  per-file/per-row error list is clearer than the current operation-level banner.
- [x] Department staff names: confirmed by the user on 2026-11-22. The existing
  signed-in overview now returns `staff_names` per area/department, derived from
  the same eligible staff IDs as counts. Names remain separate even for namesakes;
  repeated expertise links do not duplicate a person. No contact details added.

Report handoff: update UC-1 registration UI, UC-4 field errors, UC-6 dashboard,
UC-7 staff presentation, UC-18 export UI, and Usability Evaluation with observed
UAT outcomes after the next review. This revision does not close formal UAT/QA.

## Functional Progress

Status meanings:

- **Implemented**: the backend and required UI path exist in the current code.
  This does not imply comprehensive end-to-end test coverage.
- **Partial**: a usable prototype path exists, but a requirement, methodology,
  security control, or validation step is still incomplete.
- **Planned**: the intended solution is documented but not implemented.

| Use case | Status | Current implementation and remaining gap |
|---|---|---|
| UC-1 Register account | Implemented | Staff/admin registration, ORCID and portfolio validation, pending account creation, and duplicate-email handling exist. |
| UC-2 Authorize registration | Implemented | Faculty Manager can list, approve, or reject pending registrations; outcome email is sent/logged. Needs broader integration coverage. |
| UC-3 Login | Implemented | JWT login, pending-account rejection, role-aware redirect data, dual-role data, and first-login sync enqueueing exist. First-login behavior has focused tests. |
| UC-4 Reset/change password | Implemented | Forgot/reset/change flows exist. Only SHA-256 digests of high-entropy reset tokens are stored; new requests revoke earlier links. Reset email failure returns 503, preserves the failure log and revokes that request's token. Recovery, expiry, superseded links and one-time use have focused API tests. |
| UC-5 Notification email | Implemented | SMTP-backed registration and reset notifications retry transient failures twice at one-second intervals, with a five-second whole-attempt deadline. Permanent failures stop immediately. Final state and retry count are persisted. Retries run within the request; restart recovery/deferred mail jobs are not implemented. SMTP acceptance does not prove inbox delivery. Focused API cases: `backend/tests/api/test_notification_delivery.py`. |
| UC-6 Role-based dashboard | Implemented | Portfolio-derived sidebars, staff/admin view selection, dual-role toggle, and backend portfolio checks exist. The Dashboard presents expertise coverage by department and exact staff membership. Redundant headline statistics and secondary cards are removed. |
| UC-7 Consult staff profiles | Implemented / final acceptance pending | SQL category/department filtering, stable pagination, aggregate counts and detail views exist. Faculty Administrators have faculty-wide access; department is a filter. PERF-01 is recorded complete; QA-01 remains. |
| UC-8 Generate expertise profiles | Implemented | ORCID identity resolution, OpenAlex publication harvesting, abstract processing, SciBERT extraction, LLM normalization, tag embedding, and persistence exist. Quality still depends on evaluation and tuning. |
| UC-9 Supplement abstract | Implemented | Staff save/edit pasted or PDF/DOCX abstracts, then batch pending abstracts with Update AI. Papers show extracted tags and stale evidence while awaiting recomputation. Normal Sync skips completed current-version abstracts. |
| UC-10 Academic background | Implemented | CRUD plus CSV template download and bulk import are available for education, appointment, award, and service records. Both dates are optional; chronology is checked only when both exist. Lists and PDF/DOCX exports omit unknown dates, use Present for open periods, Until for end-only periods, and a single date for single-date awards. |
| UC-11 Refine expertise tags | Implemented | Tags expose source papers, phrases and literal excerpts. Staff validation/custom tags are protected; explicit removals survive later AI updates and can be restored manually. Mutations are blocked during active jobs. |
| UC-12 Trigger expertise sync | Implemented | First-login, manual, administrator, and quarterly triggers share the Redis/Celery queue and persisted `SyncJob` model. Duplicate active jobs are constrained per user. |
| UC-13 Input course/grant specs | Implemented | Text and validated, size-limited PDF/DOCX ingestion, embedding, listing, and deletion exist. |
| UC-14 Match expertise | Partial | Cosine plus one-hop spreading activation, ranked results, saved reports, optional LLM explanation, and PDF export exist. The scoring design still needs evaluation against a defensible labelled set. |
| UC-15 Global benchmarking | Implemented baseline / administrator validation pending | The system uses the official OpenAlex Computer Science hierarchy, selects two high-output research topics per subfield, compares their name/description embeddings with internal capability clusters, and displays source counts, provenance, nearest clusters, and raw coverage distance in a full report page. Global and peer runs are mutually exclusive, global runs default to five per local day, and the latest five reports per type are retained. UC-15 does not generate an LLM executive summary. This is current topic coverage for administrator review, not trend prediction or an automatic staffing-gap conclusion. |
| UC-16 Peer curriculum overview | Implemented | Validated PDF/DOCX upload, deterministic cleaning, administrator section review, automatic exclusion of obvious dates/examination/web-administration content, persisted source excerpts, full-page reports, and five-run history exist. The overview deliberately performs no staff matching, embedding-based coverage scoring, gap classification, visualization, or LLM synthesis. |
| UC-17 Gap analysis | Implemented baseline / administrator validation pending | Each generation uses the newest retained Global report available at click time and creates a Global-only review-priority queue with full provenance. Peer curriculum overviews are intentionally excluded until a faculty-labelled course-level alignment method has been validated. The displayed priority is not a probability or proven staffing/curriculum gap. |
| UC-18 Export customized CV | Implemented prototype | Staff can select or default profile items and export a one-page PDF or DOCX expertise snapshot. This is a snapshot, not a full general-purpose CV builder. |

## Synchronization and Concurrency: Implemented Decisions

**2026-12-03 performance diagnosis:** a real isolated 30-abstract serial replay
spent 707.464 of 751.849 seconds in remote LLM normalization (94.1%); database
tag/evidence saving took 0.329 seconds. The original 569.218-second job had no
per-stage timing, so its exact historical breakdown cannot be reconstructed.
Normalization now overlaps at most two independent batches per job
(`NLP_LLM_CONCURRENCY=2`, set 1 for serial), batches abstract embeddings, and logs
stage/token timings. A paired six-paper live probe reduced LLM wall time from
82.523 to 47.823 seconds; this is not a faculty-wide throughput guarantee.
39 focused tests passed. See [measurements, limits and reset receipt](backend/evaluation/reports/history/nlp_performance_20261203.md).

Single-user follow-up compares explicit Thinking modes, native JSON output,
evidence-reference protocols, a SciBERT-free ablation and bounded concurrency
using frozen private samples. These are isolated experiments; production model,
prompt, concurrency defaults and profile data are not switched by the runner.
Invalid publication evidence is now a terminal validation failure rather than
automatically repeating paid work as a transient outage. See
[operator and human-annotation steps](backend/evaluation/NLP_PERFORMANCE_WORKFLOW.md).
The [single-user selection report](backend/evaluation/reports/history/nlp_optimization_20261203.md)
records real DeepSeek/Gemini 6/30/100-paper measurements, dated cost estimates,
AI-assisted draft review and the remaining independent human-evaluation gate.

**2026-12-13 update:** current engineering comparisons include GPT-6.2 Sol,
Gemini 3.8 Flash and DeepSeek V4 Pro, with low-effort configurations prioritized
for the main 100-publication comparison. Higher Thinking remains a separate
reference, not a reason to reject a provider's low setting. The real API/Celery
sync chain runs in owned temporary databases; independent human accuracy is still
pending. Nine configurations now have three-round exact/semantic P/R/F1 against
27 frozen existing development references (141 labels; annotator provenance
unverified). These are reference agreement, not independent human accuracy.
The user reduced the active timing workload to 30 papers from one author;
earlier 100-paper results remain separate. Start with the [simplified evaluation entry](backend/evaluation/README.md)
and [current results](backend/evaluation/reports/nlp_optimization_20261213.md).

**Selected application profile (2026-12-13):** Gemini 3.8 Flash, low Thinking,
eight concurrent NLP batches, native JSON and indexed publication evidence.
Local `backend/.env`, application defaults and Docker configuration now use
this profile. Shared explanation calls also use Gemini low. Restart API/worker
processes after changing environment settings. Historical evaluation results
retain their original providers; switching does not delete existing tags.

The explicitly authorized local reset removed staff tags, publications/abstracts
and Recent Profile Updates after backups. Accounts/ORCID bindings remain; the
application database was kept empty during isolated profiling. No all-staff
rebuild or stress test has been started.

The old synchronous-request design is no longer current.

**2026-12-02 NLP correction:** abstract saving no longer performs NLP inside an
HTTP request or claims AI completion. Update AI queues a batch of pending saved
abstracts through the existing SyncJob/Celery path. Both it and ordinary Sync skip
completed unchanged abstracts, report processed/remaining counts, and propagate
every extraction/normalization batch failure. Real abstract edits invalidate
completion; title and whitespace-only changes do not. Legacy abstracts require
one bounded catch-up because old per-paper success cannot be proven. See the
[workflow, scenarios, migration and report notes](docs/NLP_UPDATE_WORKFLOW.md).
Earlier incremental-update verification: **56 focused automated cases passed**, including real local
PostgreSQL and isolated Redis/Celery delivery; frontend production build and
`alembic check` passed. Browser interaction remains unverified because the
computer-use safety check could not establish the current Windows browser URL.
See the [scenario-by-scenario results](backend/evaluation/reports/history/nlp_update_20261202.md).

**Publication traceability:** production NLP now retains paper identities through
whole-paper normalization batches and validates returned IDs, source phrases and
literal excerpts. Successful processing atomically replaces only those papers'
evidence, preserves other supporting papers and human decisions, and retires
unsupported previously evidenced unvalidated AI links. Publications and Tag
Refinement share the same owner-scoped source records. Migration `0c6f38e2a941`
preserves old records; old pipeline versions need one bounded evidence catch-up.

Tag review labels source phrases **Supporting keywords (SciBERT):**, on the same
row as their chips, and labels quotations **Supporting abstract excerpts:**.
Several keywords may support one normalized tag; one paper may support several
tags. Domain is optional and omitted when absent. Internal evidence freshness is
not repeated on every chip/card, and the per-paper Processed/Pending field is
removed. Use **Generate Expertise Tags** or ordinary synchronization to process
pending abstracts; the existing job dialog reports actual progress and results.
Confirm only stages personal validation until **Save changes**; its Pending save
indicator appears beside the tag name. Tag and keyword capitalization is a
display choice; stored evidence and abstract quotes retain their original text.
All on-screen publication lists share title and Venue/Year styling. Source
publications and Publications & Abstracts titles link to OpenAlex using their
stored work IDs; missing/invalid IDs leave plain titles. Supplement and Edit
Abstract accept pasted text only in the UI. Manual labels and confirmed links
survive generation; removed labels are remembered. Remove/Add refines personal
expertise and does not reassign paper evidence. See the complete lifecycle in
[UC-11 and the review lifecycle](use_cases.md#current-nlp-to-staff-review-lifecycle).

Current verification: **103 backend cases and 6 React rendering cases passed**,
including actual isolated Redis/Celery success/failure delivery, source isolation,
stale/replaced evidence and review protection. Frontend build and Alembic check
passed. The browser automation host remains unavailable; browser interaction and
live accuracy improvement are not claimed. The evaluation script distinguishes
the current prompt from legacy normalization for later controlled comparison.
See [traceability verification](backend/evaluation/reports/history/tag_evidence_20261202.md).

- FastAPI creates and commits a `SyncJob`, then publishes only its ID to Celery.
- Redis is the durable broker; PostgreSQL stores user-visible job state.
- A partial unique database index allows only one `QUEUED` or `RUNNING` job per
  user, protecting the invariant across concurrent API requests.
- Celery uses late acknowledgement, worker-loss rejection, prefetch `1`, finite
  broker connection behavior, and a one-hour visibility timeout.
- Celery Beat also runs `sync.recover_jobs` every minute. After a two-minute
  dispatch grace period it republishes queued jobs whose delivery was lost and
  requeues orphaned running jobs using the same job ID. Recovery requires both
  Beat and a worker to be running; it resumes after those services restart.
- Execution holds a PostgreSQL advisory lock on its database connection across
  commits. Recovery and duplicate deliveries cannot take over a live execution,
  even after one hour; process death releases the lock when PostgreSQL detects
  the disconnected session. This detects lost workers, not hung live processes.
- Crash restarts are limited to two per job; the next orphaned attempt becomes
  `FAILED` and permits a new manual submission. Provider retries are also capped
  at two and persisted so recovery cannot reset that budget. Broker outages
  during recovery retain `QUEUED` for a later scan without consuming crash retries.
- When deploying this change, stop old workers before applying Alembic migrations
  and restart the API, workers and Beat together: old workers do not hold the
  execution lock. Recovery uses the existing Celery queue and PostgreSQL ledger.
- Progress stages include profile resolution, publication fetching, abstract
  processing, keyword extraction, tag normalization, persistence, and finalizing.
- The frontend polls `/sync/jobs/{id}` approximately every three seconds and
  discovers administrator/quarterly jobs through `/sync/status`.
- The modal intentionally blocks that logged-in user from other operations
  during synchronization and presents explicit success, no-change, or failure
  feedback. Closing the browser does not cancel a durable job.
- Quarterly synchronization runs at 02:00 `Asia/Singapore` on January 1, April
  1, July 1, and October 1. Users do not need to be forced to log out.
- Polling is the current KISS choice. Do not add SSE or WebSocket alongside it
  unless measurement shows polling is a problem or real-time requirements grow.
- Windows local development uses Celery `--pool=solo`; production workers should
  run on Linux/Docker with the normal process pool.

## Other Recorded Decisions

### Engineering

- Complete FYP functionality and clear user flows before optional production
  infrastructure.
- Keep the modular monolith and refactor only around active features.
- Do not introduce a repository layer or generic framework merely to make the
  architecture look more sophisticated.
- Add only focused tests for critical behavior; 100% coverage is not a goal.
- Fix query design and pagination before adding cache.
- Run a small reproducible load test before tuning database pool sizes, worker
  counts, Redis caching, or vector indexes.
- Redis may later be reused for targeted caching/rate limiting, but cache must
  have an explicit TTL, invalidation rule, and database fallback.

### External APIs and NLP

- `LLM_API_KEY`, `LLM_API_BASE`, and `LLM_MODEL` are provider-neutral names.
  The application uses Gemini through its OpenAI-compatible endpoint without
  coupling configuration to `OPENAI_API_KEY`.
- DeepSeek is not accepted merely because it currently works. Provider choice
  must be supported by a controlled comparison on the same data, prompts, and
  metrics.
- PDFs and DOCX files are parsed directly with `pypdf` and `python-docx`.
  LangChain is used for the LLM integration, not as the document parser.
- The LLM may normalize tags and explain deterministic results. It must not
  generate both the external benchmark and the conclusion used to validate it.
- OpenAlex is the implemented primary external source for UC-15 topic IDs,
  hierarchy metadata, and research-output counts. The baseline uses the official
  `/fields/17`, `/works` grouping, and `/topics` contracts documented at
  https://help.openalex.org/data/topics/ and
  https://help.openalex.org/api/grouping/. It works without an API key; an
  optional free key can provide a larger request allowance. IEEE is not part of
  the active pipeline.
- The FYP UC-15 baseline answers one deliberately limited question: **which
  computer-science topics are represented in the selected global scholarly
  classification, and how strongly does the faculty's current expertise
  representation semantically cover them?** This is global topic coverage, not
  automatic trend prediction.
- A real claim of "emerging global trends" requires a defined recent window,
  baseline window, growth/acceleration calculation, and source provenance. A
  semantic distance plot alone is only thematic coverage comparison.

### Internal Benchmark Representation

**2026-12-13:** LLM confidence is removed from prompts, response contracts,
persistence, UI, matching, clustering and export selection. Content Match is
best-tag cosine similarity; the 70/30 Content Match / Expertise Connection
combination stays. Current clustering uses equal tag weights. Historical saved
reports and tuning results retain their original values; generate new reports
for the revised method. Current sensitivity tooling no longer sweeps confidence
thresholds. Existing independent model-quality evaluation remains separate.


Before BENCH-01, UC-15/16 clustered individual rows from the global
`ExpertiseTag` table, which described the vocabulary rather than institutional
capacity. Current Global coverage uses BENCH-01; UC-16 no longer uses embeddings.
The Global pipeline constructs one
vector per eligible staff profile and clusters those staff vectors. An eligible
profile belongs to an active academic staff member or an
active dual-role administrator and contains at least one usable tag link. For a
staff member `u`, let `E_u` contain retained links whose tag has a finite,
non-zero embedding in the cohort's common embedding dimension. Each link has
equal weight, regardless of generation origin or staff confirmation:

```text
raw_profile_u = sum(i in E_u, normalize(e_i)) / |E_u|
profile_u     = raw_profile_u / ||raw_profile_u||_2
```

Missing or invalid embeddings and profiles left with no usable vector are
excluded. The run must report insufficient internal data instead of inventing
centroids when fewer than three usable staff profiles or fewer than two distinct
profile vectors remain.

K-Means is then fitted to the staff vectors, not the tag vectors. Inputs are
sorted by stable user identifier, K-Means uses k-means++ initialization with an
explicit random seed and multiple initializations, and centroids are normalized
before cosine comparison with external vectors. Candidate `k` values range from
`2` through `min(K_max, staff_count - 1, distinct_profile_count)`. The selected
`k` maximizes mean cosine silhouette; an exact tie selects the smaller model.
Each cluster is labelled with its highest aggregate-weight member tags, with
alphabetical tie-breaking, instead of treating an arbitrary global tag as the
cluster identity.

`K_max` and the K-Means initialization count are explicit methodological
parameters. Current defaults are `K_max = 6` and `n_init = 10`; tag self-score
thresholds were removed on 2026-12-13. `evaluation/scripts/` contains a
DB-independent BENCH-01 sensitivity script that evaluates candidate settings on
a deterministic labelled fixture. It records adjusted Rand index (agreement
with known fixture groups), cosine silhouette, staff coverage, and stability
under repeated input permutations. This synthetic evaluation is a regression
and parameter-sensitivity check, not evidence that the resulting real faculty
clusters are externally valid; BENCH-03 must still validate interpretation on
representative faculty and peer data.

The 2026-10-08 sensitivity run evaluated 32 combinations across deterministic
three-group and six-group fixtures. The selected setting achieved mean ARI
`1.0000`, mean cosine silhouette `0.9921`, staff coverage `1.0000`, and
permutation stability `1.0000`; increasing `n_init` from 10 to 20 did not change
the result. The timestamped Markdown and JSON reports under
`backend/evaluation/reports/internal_expertise_tuning_20261008_033148.*` retain
all tested settings. These historical values used the former confidence-weighted method and do not
validate the current equal-weight method or real-world cluster validity.

Methodological basis:

- An equal-weight mean preserves each staff member as the unit of analysis
  without letting LLM self-scores determine tag contributions.
- L2 normalization makes staff profiles comparable by direction and keeps the
  later cosine-distance interpretation consistent with the normalized
  sentence-transformer embeddings.
- K-Means remains the existing KISS clustering method; k-means++ provides
  deliberate centroid seeding and a fixed seed/repeated initialization makes
  this implementation reproducible. See Arthur and Vassilvitskii,
  [k-means++: The Advantages of Careful Seeding](https://theory.stanford.edu/~sergei/papers/kMeansPP-soda.pdf).
- Mean silhouette measures within-cluster cohesion against nearest-cluster
  separation and supplies a bounded, data-dependent choice of `k`. See
  Rousseeuw, [Silhouettes: a graphical aid to the interpretation and validation
  of cluster analysis](https://doi.org/10.1016/0377-0427(87)90125-7) and the
  [scikit-learn silhouette definition](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.silhouette_score.html).
- Adjusted Rand index is used only where the evaluation fixture has reference
  groups; it compares partitions while correcting for chance and is invariant
  to cluster-label numbering. See the
  [scikit-learn ARI definition](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.adjusted_rand_score.html).

### Benchmarking Access, Execution, Retention, and Report Selection

The following rules are the implemented UC-15/16/17 business contract:

- **Access and sharing:** only users holding the `faculty_manager`,
  `head_of_department`, or `deputy_dean_ugpg` portfolio may run benchmarking,
  list history, open retained reports, or generate Gap Analytics. Ordinary
  academic staff cannot access these routes. Reports, history, and limits are
  shared at faculty scope rather than owned privately by the administrator who
  triggered a run.
- **Mutual exclusion:** only one Global or Peer analysis may run at a time for
  the faculty. The UI disables both actions while either is active, and the API
  independently enforces the rule with one PostgreSQL transaction-level
  advisory lock so another browser tab or administrator cannot bypass it.
  Upload preview is preparatory work; the mutual-exclusion rule applies when the
  benchmark analysis begins.
- **Global daily allowance:** at most five successfully persisted Global runs
  are allowed per faculty calendar day by default. Failed or rejected attempts
  are not counted. The API checks the persisted Global run count before calling
  OpenAlex or running embeddings. `GLOBAL_BENCHMARK_DAILY_LIMIT` changes the
  allowance, and `GLOBAL_BENCHMARK_DAILY_TIMEZONE` defines the calendar-day
  boundary; the default timezone is `Asia/Kuala_Lumpur`.
- **Retention:** Global and Peer history each retain only their five newest
  successful reports. Saving a sixth report of a type deletes that type's
  oldest report and its associated evidence through the existing cascade.
  Reports are listed separately by type. A new run keeps the administrator on
  the benchmarking page with an explicit processing state, then navigates the
  current tab only after the report has been fully persisted. Historical report
  links may still be opened separately for comparison.
- **Global output:** UC-15 stores and displays the OpenAlex retrieval time,
  field/topic provenance, research-output counts, embeddings, nearest internal
  clusters, raw cosine distances, visualization inputs, and method details. It
  does not generate an LLM executive summary. The evidence is current topic
  coverage for administrator review, not a trend forecast or proven staffing
  gap.
- **Peer output:** UC-16 is a descriptive curriculum overview. The server
  automatically excludes obvious term dates, examination logistics, marks,
  question-count instructions, and bare website/reference sections even if a
  client attempts to select them. The administrator reviews the remaining
  course/module headings and exact excerpts before saving. The current workflow
  does not embed peer text, identify a closest staff member or cluster, assign a
  coverage label, claim a gap, create a projection, or ask an LLM to interpret
  it. Five Peer overviews are retained separately from five Global reports.
- **Gap Analytics source selection:** every click selects the newest retained
  Global report at that moment. Its ID and creation time are returned and shown
  in the generated response. Peer overview IDs are absent because Peer evidence
  is not used in the score. An already open response is a snapshot and does not
  update when a newer Global report is saved; the administrator must generate it
  again.
- **Gap Analytics calculation:** evidence from the selected Global report is
  ranked by distinct raw semantic distance to internal capability clusters. The
  weakest-covered topic receives relative priority `1`, the strongest `0`, and
  a single or fully tied set receives `1`. The configured Global weight is
  `1.0`; the Peer weight is `0.0`. The displayed value determines review order
  only and is not a probability, accuracy measure, or gap-severity score. An LLM
  may explain this deterministic Global evidence but cannot change its score.

### Benchmarking Interpretation Boundary

- **UC-16 Peer curriculum overview** answers “what academic content appears in
  the uploaded files?” It does not answer “which staff member is closest?” or
  “what is our gap?” Dates, examination mechanics, marks, and bare web/reference
  text are excluded automatically; administrators can further deselect noisy or
  irrelevant sections. A syllabus for one module is valid as an overview of that
  module, but it is not evidence about the whole peer institution.
- **UC-17 Gap Analysis** currently prioritizes evidence only from the newest
  retained UC-15 Global report. This is deliberate: combining validated
  OpenAlex topic evidence with unvalidated arbitrary handbook passages would
  create an apparently precise but methodologically weak result. The report
  shows the selected Global run and retrieval time, is a snapshot, and must be
  regenerated after a newer Global run is saved.
- **Proposed, not implemented:** a future “Peer Curriculum Alignment” may
  compare administrator-confirmed academic units (course/module title plus
  description, learning outcomes, or syllabus topics) with internal capability
  clusters. It should not reduce the source to LLM-invented tags. Before this can
  feed Gap Analytics, faculty reviewers must label representative real units,
  approve the unit of analysis and interpretation, and validate the retrieval or
  ranking method. Only then should stakeholders decide whether Global and Peer
  evidence stay side by side or receive an explicit combined weighting.
Supervisor review preparation and unresolved decisions are tracked in
the REVIEW-02 task in this README.

### Human Validation Plan for Analytical Use Cases

Keep the labelled sets small and decision-focused; this FYP does not require a
large model-training programme.

- UC-8/NLP: publication-to-tag gold labels for extraction precision, recall, and
  F1 (`NLP-01`).
- UC-14: specification-to-relevant-staff judgements for ranking metrics
  (`MAP-01`).
- UC-15: administrator review of whether selected OpenAlex computer-science
  topics are relevant and whether the displayed internal coverage is plausible
  (`BENCH-02`).
- UC-16: peer sections labelled as academic-content/relevant or administrative
  noise to validate the overview filter (`PEER-01`).
- UC-17: administrator review of Global-only priority and whether the generated
  explanation is faithful to displayed evidence (`BENCH-03` and `QA-01`). Any
  later Peer alignment needs a separate faculty-labelled validation set.

For the next supervisor UAT, real synchronized staff publication/tag data may be
used as the internal evidence without waiting for the formal labelled sets.
First confirm that synchronization completed and manually inspect/correct the
demonstration staff tags. The external Peer input may be a clearly labelled
synthetic curriculum fixture rather than material attributed to a real
university. Treat it only as an extraction and overview UAT smoke check, not
evidence of alignment or a final accuracy evaluation.

## Prototype Security Baseline

SEC-01 is implemented with controls proportionate to the current FYP pilot:

- Password-reset links contain a 32-byte random bearer token, while PostgreSQL
  stores only its SHA-256 digest. Issuing a new link revokes older links for the
  account. The SEC-01 migration expires all pre-existing plaintext reset tokens.
- PDF and DOCX uploads default to a 10 MiB per-file limit; CSV uploads default
  to 2 MiB. Limits are configured through `MAX_DOCUMENT_UPLOAD_BYTES` and
  `MAX_CSV_UPLOAD_BYTES`. Validation checks extensions, declared media types,
  and PDF/DOCX/CSV content before parsing.
- Access JWTs default to 480 minutes (eight hours), reduced from seven days. This
  supports a normal pilot workday without adding a refresh-token subsystem,
  while materially reducing the exposure window of a stolen bearer token.
- Real `.env` files remain ignored. However, `backend/.env` was present in Git
  history before it was untracked. The exposed `JWT_SECRET` was rotated after
  the incident and requires no further action solely because of that commit;
  the rotation invalidated tokens signed with the old secret. All other
  sensitive credentials contained in that historical environment file,
  including the SMTP app password, have also been rotated. Removing the current
  file does not remove old values from history, so coordinate a history rewrite
  separately if the repository has not already been distributed.

This is a prototype baseline, not a claim of compliance, complete auditability,
encryption at rest, or production readiness.

## Known Technical and Documentation Gaps

- Profile endpoints are split by the existing UC-7, UC-9, UC-10, and UC-11
  concerns while retaining the `/api/v1/profile` contract. Mapping PDF rendering
  is isolated in a narrow service helper, leaving the route responsible for the
  HTTP response.
- Staff directory filtering, faculty-wide authorization scope, aggregate counts,
  stable ordering, and pagination are implemented in PostgreSQL queries. The
  current case-insensitive substring search intentionally has no speculative
  text index; PERF-02 should measure it before considering PostgreSQL trigram
  search.
- Database pool sizing uses SQLAlchemy defaults. This is acceptable until a load
  test establishes an appropriate deployment-specific value.
- There is no general response cache and no API rate limiter yet.
- Fresh-data pilot paging issue resolved 2026-11-14: author works now use
  supported basic paging (100/page, existing 1,000-work default cap). Eight
  targeted tests passed and the previously failing profile fetched all 233
  works in a separate live follow-up. See [follow-up evidence](backend/evaluation/reports/history/staff_review_followup_20261114.md).
- Auditability is limited to selected records such as sync jobs and notification
  logs; there is no comprehensive administrator audit trail.
- Focused tests exist for sync, security, search, uploads, benchmarking and other critical paths. Their presence does not close end-to-end acceptance, real concurrent database submissions, worker recovery or human evaluation.
- `docs/SCALABILITY_STRATEGY.md` is stale: it still describes synchronous sync,
  `BackgroundTasks`, ARQ alternatives, speculative cache/pool values, and an
  inaccurate model of async database waiting. Treat those sections as historical
  proposals until task DOC-01 updates the file.
- The FYP report file is not currently present in this worktree. Report changes
  therefore cannot be applied automatically; every material task must record
  the report sections that need updating when the file is restored.

## Development Roadmap (One Task per Session)

This is the execution plan as of **2026-11-14**. Core flows have code; remaining
FYP work is usability, credible evaluation, deployment/concurrency evidence and
report/viva preparation. This update is a source/document review, not a new
runtime acceptance pass.

**2026-12-13 progress:** the engineering provider selection is complete and the
application configuration now selects Gemini 3.8 Flash low. NLP-02 remains
partial only for its independent human/held-out evaluation requirements. With
UAT and human tag review deferred, the next work is a staff/admin workflow pass,
representative course/grant/Peer examples, sync concurrency/recovery and browsing
load measurements, deployment verification, and report/demo reconciliation.
Some older task notes below predate the current code (including sync recovery
and the available report DOCX); confirm evidence before treating them as missing
features. Report revisions for this model switch: NLP Implementation, Model
Selection, Comparative Evaluation and Threats to Validity.

**Start here:** follow the phase table and task details below. Choose one task
per development session. Recruitment and report drafting can proceed alongside
implementation. Formal evaluation follows a frozen protocol.

**Status rules:**

- **Recorded complete [x]:** earlier implementation/verification is recorded.
  Retain its evidence and date; this is not a fresh verification claim.
- **Partial [ ]:** code, tooling, data or drafts exist, but work or acceptance
  evidence remains. An unchecked task is not necessarily unimplemented.
- **Pending [ ]:** no completion evidence was found in the reviewed repository;
  this does not assert that no offline work has happened.
- **Future work [ ]:** outside minimum FYP completion.
- Close a task only after its acceptance criteria are met. Add evidence path,
  date, result, limitations and affected report sections. A script or a
  successful model call alone does not establish accuracy or acceptance.

### Execution Order and Status

P0 means required before final FYP evaluation/viva. P1 means pilot preparation
or conditional optimization. Tasks marked P0/P1 have a minimum FYP milestone
and additional pilot gates; the first milestone does not close the whole task.

| Order | Priority | Task | Status | Deliverable |
|---|---|---|---|---|
| 1A | P0 | REVIEW-01 | Partial | Map feedback to tasks, evidence and report sections; initial matrix is below. |
| 1B | P0 | LIT-01 | Complete | Primary-source system/method comparisons and bounded local research gap in evaluation/guides/RELATED_WORK.md. |
| 1C | P0 | METHOD-01 | Complete | Actual pipeline, model roles, aggregation and limitations in evaluation/guides/PIPELINE_METHOD.md. |
| 1D | P0 | DESIGN-01 | Complete | UC traceability, component/sequence diagrams and proposed workload/targets in docs/DESIGN_TRACEABILITY.md. |
| 1E, parallel | P0 | UAT-01 | Partial | Combined v0.2 staff review: eight FCSIT candidates, two per department. Recruitment and management review remain. |
| 2A | P0 | UI-01 | Partial | Clear identity, active view, portfolio and last-successful-update information. |
| 2B | P0 | UI-02 | Partial | Guided workflows and department composition in the expertise chart. |
| 2C | P0 | PEER-02 | Pending | Confirm peer input scope and validate overview filtering on representative material. |
| 2D | P0 | REVIEW-02 | Pending | Supervisor checkpoint before formal UAT. |
| 3A | P0 | NLP-01 | Partial | Pilot annotations, then freeze labels, metrics and development/test separation. |
| 3B | P0 | NLP-03 | Partial | Extraction-only versus extraction-plus-LLM ablation and error analysis. |
| 3C | P0 | NLP-02 | Partial | Successful controlled provider comparison and justified model choice. |
| 3D | P0 | EMBED-01 | Pending | Small human-grounded embedding check for active matching/coverage uses. |
| 4A | P0 | MAP-01 | Partial | Human-labelled course and grant ranking evaluation. |
| 4B | P0 | BENCH-03 | Partial | Administrator validation of Global coverage/priorities and Gap naming. |
| 4C | P0 | UAT-02 | Pending | Staff/admin feedback, task results, statistics and corrective actions. |
| 5A | P0 | SYNC-01 | Partial | Concurrency, recovery, repeat-sync and stage timing evidence. |
| 5B | P0 / P1 | DEPLOY-01 | Partial | Demonstrate existing Docker package; complete HTTPS/restore/rollback gates before pilot sign-off. |
| 5C | P0 | PERF-02 | Pending | Measured browsing/search and task-submission baseline under a declared faculty workload. |
| 5D, conditional | P1 | PERF-03 | Pending | Fix measured bottlenecks; add relevant controls before public access. |
| 6A | P0 | QA-01 | Partial | Final UC-1 to UC-18 acceptance record and targeted regression checks. |
| 6B | P0 | DOC-01 | Partial | Repository docs and FYP report reconciled with actual results. |
| 6C | P0 | DEMO-01 | Partial | Final demo dataset and readiness check using existing guarded tooling. |
| 6D | P0 | VIVA-01 | Pending | Rehearsed demonstration, panel responses and fallback presentation. |
| After FYP | Future | RESEARCH-01 | Future work | Narrow publication question and larger experiments, if pursued. |

**Dependencies:** start recruitment early. Preliminary feedback/annotations may
refine NLP-01 before the protocol is frozen. NLP-03 and NLP-02 share the frozen
labels; preliminary MAP-01 examples can inform EMBED-01, but final ranking runs
use the selected frozen model. UAT-02 needs reviewed workflows and recruitment,
not publication-scale experiments. Phase 5 can run alongside evaluation once
target paths are stable: use focused smoke checks first, then final QA-01.
Draft the report throughout; DOC-01 is its final reconciliation. PERF-02 does
not depend on final QA-01, avoiding a circular acceptance dependency.

### Feedback Sources and Scope Boundaries

Sources: [supervisor meeting on 2026-10-20](docs/FYP2%20Meeting%201.docx)
(recording timestamps below) and FYP1 panel comments supplied by the user.
Panel teaching backgrounds do not create extra requirements. Source documents
do not authorize email sending, data resets or implementation of every suggestion.

| Feedback | Response tasks | Current evidence / closure |
|---|---|---|
| Panel 1: no related-work comparison | LIT-01 | Completed 2026-11-14: [system and method comparisons](backend/evaluation/guides/RELATED_WORK.md); report integration awaits report source. |
| Panel 1: deployment for a huge audience | DESIGN-01, SYNC-01, DEPLOY-01, PERF-02; PERF-03 if justified | Queue/package exist; measured capacity and recovery remain. |
| Panel 1: all modules developed using AI | METHOD-01, DESIGN-01 | Ambiguous; distinguish AI-assisted development from runtime AI and clarify if needed. |
| Panel 1: problem clearly presented | LIT-01, DESIGN-01 | Positive feedback; strengthen comparison/traceability, not a problem rewrite. |
| Panel 2: NLP model unclear; LLM comparison questions | METHOD-01, NLP-01/02/03, EMBED-01, MAP-01 | Preliminary scripts/results do not close formal evaluation. |
| Supervisor 09:03-12:55: roles and dual-role labels | UI-01 | View toggle exists; clearer labels remain. |
| Supervisor 13:54-14:28: last update visibility | UI-01 | History timestamps exist; validate discoverability. |
| Supervisor 16:18-18:14: skip processed papers and explain batch/API delays | SYNC-01, PERF-02 | DOI filtering exists after fetch; repeat-sync and timing evidence remain. |
| Supervisor 22:59-25:01: 3-5 reviewers and feedback statistics | UAT-01/02, NLP-01, MAP-01 | No completed feedback record reviewed. |
| Supervisor 28:38-30:57: alternative APIs/configuration | METHOD-01, DOC-01 | Current source/code configuration accepted; replacement and settings UI not required. |
| Supervisor 31:07-31:52, 35:42-36:43: intuitive workflow/UI | UI-01/02, UAT-02 | Verify with unfamiliar users. |
| Supervisor 32:04-34:13: websites/handbooks, no universal syllabus | PEER-02 | Bound scope; no implicit crawler requirement. |
| Supervisor 34:38-34:55: department colors/counts | UI-02 | Current chart has one color and aggregate department counts. |
| Supervisor 35:07-36:43: testing, report/viva, backend/NLP/LLM explanation | QA-01, METHOD-01, DOC-01, VIVA-01 | Implementation exists; acceptance/report closure remains. |
| Supervisor 35:07, 38:54-39:20: management input and CC supervisor | UAT-01 | Verify contact transcribed as Pam Ramzani before sending. |
| Supervisor 37:04-37:14, 39:24-39:33: review improvements together | REVIEW-02 | Meeting to arrange. |

Quarterly sync already exists. Public titles/abstracts were accepted in the
discussion, but this is not formal ethics/compliance approval. A research topic
may be part of a course, not a whole course: semantic distance is not an automatic
curriculum gap. Topic-granularity feedback belongs in BENCH-03. The obscured
transcript at 24:53 cannot establish a more specific requirement. Five reviewers
is a suggested total target, not a requirement for five in each role.

### Phase 1 - Prepare Evidence and Recruit Reviewers

#### [ ] REVIEW-01 - Maintain the Feedback Response Matrix

**Status:** Partial; initial mapping is above. **Source:** supervisor and panels.
**Report:** revision record / feedback response appendix.

**Goal:** give every comment a concrete response and verifiable closure.

**Acceptance criteria:**

- Track original feedback, interpretation, task ID, evidence path, report section
  and status; distinguish requirements, suggestions and accepted scope.
- Add dated evidence as tasks close; record justified deferrals and limitations.
- Resolve ambiguous comments if they materially change scope. Do not infer
  requirements solely from panel members' teaching specialisms.

#### [x] LIT-01 - Compare Related Systems and Research Methods

**Status:** Complete 2026-11-14. **Source:** Panel 1. **Report:** Related Work / Research Gap.

Evidence: [Related systems and research methods](backend/evaluation/guides/RELATED_WORK.md)
compares UMExpert, VIVO, Elements Discovery and a documented Pure deployment,
then expert-retrieval models, SciBERT, SBERT, SPECTER and SciRepEval. Sources were
opened and checked; undocumented features are labelled unknown. The local
research question and evaluation comparisons are explicit without claiming
invented algorithmic novelty. Documentation-only work; no software tests needed.

**Goal:** establish what existing work solves and what this project contributes.

**Acceptance criteria:**

- Select directly relevant expertise systems and NLP/matching research; separate
  system and method tables where their purposes differ.
- Compare users, sources, extraction, human validation, course/grant matching,
  benchmarking, evaluation and limitations.
- Cite primary publications/official descriptions. Mark unreported features as
  unknown rather than assuming absence.
- Explain a specific gap and bounded contribution; avoid unsupported novelty claims.

#### [x] METHOD-01 - Explain the NLP Pipeline and AI Responsibilities

**Status:** Complete 2026-11-14; [actual pipeline and synthetic walkthrough](backend/evaluation/guides/PIPELINE_METHOD.md). Implementation documentation, not accuracy validation.
**Source:** Panel 2 and supervisor. **Report:** Methodology / NLP / Implementation.

**Acceptance criteria:**

- Diagram source data, cleaning, candidate extraction, LLM normalization,
  embedding and persistence. Explain what text each actual stage consumes;
  do not assume every stage consumes both title and abstract.
- Record inputs/outputs, actual model or algorithm, revision, parameters,
  truncation/selection and failure/fallback behavior for each stage.
- Separate extraction, embeddings, LLM text generation, deterministic ranking
  and clustering; explain which outputs each stage can affect.
- Explain publication-to-staff aggregation, deduplication, equal weighting and human
  validation, including the limits of inferring expertise from collaborative papers.
- Walk through one redacted or synthetic input-to-output example.
- Distinguish AI-assisted coding from runtime AI. Document the student's design,
  review and testing responsibility without inventing past tool use. Clarify
  Panel 1's ambiguous wording with the supervisor if necessary.
- Explain source coverage/topic granularity. Provider replacement and an admin
  configuration UI are not required by this task.

#### [x] DESIGN-01 - Trace Requirements and Define the Deployment Workload

**Status:** Complete 2026-11-14; [traceability, diagrams and declared workload](docs/DESIGN_TRACEABILITY.md). Capacity and end-to-end acceptance are not yet measured.
**Source:** Panel 1. **Report:** Requirements / System Design / Deployment.

**Acceptance criteria:**

- Map problem -> requirement/use case -> module -> verification -> result.
  Reuse UC-1 to UC-18 instead of inventing another requirement framework.
- Update component/deployment diagrams and a sync sequence diagram covering job
  commit/enqueue, polling, duplicate handling and failures.
- Explain modular-monolith, database and queue decisions through concrete trade-offs.
- Define staff count, concurrent sessions, publications per staff, simultaneous
  sync submissions and quarterly batch size for a plausible faculty workload.
- Set PERF-02 targets before measuring; separate registered users, concurrent
  requests, queue throughput and total batch completion.
- Distinguish measured supported workload from proposed larger-scale evolution.

#### [ ] UAT-01 - Prepare Feedback Materials and Recruit Participants

**2026-12-14 revision:** new collection follows [combined staff review v0.2](backend/evaluation/guides/STAFF_REVIEW_V2.md).
Eight candidates, two per department; one form replaces two-contact A/B.
Use current Gemini publication evidence and a fixed maximum 12-tag review subset.
Acceptance is not accuracy. Recruitment, wording pilot and human feedback remain
pending. The seven-person notes below describe the preserved November package.
All eight new profiles were generated: 221 abstracts, 366 complete tags, 96
reviewed tags. Private materials: `backend/evaluation/private/2026-12-14/packets/`.
See the [generation record](backend/evaluation/reports/staff_review_preparation_20261214.md).

**Status:** Partial; fresh-data staff review protocol and collection tooling
prepared on 2026-11-14. Recruitment, pilot responses and management instruments
remain outstanding; no outreach has been sent.
**Source:** supervisor. **Report:** Evaluation Design / Participants.

**Acceptance criteria:**

- The supervisor suggested approximately 3-5 participants overall. The user's
  2026-11-14 decision is to prepare 5-8 FCSIT staff across departments, preferably
  with larger publication histories; management feedback remains a separate
  activity. Report actual recruitment and sample limitations.
- Prepare separate staff tag feedback and management ranking/coverage feedback
  materials, source evidence, task instructions and consistent questions.
- Pilot the questions. User feedback is not algorithm gold truth unless collected
  under the relevant annotation protocol.
- Verify the management contact transcribed as Pam Ramzani; coordinate with the
  supervisor, who offered lecturer-contact help. CC her on feedback emails as
  requested. This task record does not authorize an agent to send emails.
- Keep identifiable invitations/responses private; track follow-ups and permissions.

The [staff review protocol](backend/evaluation/guides/STAFF_REVIEW_PROTOCOL.md) separates
independent self-description, accuracy judgements, tag acceptance and algorithm
metrics. Existing ORCID IDs may be reused after source verification; database
expertise tags and publications are excluded. Generate fresh predictions before
optimizing runtime, recording stage timings during the same pilot. Identifiable
materials and raw runs are kept in ignored `backend/evaluation/private/`.
This preparation does not close UAT-02, NLP-01 or a performance benchmark.

**Historical distribution (2026-11-14):** seven complete profiles across four departments in
`backend/evaluation/private/2026-11-14/FCSIT_staff_review_20261114_v2.zip`.
P01-P06 retain original predictions; P07 uses a separate successful follow-up.
No participant responses or outreach yet.

**Original baseline (preserved):** six complete profiles across four FCSIT
departments, using 161 freshly retrieved abstracts, produced 222 unedited tags
in 34 successful LLM batches. One additional candidate failed at OpenAlex cursor
pagination and has no generated-tag review. The six successful profiles took
1,299.5 seconds in total; 90.6% was LLM normalization. These timings exclude
queue wait, tag embedding and database persistence. See the
[baseline evidence](backend/evaluation/reports/history/staff_review_pilot_20261114.md)
and the private `backend/evaluation/private/2026-11-14/packets/START_HERE.html`
for individual English forms and invitations. Four focused tooling tests passed.
Human accuracy/acceptance results, outreach and management review remain pending.

### Phase 2 - Improve User Flows and Review Them

#### [ ] UI-01 - Clarify Roles, Active Views and Update Times

**Status:** Partial; dual-role switching and completion timestamps exist.
**Source:** supervisor 09:03-14:28. **Report:** UC-6/12 / UI Design.

2026-11-14 implementation: Academic view / Administration switch with
pressed state, account role and portfolio labels, and the latest successful
check found in recent personal history beside the update action. Failed latest
attempts are separate. Dual-role personal history is now filtered to that user.
History is capped at 50 jobs: absence of a success is not labelled "never synced".
Browser and unfamiliar-user validation remain pending.

**Acceptance criteria:**

- Show Academic Staff / Faculty Administrator and relevant portfolio clearly.
  Distinguish account identity from active view; do not rely only on color.
- Replace ambiguous Staff View wording with an understandable academic-view label
  while preserving same-account switching and backend authorization.
- Verify users can identify their role, current view and switching action.
- Confirm last-successful-update discoverability; place it near the action if
  needed. Distinguish last attempt, failure, success and successful no-new-data.

#### [ ] UI-02 - Guide Analytical Workflows and Show Department Composition

**Status:** Partial; department-stacked chart, legend, expandable counts and
accessible counting-rule information added 2026-11-14. Unfamiliar-user review
remain pending. The analytical-page content pass was implemented on 2026-11-14: redundant module explanations and defensive status copy removed; source/score definitions use keyboard- and touch-operable information controls. Frontend build passed. Browser automation connection was unavailable, so visual acceptance is not claimed.
**Source:** supervisor 31:07-31:52, 34:38-34:55.
**Report:** UC-6/13-17 / UI / Usability.

**Acceptance criteria:**

- Make purpose, inputs and next actions apparent through layout, concise labels
  and states. Follow AGENTS.md's frontend content rules: no repeated subtitle,
  module explanation, generic disclaimer, per-button essay or long empty state.
  Keep interpretation details in accessible information-icon tooltips only
  when omission could cause a wrong decision.
- Review loading, empty, disabled, duplicate, failure and recovery states without
  introducing another job mechanism.
- Show department composition within expertise areas using counts, consistent
  colors and a legend. Define counting rules so segments reconcile with totals;
  provide text rather than relying on color alone.
- Record unfamiliar users' task completion/confusion and resolve material blockers;
  screenshots or visual restyling alone do not close the task.

#### [ ] PEER-02 - Validate Peer Overview Inputs

**Status:** Pending validation; PEER-01's descriptive overview already exists.
**Source:** supervisor 32:04-34:13. **Report:** UC-16 / Data / Limitations.

**Acceptance criteria:**

- Confirm a manageable input scope such as public handbooks/course documents in
  supported PDF/DOCX formats; explain variation and handbook unavailability.
- Review academic content versus administrative noise on representative permitted
  material, retain provenance and record extraction/filter errors.
- Keep synthetic fixtures labelled as smoke tests, not real-institution evidence.
- Do not implicitly add crawling, staff matching or Peer gap scores; future
  course-level alignment requires a separately approved human-labelled method.

#### [ ] REVIEW-02 - Review Improvements Before Formal UAT

**Status:** Pending. **Depends on:** UI-01/02, UAT-01 materials, PEER-02 scope proposal.
**Report:** stakeholder decisions / UAT preparation.

**Acceptance criteria:**

- Arrange the next supervisor review through the user; prepare before/after UI,
  sample outputs, recruitment progress and evaluation plan.
- Record decisions on Peer scope, topic granularity, Gap naming, participant roles
  and unresolved panel wording.
- Resolve material workflow blockers before formal UAT; recruitment/preliminary
  annotation may continue alongside improvements.

### Phase 3 - Establish Credible NLP and Model Evidence

Minimum NLP protocols, ablation, provider comparison and embedding suitability
are core FYP evidence, not optional post-FYP publication work. Keep them small
and reproducible; training or fine-tuning a new model is not required by default.

The [27-paper DeepSeek run](backend/evaluation/reports/history/llm_comparison_20260621_151231.md)
and [5-paper comparison](backend/evaluation/reports/history/llm_comparison_20260621_151905.md)
are historical development results using older models and metric definitions;
GPT/Gemini calls in the latter failed. They do not establish current provider
quality, and no validated 0.85 soft-F1 acceptance threshold has been established.
The [current engineering comparison](backend/evaluation/reports/nlp_optimization_20261213.md)
measures real latency, usage and evidence reliability; independent label accuracy
remains pending.
Unmatched staff tags are unconfirmed candidates, not automatically genuine
discoveries. Correct unsupported conclusions under NLP-02/03 and DOC-01.


#### [ ] NLP-01 - Repair and Freeze the Golden-Set Evaluation Protocol

**Status:** Partial; [draft v0.2 protocol](backend/evaluation/guides/GOLD_PROTOCOL.md)
and metric-v2 repairs added 2026-11-14. Publication evaluation now uses one-to-one
semantic matching, document-macro and pooled-micro metrics, and explicit LLM
failure output. Independent annotation, instruction pilot and held-out freeze
remain pending; provider metric tooling now shares production evidence checks.
Verification: `tests/test_tag_evaluation_metrics.py` ? 9 passed.
**Depends on:** METHOD-01 and pilot annotation, supported by UAT-01 recruitment.
**Report:** Dataset / Annotation / Evaluation Methodology.

**Acceptance criteria:**

- Separate publication tags, staff expertise and specification-to-staff relevance;
  define inclusion, granularity and sampling rules for each.
- Pilot instructions; record annotators, disagreement resolution and agreement
  where appropriate. AI-generated labels are not independent human ground truth.
- Freeze development/test separation before final evaluation; do not tune on
  test examples or invent a training split when no training occurs.
- Define exact/semantic matching, threshold selection, duplicate/many-to-one
  handling, micro/macro aggregation and per-document metrics. User acceptance,
  semantic coverage and strict accuracy are different measurements.
- Save dataset version, model/revision, prompts, parameters, seeds and run dates;
  report sample size, uncertainty and study limitations.

#### [ ] NLP-03 - Measure the Contribution of LLM Normalization

**Status:** Partial; extraction-only/full-pipeline evaluation tooling exists.
**Depends on:** NLP-01. **Source:** Panel 2.
**Report:** Ablation / Error Analysis / Threats to Validity.

**Acceptance criteria:**

- Compare extraction-only with extraction plus LLM on identical frozen examples;
  preserve predictions and report improvements and regressions.
- Explain vocabulary normalization separately from unsupported expertise inference.
- Analyze missing abstracts, source coverage, collaborative publications, label
  granularity, LLM errors and human disagreement using actual observed cases.
- Treat unmatched self-declared tags as requiring review, not proven discoveries.
- Separate fixes from limitations and preserve reproducible run settings.

#### [ ] NLP-02 - Compare LLM Providers Fairly

**Status:** Partial; controlled comparisons, development-reference P/R/F1 and
isolated sync runs exist (2026-12-13; current timing scope 30 papers), but independent human labels and a held-out quality
comparison remain pending. **Depends on:** NLP-01 and successful small API smoke checks.
**Report:** Model Selection / Comparative Evaluation.

**Acceptance criteria:**

- Resolve invocation failures before comparing quality; check current official
  model/API documentation and pricing when conducting the study.
- Compare DeepSeek and selected alternatives with the same data, prompts,
  temperature, output requirements and retry rules; disclose provider differences.
- Report quality, parse success, API failures, p50/p95 latency and measured or
  explicitly estimated cost separately. API failures are not proof of poor NLP quality.
- Choose a provider from observed trade-offs and fallback behavior, not a
  pre-written conclusion that DeepSeek must win.
- Preserve versions, prompts, dates and raw metadata without secrets; correct
  unsupported claims in docs/LLM_EVALUATION.md and affected evaluation descriptions.

#### [ ] EMBED-01 - Confirm the Shared Embedding Model Is Good Enough

**Status:** Pending formal evaluation; the shared model is used already.
**Depends on:** NLP-01 protocol and preliminary MAP-01 examples.
**Report:** Embedding Selection / Evaluation / Limitations.

**Acceptance criteria:**

- Prepare a small human-judged set, approximately 30-50 examples as a planning
  target: expertise pairs and course/grant-to-expertise pairs, including clear
  matches, difficult related cases and unrelated pairs.
- Check the current all-MiniLM-L6-v2 baseline; optionally compare at most one
  justified candidate on identical data. Analyze ranking/similarity errors.
- Include administrator-reviewed topic/capability examples if making UC-15
  embedding claims. UC-16 currently has no embedding or alignment task.
- Freeze an adequate model, revision, input limits and data version for final
  MAP-01 runs; do not fine-tune by default.
- If replacement is evidence-backed, document a data-preserving one-time
  regeneration of affected embeddings/reports; do not build online model switching.

### Phase 4 - Validate Decisions and User Acceptance

#### [ ] MAP-01 - Evaluate Course/Grant Matching

**Status:** Partial; ranking exists, labelled evaluation remains. **Depends on:** DOCREP-01, NLP-01 and EMBED-01 for final runs; prepare preliminary examples earlier.

**Goal:** demonstrate that UC-14 ranking is meaningful rather than only runnable.

**Acceptance criteria:**

- Before evaluating weights, use DOCREP-01 to remove repeated/administrative
  noise, retain title, duties/objectives, requirements, and technical topics,
  and represent long specifications as administrator-selected, token-bounded
  sections so the model does not silently judge only a truncated prefix.
- Create a small labelled set of specifications and relevant staff/expertise.
- Select ranking metrics appropriate to the task (for example Precision@K,
  Recall@K, MRR, or nDCG) and justify them.
- Evaluate the existing 0.7 cosine / 0.3 spreading weights and threshold without
  tuning on the final test examples.
- Record baseline results and only change weights when evidence supports it.
- Keep the current best-tag staff score unless labelled errors show that a
  staff-profile representation materially improves ranking; do not add a second
  scoring architecture speculatively.
- Add deterministic scoring regression tests and update the FYP evaluation text.

#### [ ] BENCH-03 - Validate Gap Analytics and Decide Whether to Combine Sources

**Status:** Partial; Global-only priority generation exists; human validation remains. **Depends on:** BENCH-02 and supervisor decisions recorded in
the REVIEW-02 task in this README. A future
Peer alignment also depends on a new faculty-labelled validation task.

**Current implementation (2026-10-20):** UC-17 selects the newest retained
Global report, preserves its provenance and raw cluster distances, and produces
a Global-only relative review-priority queue. Global weight is `1.0`; Peer is
explicitly excluded with weight `0.0`. The result is a snapshot and its score is
not a probability or validated gap-severity measure.

The previous provisional 50/50 Global/Peer queue is superseded because the Peer
input is now a descriptive curriculum overview and has no validated comparable
score. Focused tests must preserve this exclusion and the missing-Global error.

**Decision and validation still required:**

- Ask whether the current view should retain the “Gap Analysis” name or be
  renamed to “Global Coverage Priorities”.
- Validate selected Global-topic relevance, cluster alignment plausibility, and
  the faithfulness of any optional LLM explanation with administrators.
- If Peer alignment is later approved and validated, ask whether sources should
  remain side by side or receive a combined priority; add weights only after the
  management decision and interpretation are documented.

**FYP report update required when available:** replace the old 50/50 method with
the current Global-only boundary and clearly mark any future combined method as
proposed until stakeholder-approved and validated.

#### [ ] UAT-02 - Collect and Analyze Staff and Management Feedback

**Status:** Pending. **Depends on:** UAT-01, REVIEW-02 and stable reviewed workflows.
**Report:** User Acceptance / Findings / Limitations.

**Acceptance criteria:**

- Academic participants accept, modify, reject or add tags with explanations.
- Management participants review course/grant rankings, topic relevance, coverage,
  priority usefulness and Peer readability.
- Record task completion, assistance, confusion, errors and recovery. Report
  actual sample counts/denominators and negative feedback.
- Keep acceptance statistics separate from algorithm metrics; a small convenience
  sample does not prove faculty-wide validity.
- Record fixes and unresolved feedback. Keep identifiable responses private and
  use redacted aggregate evidence in the report.

### Phase 5 - Verify Recovery, Deployment and Faculty Workload

#### [ ] SYNC-01 - Complete Queue Recovery and Operations Validation

**Goal:** validate the durable sync behavior under realistic failures.

**Acceptance criteria:**

- Test concurrent duplicate submissions against the PostgreSQL constraint.
- Test worker failure/redelivery and ensure a job cannot silently remain running
  forever; define a simple stale-job recovery policy if needed.
- Verify manual, first-login, administrator, and quarterly triggers use the same
  path and progress states.
- Document worker/Beat restart and failure-diagnosis commands.
- Do not add another queue, SSE, or WebSocket transport.
**Status:** Partial; queue/deduplication exist, operational evidence remains.
**Depends on:** DESIGN-01 workload. **Report:** UC-8/12 / Concurrency / Performance.

**2026-11-14 focused development and evaluation:** retryable provider failures
now keep the same job `QUEUED` during the existing 30/60-second Celery backoff,
preserving the active-job constraint and UI guard. Exhausted retries, permanent
HTTP failures and retry-publication failures become terminal `FAILED` results.
Terminal failed jobs are no longer restarted by duplicate delivery; a manual
retry creates a new job. Delivery claims use a row lock before committing
`RUNNING`. No schema or frontend contract changes were needed.

`tests/test_sync_retry.py` and `tests/test_sync_queue.py`: **18 passed**.
The existing isolated PostgreSQL concurrency check produced one queued job and
four conflicts from five simultaneous same-user submissions, and five separate
jobs for five different users. See [focused evidence and remaining gaps](backend/evaluation/reports/history/sync_retry_20261114.md).
Broker/worker crash recovery, concurrent worker delivery, stale-job recovery,
and first/repeat-sync end-to-end timings remain unverified; SYNC-01 stays partial.
Report updates: UC-8/12 exception flows, Concurrency, Operational Recovery,
and Evaluation/Limitations when the report source is restored.

**Additional supervisor/panel acceptance criteria:**

- Test different users concurrently as well as repeated submissions by one user;
  ensure status and results cannot cross between users.
- Repeat an unchanged-profile sync and inspect publication/tag changes and costly
  calls. DOI filtering happens after fetch; skipping NLP is not incremental fetching.
- Measure fetch, extraction, LLM and persistence time for first/repeat sync and
  larger publication histories; distinguish queue wait from processing time.
- Explain API-bound batch delay with measurements and fix only proven redundant
  work, preserving finite timeouts and bounded retries.

#### [ ] DEPLOY-01 - Create a Reproducible Faculty-Pilot Deployment

**Status:** Partial. **Report:** Deployment / Recovery / Operational Limitations.

**FYP minimum (P0):** demonstrate reproducible Linux/Docker startup, migration,
API/frontend/worker/Beat connectivity and a queued job; retain commands/results
for PERF-02. A public endpoint is not required solely to answer the panel.

**Pilot gates (P1):** complete HTTPS, restore, rollback and the remaining criteria
below before checking the whole task complete. PERF-03 tuning is conditional on
measurements, not a mandatory infrastructure expansion.

**Acceptance criteria:**

- Provide a Linux/Docker deployment for frontend, API, worker, Beat, Redis, and
  PostgreSQL with secrets supplied outside version control.
- Run exactly one Beat scheduler and document worker scaling.
- Add health checks, structured logs, backup/restore instructions, and database
  migration procedure.
- Document HTTPS/reverse-proxy configuration and a rollback procedure.
- Call it production-ready only after QA, security, backup restore, and load
  targets have been demonstrated.

**Partially implemented 2026-10-18:** `deploy/compose.yaml` packages PostgreSQL, persistent
Redis, a one-shot Alembic migration, FastAPI, scalable Celery workers, exactly
one Beat scheduler, the built React/Nginx frontend, and Caddy HTTPS on one Linux
host. It includes service health checks, JSON application/access logs with
rotation, externalized secrets, persistent data/model-cache volumes, guarded
backup/restore scripts, and documented migration, diagnosis, scaling, update,
rollback, and shutdown procedures in `docs/DEPLOYMENT.md`. This is a faculty-
pilot/UAT package. Live HTTPS deployment, a restore drill, QA-01, SYNC-01, and
PERF-02/03 evidence remain outstanding, so the project is not described as
production-ready.

When the FYP report is restored, update Deployment Architecture, Operational
Recovery, Security Limitations, and Performance Evaluation with the single-host
pilot topology, one-Beat invariant, secrets boundary, health/logging behavior,
backup/rollback procedure, and remaining evidence gates.

Compose configuration parsing passes, but a real Linux image build, HTTPS
launch, migration run, and restore drill are still required before this task can
be checked complete.

#### [ ] PERF-02 - Establish a Load-Test Baseline

**Status:** Pending; minimum measured baseline is P0 for Panel 1. **Depends on:** DESIGN-01 targets, PERF-01, a runnable DEPLOY-01 environment and focused smoke checks. Final QA-01 follows later.

**Acceptance criteria:**

- Seed a documented realistic faculty dataset with no real personal data.
- Test normal browsing/search and separately test expensive job submission.
- Record throughput, p50/p95 latency, error rate, database pool waits, and worker
  queue depth using a small reproducible scenario.
- Define faculty-pilot targets before changing configuration.
- Commit the scenario/configuration, not generated large result files.

#### [ ] PERF-03 - Tune Only the Bottleneck Found by PERF-02

**Status:** Pending and conditional on PERF-02 measurements or public-access requirements. Record a justified deferral if no tuning is needed.

**Acceptance criteria:**

- Prefer query/index improvements first.
- Tune connection pool and worker concurrency within PostgreSQL/server limits.
- Add a narrow Redis cache only if repeated reads remain a measured bottleneck;
  document key, TTL, invalidation, and Redis-down fallback.
- Add rate limiting first to login/reset, sync, uploads, and expensive AI or
  benchmarking endpoints when preparing public access.
- Record before/after evidence. Do not add Kubernetes, Kafka, Redis Sentinel,
  read replicas, or microservices for the current FYP.

### Phase 6 - Close Acceptance, Documentation and Demonstration

#### [ ] QA-01 - Critical End-to-End Acceptance Pass

2026-11-14 focused regression: UC-11 now validates the remaining tags before
committing edits, so rejecting removal of the final tag does not persist that
removal. `tests/test_expertise_refine_transaction.py`: 2 passed; live browser
and concurrent database acceptance remain pending.

**Status:** Partial; focused tests exist, final acceptance remains. **Depends on:** feature/UAT fixes and SYNC-01; retain phase-5 evidence.

**Goal:** verify the implemented UC-1 to UC-18 prototype as a user, not just by
static inspection.

**Acceptance criteria:**

- Execute and record a concise manual acceptance checklist for registration,
  approval, login, first/manual sync, profile maintenance, search, mapping,
  benchmarking, gap analysis, and export.
- Add automated tests only for critical failures found during this pass.
- Confirm database migrations from a clean database and frontend production
  build.
- Update every use-case status in this README from observed results.

#### [ ] DOC-01 - Reconcile Scalability Documentation and FYP Report

**Goal:** make documentation describe the implemented system.

**Acceptance criteria:**

- Replace synchronous/`BackgroundTasks` statements in
  `docs/SCALABILITY_STRATEGY.md` with the current Redis/Celery design.
- Correct the explanation of async database connection waiting: awaiting a pool
  connection yields the event loop; the risks are request latency, pool timeout,
  backlog, and database connection limits, not a traditional thread being held.
- Separate implemented behavior, proposed pilot work, and future scale work.
- Remove arbitrary pool/cache claims until measurements exist.
- When the report file is restored, update architecture, UC-3/8/12 flows,
  concurrency, benchmarking source/method, limitations, and evaluation sections.
**Status:** Partial; README organization is updated, other documents/report still
need reconciliation. Updating this checklist does not complete those edits.

**Additional acceptance criteria:**

- Incorporate LIT-01 into Related Work; DESIGN-01 into Requirements/System Design;
  METHOD-01 into NLP/Implementation; NLP-01/02/03, EMBED-01, MAP-01 and UAT-02
  into Evaluation and Threats to Validity.
- Align descriptive Peer behavior, Global-only priorities, UI changes, provenance
  and faculty-wide directory permissions across documents.
- Separate expectations, old results and new observations; correct unsupported
  provider-quality and unmatched-tag discovery claims.
- Verify source/API terms and price statements against current official sources
  when revising those claims.
- Obtain the absent FYP report source; until available retain these named report
  sections as the handoff instead of claiming the report was edited.

#### [ ] DEMO-01 - Prepare a Clean Local Demonstration Dataset

**Depends on:** QA-01 and DOC-01. Run this only as the final preparation step
before the FYP demonstration, after normal development data is no longer needed.

**Goal:** provide a small local graphical utility that replaces inconsistent
development records with a deliberate demo dataset without requiring the user
to register and approve each academic account manually.

**Acceptance criteria:**

- Build a local-only Tkinter window with separate fields for one staff name,
  ORCID ID, department, and a shared password for the session.
- Validate ORCID format/checksum and duplicate ORCID/name rows before making any
  database change. Do not commit staff names, ORCID IDs, generated credentials,
  or exported real data to the repository.
- Continue the confirmed local login convention
  `academic_staff[N]@um.edu.my` from the highest preserved number. Create
  academic-staff accounts directly in `active` state for this demo-only
  workflow, without sending registration or approval notifications.
- Reuse the application's password hashing, SQLAlchemy models, and existing
  durable `SyncJob`/Celery enqueue path. Do not call the harvesting service
  directly or create a second synchronization mechanism. Show enqueue success or
  failure for each created account.
- Provide a destructive reset action that is disabled outside an explicitly
  configured local/development environment. Before it runs, display the resolved
  database target, all accounts that would be removed, and every non-academic
  account selected to remain; require typed confirmation and make
  a timestamped backup/export.
- In one transaction, remove the other user-owned/demo analytical data and stale
  benchmark/mapping results while preserving all faculty-administrator accounts
  and required schema. Report what was removed.
- Keep reset and staff entry in separate GUI tabs so the user can preview and
  validate entries without deleting data. Make reruns detect existing name and
  ORCID conflicts rather than silently duplicating staff.
- After reset/import, run a focused demo-readiness check: retained administrator
  login, expected staff count, one queued/successful sync per imported ORCID, and
  no unexpected pending accounts. Record the commands and recovery steps.
- This utility is developer/demo tooling, not an administrator-facing production
  feature and not part of the normal UC-1/UC-2 registration contract.

**Partially implemented 2026-10-19:** `python -m app.tools.demo_accounts` opens
a Tkinter window with one-person input fields, a reviewable pending list, a
shared hidden password, queue results, and a separate reset-preview tab. The
Windows launcher `backend/launch_demo_accounts_gui.cmd` opens the same window
by double-click; existing CLI commands remain available. The tool validates ORCID checksums and
session/database duplicates, assigns the existing incrementing
`academic_staff[N]@um.edu.my` login format, preserves faculty administrators,
and requires a `pg_dump` backup plus exact confirmation before reset. Account
creation reuses the durable synchronization queue. See `docs/DEPLOYMENT.md`.
The local reset has not yet been executed, staff have not yet been entered, and
the post-sync readiness check remains outstanding.

When the FYP report is restored, document this only as local demonstration-data
tooling in the Implementation/Test Data Preparation section; it is not a new
administrator use case or a production bulk-account interface.

#### [ ] VIVA-01 - Prepare the Demonstration and Panel Responses

**Status:** Pending. **Depends on:** QA-01, DOC-01, DEMO-01.
**Report:** final presentation / demo checklist.

**Acceptance criteria:**

- Rehearse academic/management flows using reviewed data; prepare fallback
  recordings/screenshots for unavailable external services.
- Prepare Panel 1 answers on related work, design/requirements, AI-assisted
  development versus runtime AI, deployment limits and measured concurrency.
- Prepare Panel 2 answers on model roles, aggregation, gold labels, ablation,
  provider choice, embeddings, ranking results and limitations.
- Link claims to actual evidence. Coverage is not trend prediction, priorities
  are not proven gaps, and prototype packaging is not production readiness.
- Close REVIEW-01 with evidence/limitations and prepare the final supervisor handoff.

### Recorded Completed Implementation

These checkboxes retain previous implementation records, not new verification.
BENCH-02 still needs BENCH-03/UAT-02 human review; PEER-01 needs PEER-02 input
validation. Historical references to Peer scoring describe a superseded
experiment, not current UC-16. Do not reopen completed work without a regression
or changed requirement.

#### [x] BENCH-01 - Correct the Internal Expertise Representation

**Goal:** make the benchmark compare external concepts with actual institutional
capacity rather than clustering standalone vocabulary rows.

**Acceptance criteria:**

- Define and document the per-staff weighted profile-vector formula.
- Use retained staff-tag links equally and handle users without embeddings.
- Cluster staff vectors with deterministic parameters and meaningful labels.
- Add focused tests for weighting, empty data, and stable input/vector alignment.
- Update UC-15/16 descriptions and list the affected FYP methodology section.

**Historical implementation (2026-10-08; weighting superseded 2026-12-13):** UC-15/16 constructed one L2-normalized weighted
vector per active academic or dual-role staff profile from validated tags and
unvalidated AI tags meeting the evaluated `0.70` confidence threshold. Validated
links receive weight `1.0`; retained AI links use their confidence. Invalid or
inconsistent embeddings and empty profiles are excluded. Deterministic K-Means
selects `k` from 2 through at most 6 by cosine silhouette, uses k-means++ with
seed 42 and 10 initializations, normalizes final centroids, and labels clusters
with aggregate-weight representative member tags. A DB-independent sensitivity
script recorded all 32 evaluated parameter combinations; the selected setting
achieved mean ARI `1.0000`, silhouette `0.9921`, coverage `1.0000`, and input-
permutation stability `1.0000` on the stated synthetic fixtures. Five focused
BENCH-01 tests plus the affected UC-16 chunk regression pass. No schema, API
response, or frontend contract changed, so no migration or frontend build was
required.

When the FYP report is restored, update its UC-15 / UC-16 flows and
Benchmarking Methodology / Internal Expertise Representation section with the
staff-vector formula, evidence eligibility and weighting, silhouette-based
cluster-count selection, deterministic parameters, cluster labelling rule,
sensitivity results, and the explicit limitation that synthetic tuning is not
external validation of real faculty clusters.

#### [x] DOCREP-01 - Clean and Structure Uploaded Analytical Documents

**Goal:** give UC-14 and UC-16 the same small, deterministic extraction pipeline;
UC-14 embeds bounded chunks, while UC-16 saves reviewed source sections as a
descriptive overview. Do not add an LLM parser or OCR infrastructure.

**Acceptance criteria:**

- Continue parsing PDF/DOCX with the existing direct parsers, then remove
  repeated headers/footers and unusably short or administrative-only fragments.
- Split on detected headings, paragraphs, and sentence boundaries. For peer
  curricula, preserve course title, description, learning outcomes, and topic
  lists; for course/grant specifications, preserve title, duties or objectives,
  requirements, and technical topics.
- For UC-14, produce token-bounded chunks below the selected embedding model's
  input limit, retain boundary/final content, and generate embeddings in batches.
- For UC-16, retain reviewed academic sections as source excerpts without
  embedding or staff comparison.
- Detect image-only or extraction-poor PDFs and return a clear request for a
  text-based copy. Defer OCR unless representative UAT files demonstrate that it
  is required.
- Provide a preview in which the administrator can include or exclude extracted
  sections before UC-14 ingestion or UC-16 overview creation. Preserve filename,
  detected section, and exact source excerpt for every retained item.
- For UC-16, automatically exclude obvious administrative/examination content,
  enforce that exclusion server-side, and warn that one syllabus describes only
  that material rather than the institution.
- Reuse one focused service from both mapping and Peer overview creation rather than
  implementing two divergent chunking/filtering pipelines.

**Completed 2026-10-18:** UC-14 specification uploads and UC-16 peer-curriculum
uploads now share one deterministic, non-LLM document-representation service.
Both flows are two-stage: the API first returns a review preview, then the
administrator includes or excludes detected sections before ingestion or
analysis. The UI groups sections by file, keeps long previews in a scrollable
collapsed list, provides per-file select/clear controls, and shows default-
excluded administrative material with its reason. UC-16 exclusions cannot be
re-enabled by the client, and single-course detection warns about the limited
scope without blocking a descriptive overview.

The representation is deliberately tolerant of differing document structures:

- PDF parsing retains page boundaries long enough to remove short lines repeated
  in page-header/footer positions. DOCX parsing preserves top-level paragraphs
  and table rows in document order. Page numbers, repeated furniture, unusably
  short fragments, and clearly administrative-only sections are excluded by
  default.
- Numbered headings, common analytical headings, and short all-caps headings are
  detected with explicit rules. These labels are suggestions, not asserted
  semantics. If no reliable heading exists, the service falls back to numbered
  paragraph groups so unfamiliar templates remain reviewable. Extracted source
  text is not summarized or rewritten by an LLM.
- Selected sections are split at paragraph and sentence boundaries using the
  configured embedding model's tokenizer. `DOCUMENT_CHUNK_MAX_TOKENS` defaults
  to 220 but is capped below the model's actual input limit;
  `DOCUMENT_CHUNK_OVERLAP_TOKENS` explicitly defaults to 25. Boundary content
  and the final chunk are retained. UC-14 is limited to 4,500 selected source
  tokens and 24 chunks; UC-16 is limited to 11,000 selected source tokens and
  60 chunks. The preview shows selected tokens and estimated chunks, warns at
  80% of either budget, and disables submission above the limit. Backend token
  counting remains authoritative and over-limit content is rejected rather
  than silently truncated.
- These are conservative FYP/UAT baselines, not claimed universal industry
  constants. Azure AI Search documents 512 tokens with 25% overlap as a common
  starting point for larger embedding systems, while the configured
  `all-MiniLM-L6-v2` model card states that inputs over 256 word pieces are
  truncated and that its fine-tuning used 128-token sequences. The project's
  220-token chunks therefore stay within the smaller model's actual limit; the
  UC-specific total budgets deliberately constrain topic dilution and should be
  revisited only with recorded UAT quality evidence.
- UC-16 accepts at most 8 files per analysis, 10 MiB per file, and 25 MiB for
  the combined request. The per-file and request limits bound parsing/memory
  work; the token/chunk budgets are the accuracy-oriented limits.
- UC-14 chunks are embedded in one batched call (`EMBEDDING_BATCH_SIZE`, default
  32), not one inference call per chunk. UC-14 stores an L2-normalized mean of its
  chunk vectors for compatibility with the existing matching formula. The new
  nullable `course_grant_specs.document_payload` JSONB column preserves each
  retained chunk's filename, detected section, exact cleaned source excerpt,
  token count, model, and aggregation rule. UC-16 stores reviewed source-section
  provenance in the existing benchmark `source_payload` without embeddings.
- Extraction-poor, scanned, or image-only files receive a request for a text-
  based copy. OCR and LLM parsing remain intentionally deferred until UAT files
  demonstrate a need.

Focused DOCREP-01 tests cover repeated page furniture, administrative defaults,
heading-free fallback, token bounds/overlap/final-content retention, source
metadata, batched UC-14 embedding, and exact source-token budget enforcement.
The focused tests and frontend production build pass. Alembic migration
`c9a712e684f1` was applied to the local development database, and `alembic
check` reports no new upgrade
operations.

When the FYP report is restored, update UC-13/14/16 flows, the Document
Processing / NLP Methodology section, the database design, and the limitations
section with the review-before-analysis interaction, deterministic cleaning and
fallback rules, token-bounded batched representation, retained provenance, and
the explicit no-OCR/no-LLM-parser scope.

#### [x] BENCH-02 - Replace the IEEE Fixed-Query Global Benchmark

**Depends on:** BENCH-01.

**Goal:** replace IEEE with a reproducible, FYP-sized OpenAlex computer-science
topic coverage benchmark. Treat time-series trend detection as a later extension
unless stakeholders or the research question require it.

**Acceptance criteria:**

- Verify and use the current official OpenAlex API contract; do not guess fields.
- Remove the eight fixed `GLOBAL_QUERIES` from the active pipeline.
- Retrieve independent OpenAlex topic IDs/names and documented count or
  prominence fields, scoped to computer science; do not download arbitrary
  article samples and describe them as a ready-made trend feed.
- Compute and label a deterministic **topic coverage** comparison against
  internal staff capability. Do not call it an emerging-trend score unless a
  later task adds and validates publication windows and growth evidence.
- Persist source IDs, retrieval date, source query/filter, raw counts, embedding
  model, formula inputs, and enough provenance to reproduce a run.
- Ask stakeholders whether current topic prominence is sufficient for UC-15 or
  whether recent/baseline growth is actually required; record the decision
  before adding time-series complexity.
- Update backend schemas, migration, frontend labels/visuals, `.env.example`,
  tests, README, and the identified report sections together.
- The module works without an IEEE key. IEEE code/config is removed or clearly
  isolated as an optional future licensed source.

**Completed 2026-10-18:** UC-15 now implements a deliberately limited OpenAlex
Computer Science topic-coverage baseline. The stakeholder decision is to use
current prominence rather than time-series growth: academic frontiers take time
to reach university teaching, and staff also need time to acquire and evidence
new capability. The administrative question is therefore which established,
globally active areas appear weakly aligned with current faculty capability and
deserve human review for programme planning, staff development, collaboration,
or recruitment discussion.

The service resolves OpenAlex field `17` and its official subfields at runtime.
For each subfield it groups works by `primary_topic.id` and retains the two
largest groups after limiting the corpus to articles, reviews, books, and book
chapters. This produces a small cross-subfield set without fixed search terms or
arbitrary paper samples. It then embeds each topic name plus description and
computes `1 - max cosine_similarity(topic, internal cluster centroid)`. Higher
distance means weaker semantic coverage only; it is not a trend score, staffing
recommendation, or proven institutional gap.

Each persisted run records retrieval time, OpenAlex field and topic IDs, exact
filters and selection rule, filtered research-output counts, OpenAlex raw counts
and update dates, embedding model and input text, topic embeddings, internal
centroids, and the distance formula. The UI exposes source IDs, subfields,
counts, descriptions, nearest internal clusters, raw distances, and pending
administrator-review status, with sorting by coverage or subfield. Global runs
do not generate an LLM executive summary; the deterministic report opens in a
full page with method details expanded. Global and peer execution is mutually
exclusive, only the latest five reports of each type are retained, and the
configurable global default is five completed runs per Kuala Lumpur calendar
day. IEEE client
code, settings, and credentials have been removed. OpenAlex basic access needs
no key; `OPENALEX_API_KEY` remains optional.

The October 2026 OpenAlex topic-classifier change affects assignments to topics,
so retrieval and source update dates are retained and results from different
dates must not be treated as a stable time series. Focused tests cover the
official query shape, deterministic distance ordering/provenance, and API
contract. When the FYP report is restored, update UC-15, External Data Sources,
Benchmarking Methodology, Results Presentation, and Limitations with this
current-topic coverage design, the administrator-review boundary, the no-time-
series decision, report retention/rate-limit behavior, full-page report flow,
and the OpenAlex classifier-version caveat.

Verification completed with the three focused BENCH-02 tests and seven affected
PEER-01 regressions passing. The frontend production build passes. Alembic
migration `a61d72e5b904` was applied to the local development database and
`alembic check` reports no new upgrade operations. Live read-only OpenAlex
requests also confirmed the documented primary-topic grouping response and the
batch topic-detail fields used by the implementation.

#### [x] PEER-01 - Provide a Defensible Peer Curriculum Overview

**Depends on:** DOCREP-01.

**Current goal:** make UC-16 a reviewable source overview without implying that
arbitrary handbook paragraphs are comparable staff-capability units.

**Implemented decision (2026-10-20):** the earlier synthetic semantic-gap
baseline is superseded. It produced implausible results such as matching term
dates and examination instructions to a “closest staff” member. Synthetic
threshold calibration did not establish that handbook chunks were a valid unit
for institutional gap claims.

The active UC-16 path therefore:

- validates and parses PDF/DOCX files, removes repeated page furniture, and
  shows detected sections for administrator review;
- automatically excludes obvious term dates, examination logistics, marks,
  question-count instructions, and bare website/reference sections, with the
  same exclusion enforced by the server on submission;
- persists selected filename, heading, exact excerpt, and source provenance;
- retains the latest five Peer overviews and opens the completed overview in the
  current tab; and
- performs no Peer embeddings, nearest-staff/cluster retrieval, coverage
  thresholds, gap labels, projection, or LLM narrative.

Migration `91c7e4b2d5a0` makes Peer evidence distance nullable and removes
derived staff/gap fields from historical Peer reports while retaining their
source excerpts. The old synthetic dataset and evaluation artefacts remain only
as an audit trail of the superseded experiment; they must not be cited as
validation of the current overview or a future Peer alignment method.

The next product/research decision is intentionally deferred to
the REVIEW-02 task in this README. If course-level alignment is approved, create a new
faculty-labelled evaluation task using administrator-confirmed course/module
units. Do not reactivate the previous chunk-to-nearest-staff thresholds.

When the FYP report is restored, revise UC-16, Benchmarking Methodology,
Evaluation, Limitations, database design, and UI figures to distinguish the
superseded experiment from the implemented descriptive overview.

#### [x] PERF-01 - Move Staff Search to SQL and Add Pagination

**Goal:** fix the clearest existing query/scalability issue without adding cache.

**Acceptance criteria:**

- Confirm the faculty/department visibility rule with the user before coding.
- Apply authorized scope, search category filters, count, ordering, limit, and
  offset in SQL.
- Return pagination metadata and update all frontend callers and types.
- Add only indexes supported by the final query shape.
- Test authorization scope, category filtering, and page boundaries.

**Completed 2026-10-07:** the confirmed visibility rule is
faculty-wide for every Faculty Administrator so cross-department expertise can
be discovered; department remains a filter rather than an authorization
boundary. Authorized scope, name/department/expertise/publication filters,
aggregate counts, stable ordering, limit, and offset now run in SQL. The API
returns page metadata, all frontend callers use the paginated contract, and the
directory exposes Previous/Next controls. Focused regressions were added for
scope, categories, and page boundaries, and the frontend production build
passes. The focused PERF-01 tests, complete backend suite, and Alembic schema
check pass. No migration or index was added: the final contains-search shape
uses leading wildcards, which ordinary B-tree indexes do not accelerate at the
expected faculty-scale workload.

When the FYP report is restored, update its UC-7 / Staff Profile Search flow,
API contract, and Performance/Scalability section with the faculty-wide scope,
SQL filtering, deterministic pagination, and the decision to defer specialized
substring indexes until PERF-02 provides measurements.

#### [x] SEC-01 - Apply the Prototype Security Baseline

**Goal:** address high-value security gaps without building a compliance system.

**Acceptance criteria:**

- Store only a hash of new password-reset tokens and safely migrate or expire old
  plaintext records.
- Add configurable upload limits and validate supported file signatures/types as
  well as extensions for PDF, DOCX, and CSV flows.
- Ensure secrets and real environment files remain ignored; document credential
  rotation if any historical secret was exposed.
- Reassess JWT lifetime for pilot deployment and document the chosen trade-off.
- Add focused tests for invalid/expired reset tokens and oversized uploads.

**Completed 2026-10-06:** reset-token digests and old-token expiry are covered
by migration `d4e8b6a1c203`; bounded content-validated uploads cover PDF, DOCX,
and CSV entry points; the pilot JWT default is eight hours; and the historical
environment-file exposure is documented, including the confirmed JWT-secret
and other sensitive-credential rotations.
When the FYP report is restored, update its Security Design / Authentication
and Password Recovery section, File Upload Validation section, and Security
Limitations section with these implemented controls and their prototype scope.

#### [x] ARCH-01 - Targeted Route/Service Cleanup

**Goal:** improve maintainability after core behavior is stable.

**Acceptance criteria:**

- Split `routes_profile.py` by coherent existing concerns without changing URLs.
- Move mapping PDF rendering out of the route module into an existing/new narrow
  service helper.
- Keep SQLAlchemy access in services where appropriate; do not introduce a
  repository framework or rewrite unrelated modules.
- Existing focused tests and frontend contracts remain unchanged and pass.

**Completed 2026-10-07:** `routes_profile.py` now owns only UC-7 staff
directory/profile endpoints; UC-9 publications, UC-10 academic background, and
UC-11 expertise refinement are registered from focused route modules without
changing URLs or response schemas. Shared profile response mapping is kept in a
small API helper. Mapping-report PDF rendering moved from `routes_mapping.py`
to `services/mapping_export.py`, including the existing off-event-loop render
behavior. Focused tests lock the profile/mapping URL and HTTP-method surface and
verify that the extracted renderer still produces a PDF. No database, frontend,
or use-case behavior changed, so no migration or FYP report content update is
required for this internal maintainability refactor.

### Future Research After Core FYP Completion

#### [ ] RESEARCH-01 - Define a Publishable Research Question

**Depends on:** validated mapping/benchmarking and NLP protocols.

**Acceptance criteria:**

- Formulate one narrow research question rather than presenting the entire
  software system as the contribution.
- Candidate direction: explainable, tool-using LLM support for evidence-backed
  expertise inference or gap explanation, inspired by research on LLM tool
  interaction but not described as fault localization.
- Separate the deterministic evidence/retrieval layer from the LLM explanation
  layer and evaluate faithfulness, not only fluency.
- Define baselines, ablation study, dataset, metrics, threats to validity, and a
  reproducibility package before claiming publication readiness.

## Project Structure

```text
expertise-insight/
|-- AGENTS.md                         # Engineering and frontend design rules
|-- README.md                         # Current status and task handoff document
|-- use_cases.md                      # UC-1 through UC-18 specification
|-- compose.yaml                      # Redis service for local development
|-- backend/
|   |-- app/
|   |   |-- api/                      # FastAPI routes and dependencies
|   |   |-- core/                     # Settings, security, exceptions
|   |   |-- db/                       # SQLAlchemy models/session
|   |   |-- services/                 # Business, NLP, mapping, export logic
|   |   |-- tasks/                    # Celery task entry points
|   |   `-- worker.py                 # Celery configuration and Beat schedule
|   |-- alembic/versions/             # Database migrations
|   |-- evaluation/                   # Golden data, scripts, generated reports
|   |-- tests/                        # Focused critical tests
|   |-- pyproject.toml
|   `-- .env.example
|-- frontend/
|   |-- src/
|   |   |-- api/                      # Shared Axios client
|   |   |-- layouts/                  # Auth shell and sync status guard
|   |   |-- navigation/               # Portfolio-aware navigation
|   |   |-- pages/                    # Feature pages
|   |   |-- store/                    # Zustand auth/session state
|   |   `-- types.ts                  # Frontend API contracts
|   `-- package.json
`-- docs/
    |-- LLM_EVALUATION.md
    `-- SCALABILITY_STRATEGY.md        # Partially stale; see DOC-01
```

Generated build copies are not source code and must remain ignored. Local
`.env` and `.env.*` files are ignored except for redacted example files.

## Local Development

### Prerequisites

- Python 3.11 or later. The current developer environment uses Python 3.13.2.
- Node.js 18 or later.
- PostgreSQL 14 or later.
- Docker Desktop or a local Redis 7 server.
- SMTP credentials for real email delivery.
- Network access to ORCID/OpenAlex and an optional OpenAI-compatible LLM.

UC-15 works with OpenAlex basic access and does not require IEEE credentials.
An OpenAlex API key is optional for a larger request allowance.
UC-8 author works use supported basic paging, 100 per page with a default
1,000-work cap; a key is optional for this path. Later cursor pages have
separate key requirements; the author-works client no longer uses cursors.

### 1. Configure PostgreSQL

Create a local database, for example:

```sql
CREATE DATABASE expertise_insight;
```

### 2. Install and Configure the Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Fill in `backend/.env` with local values. Use `.env.example` as the canonical
list of settings; never put real credentials in this README or commit `.env`.

Apply migrations:

```powershell
alembic upgrade head
```

### 3. Start Redis

From the repository root:

```powershell
docker compose up -d redis
docker compose ps
```

### 4. Start the Celery Worker and Scheduler

From `backend/`, with the virtual environment active, use separate terminals:

```powershell
# Windows local development only
celery -A app.worker:celery_app worker --pool=solo --loglevel=INFO

# Run exactly one scheduler
celery -A app.worker:celery_app beat --loglevel=INFO
```

Linux/Docker worker:

```bash
celery -A app.worker:celery_app worker --loglevel=INFO
```

Celery does not automatically reload project code in the current Windows setup.
Restart the worker after changing task, queue, harvesting, NLP, or related model
code.

### 5. Start the API

From `backend/`:

```powershell
uvicorn app.main:app --reload
```

- API: `http://localhost:8000`
- OpenAPI UI: `http://localhost:8000/docs`
- Liveness: `http://localhost:8000/health`

### 6. Start the Frontend

From a separate terminal:

```powershell
cd frontend
npm install
npm run dev
```

The Vite application runs at `http://localhost:5173` and proxies `/api` to the
backend during local development.

## Verification

Run only checks relevant to changed layers. Use directly affected test files; run Alembic checks only for schema/model changes and frontend builds only for frontend source or client-facing contract changes. Documentation-only changes need neither. The commands below are references:

```powershell
# From backend with .venv active
python -m pytest tests/<directly_affected_test_file>.py
alembic check

# From frontend
npm run build
```

Current focused automated tests:

- `test_first_login_sync.py`: first login queues exactly one sync only when an
  ORCID is present.
- `test_sync_queue.py`: Redis publication failure persists a failed job state.
- `test_peer_benchmark_chunks.py`: long peer documents are split without losing
  their final content.
- `test_security_baseline.py`: reset-token hashing and invalid/expired handling,
  bounded upload reads, and disguised upload rejection.
- `test_staff_search.py`: faculty-wide administrator scope, SQL category
  predicates, pagination bounds/metadata, and deterministic limit/offset.
- `test_architecture_cleanup.py`: unchanged profile/mapping route contracts and
  mapping PDF service rendering.
- `test_internal_expertise.py`: BENCH-01 weighting, evidence filtering, empty
  data, per-staff observations, and deterministic input/vector alignment.
- test_combined_gap_analysis.py: Global-only priority ranking, Peer exclusion, provenance retention, missing-Global handling and interpretation boundaries.

Verification completed on **2026-10-06**:

- backend: **12 tests passed**, including all SEC-01 regressions;
- Alembic connected successfully but reported the local database is not yet at
  head because migration `d4e8b6a1c203` has not been applied; run
  `alembic upgrade head`, then `alembic check`;
- frontend: not rerun for SEC-01 because no frontend contract or source changed
  (the preceding TypeScript/Vite production build had succeeded).

PERF-01 verification completed on **2026-10-07**:

- focused backend: **12 tests passed** in `test_staff_search.py`;
- complete backend: **24 tests passed**;
- Alembic: `alembic check` reported no new upgrade operations;
- frontend: `npm run build` succeeded;
- PERF-01 contains no schema change or migration.

ARCH-01 verification completed on **2026-10-07**:

- focused backend: **15 tests passed** across the architecture-contract and
  staff-search suites;
- complete backend: **27 tests passed**;
- Alembic: `alembic check` reported no new upgrade operations;
- frontend: `npm run build` succeeded; the profile/mapping URL and HTTP-method
  surface is also covered by a backend regression test and matches the
  pre-change snapshot.

BENCH-01 verification completed on **2026-10-08**:

- parameter evaluation: 32 settings recorded in
  `internal_expertise_tuning_20261008_033148.json` and `.md`; selected
  `tau=0.70`, `K_max=6`, and `n_init=10`;
- focused backend: **6 tests passed** across the new internal-expertise suite
  and the affected peer-document chunk regression;
- Alembic: not run because no database model or schema changed;
- frontend: not built because no frontend source or client-facing API contract
  changed.

These dated records are historical, not current runtime guarantees. Run directly affected checks after relevant changes; do not repeat passed checks without a new change or unresolved concern.

The scripts in `backend/evaluation/` are research evaluation tools. They do not
replace software unit/integration tests.

## Documentation and Report Handoff Rule

Every completed roadmap task must update this README's status and checkbox. Also
decide whether it changes:

- functional/non-functional requirements or a use-case flow;
- architecture, deployment, database, or concurrency diagrams;
- algorithm, external dataset, model/provider, or evaluation method;
- security, scalability, limitation, or implementation-status claims.

If it does, update the corresponding repository document in the same task. When
the FYP report is available again, record and apply the matching report edits.
Never describe a proposal as implemented, and never describe an unverified
prototype as production-ready.
