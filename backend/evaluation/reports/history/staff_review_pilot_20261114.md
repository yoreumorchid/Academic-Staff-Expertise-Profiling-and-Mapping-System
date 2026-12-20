# Fresh staff tag pilot baseline

Recorded 2026-11-14. Seven FCSIT candidates across four departments; six complete
generation runs and one source-fetch failure. No human responses collected and
no outreach sent. The six completed profiles still cover all four departments
and meet the user's requested 5-8-person preparation range.

161 selected abstracts produced 222 unedited staff-tag predictions across
34 successful LLM batches. Generation is complete; accuracy and acceptance
remain unmeasured until the staff return their reviews. No existing database
expertise tags or publications were used. Only DR ONG's name and ORCID were
read from the database for identity cross-checking.

## Observed timing

Serial run on an Intel Core i7-13620H (10 cores, 16 logical processors),
device `cpu`, PyTorch threads `10`.
Configured model alias `deepseek-flash`, temperature `0.1`;
SciBERT `allenai/scibert_scivocab_uncased`, revision `24f92d32b1bfb0bcaf9ab193ff3ad01e87732fc1`.
Model loading took 12.4 seconds once; weights were
already cached locally. The per-person table excludes this one-time load.

| ID | Fetched works | Available abstracts | Used | Tags | Fetch s | SciBERT s | LLM s | Total s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P01 | 59 | 35 | 30 | 39 | 3.0 | 19.2 | 227.1 | 249.3 |
| P02 | 45 | 30 | 30 | 25 | 3.3 | 15.4 | 169.5 | 188.2 |
| P03 | 57 | 35 | 30 | 52 | 4.1 | 19.1 | 236.2 | 259.4 |
| P04 | 172 | 108 | 30 | 43 | 3.9 | 20.9 | 213.3 | 238.3 |
| P05 | 16 | 11 | 11 | 22 | 2.7 | 7.6 | 137.4 | 147.6 |
| P06 | 100 | 61 | 30 | 41 | 3.6 | 19.6 | 193.5 | 216.7 |

Successful participant processing totaled 1299.5 seconds; the median was
227.5 seconds.
LLM normalization accounted for 90.6% of that time.
Instrumented wall time including model load and orchestration was
1316.6 seconds, including the failed P07 fetch attempt
(4.5 seconds). These are single-run observations, not
capacity, concurrency, p95 or service-level measurements. Initial process/module
imports, queue wait, tag
embeddings and database persistence were not included.

## Decision

Keep these inputs and predictions frozen. Collect staff judgements before
changing tag granularity or filtering. LLM calls are the measured dominant stage;
any later batching/prompt optimization should use these saved inputs and report
both timing and tag-quality changes. Reducing the paper cap changes the evaluated
task and must not be presented as an equivalent speed improvement.

## Evidence and open findings

- P07 failed before inference: first cursor page returned 200 records, then the
  second returned HTTP 401 requiring a free API key. The author endpoint reports
  233 works. No partial-bibliography prediction was generated. Diagnostic page
  snapshots and the error record are kept privately; P07 is not in the success
  denominator or the sendable generated-tag material.
- [Official paging documentation](https://help.openalex.org/api/paging/) confirms
  that cursor pages beyond the first require a key. The current client's
  `per_page=200` is accepted only as deprecated legacy behavior; 100 is the
  supported maximum. A focused pagination compatibility change is deferred.

- Private local evidence: `evaluation/private/2026-11-14/run/`, including raw
  OpenAlex works, selected abstracts, paper candidates, exact prompts, per-batch
  predictions/status/timing, package versions and source hashes.
- `collector_at_run.py` preserves the baseline collector. The committed runner
  subsequently adds a 180-second batch timeout; this baseline was not rerun.
- The complete author-lookup snapshots show two candidates with multiple author
  records for the same ORCID. Current first-match selection was retained and
  recorded. Publication coverage and attribution need reviewer confirmation.
- The 30-abstract cap, 64-token SciBERT truncation, 4,000-character LLM context,
  overlapping context windows and exact-only cross-batch label deduplication are
  documented in [the protocol](../../guides/STAFF_REVIEW_PROTOCOL.md). Whole-staff tag counts
  can exceed the prompt's per-batch 5-10 aim; no tags were removed before review.
- One candidate has a smaller available corpus; the selection is purposive and
  not a faculty census or a held-out accuracy benchmark.
- Identity sources and individual forms are in ignored `evaluation/private/`.
  Staff first return independent expertise descriptions, then review predictions.
  Responses, accuracy/acceptance calculations, management feedback and live UI
  observation remain pending.

## Verification and report handoff

Four focused tests passed: two collection tests and two packet-integrity tests.
No application routes, schemas, database models or frontend source changed;
no Alembic check or frontend build was run. Timing statistics above come from
the live fresh-data pilot, not the mocked tests.

UAT-01 remains partial; UAT-02, NLP-01, SYNC-01 and PERF-02 are not closed.
When the FYP report source is restored, update Evaluation Design / Participants,
Dataset and Annotation, NLP Implementation, Performance Evaluation and Threats
to Validity. Add human findings only after responses are collected.
