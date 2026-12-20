# NLP performance diagnosis and authorized local reset — 2026-12-03

## What is known about the original slow job

The pre-reset database recorded a successful job with 30 processed abstracts,
zero new publications, 0.619 seconds between creation and start, and **569.218
seconds of execution**. Its stages were not timed durably at the time. There is
no evidence supporting an exact historical per-stage breakdown. The measurements
below are a new controlled replay, not numbers retroactively assigned to that job.

## Workload and method

- Local baseline: 12 staff/dual-role identities, 1,225 publications, 798 saved
  abstracts, 387 personal tag links and 147 publication/tag evidence links.
  Eight tag links were staff-added/validated. Identifiable inventory and labels
  remain under ignored `evaluation/private/performance/20261203/inventory.json`.
- Sampled staff workload: 38 existing publication records, 30 nonempty abstracts.
  CPU: i7-13620H, 10 physical/16 logical cores; PyTorch reported 10 inference
  threads and version `2.12.0+cpu` in the six-paper probe.
- Models: SciBERT `allenai/scibert_scivocab_uncased`, embeddings
  `sentence-transformers/all-MiniLM-L6-v2`, actual remote model `deepseek-flash`
  through the configured DeepSeek endpoint. No model/prompt replacement was made.
- Scientific text was selectively recovered from the backup into a disposable
  **separate local database**, then exported to ignored private snapshots. That
  temporary database was removed. No accounts/passwords were selectively restored.
- The full replay seeded the saved 38-paper workload into a disposable schema
  and used the actual HarvestService, real OpenAlex requests, cached local models,
  remote LLM and PostgreSQL persistence. Serial mode set LLM concurrency to one
  and emulated the former per-abstract embedding loop. It did not enqueue a real
  user's task or recreate production profile records.
- The full replay succeeded: 30 abstracts processed and 47 profile tags added
  **inside the disposable schema only**, which was subsequently removed.

## Full 30-abstract serial replay

| Stage | Seconds | Interpretation |
|---|---:|---|
| Load saved profile | 0.052 | SQL plus relationship loading |
| Fetch OpenAlex publication metadata | 2.678 | 38 records returned; cached author mapping reused |
| Publication deduplication/persistence checks | 0.233 | Zero new records, matching the original job's workload |
| Abstract embeddings | 10.407 | 30 serial calls, including this process's initial model load |
| SciBERT candidate extraction | 29.089 | 30 abstracts, up to 15 candidates each |
| **LLM normalization** | **707.464** | **10 sequential requests; 94.10% of replay wall time** |
| Save tags and publication evidence | 0.329 | Canonical label embeddings and SQL/evidence persistence |
| Final result commit | 0.008 | Atomic job/result completion |
| Other lock/progress/session overhead | 1.589 | Difference from total, excluding nested aggregate stage |
| **Total** | **751.849** | **12 min 31.849 sec; successful replay** |

`harvest_total=751.294` is a nested aggregate and must not be added to the table.
Cold model loading is included in the corresponding inference stage; it is not
charged again to a warm worker for every job.

The replay was slower than the historical 569.218-second job. This demonstrates
why provider timing cannot be reconstructed from a different run or assumed
constant. The replay establishes the present bottleneck, not the exact historical
service latency or a faculty-wide capacity guarantee.

### Remote request detail

| Batch (3 papers / 45 candidates each) | Seconds | Output tokens | Reasoning tokens |
|---|---:|---:|---:|
| 1 | 85.627 | 9,013 | 7,981 |
| 2 | 107.201 | 12,186 | 10,530 |
| 3 | 26.398 | 4,689 | 3,909 |
| 4 | 80.859 | 8,989 | 8,080 |
| 5 | 74.160 | 8,962 | 7,657 |
| 6 | 31.794 | 5,913 | 5,116 |
| 7 | 69.793 | 12,286 | 10,847 |
| 8 | 88.002 | 9,667 | 8,473 |
| 9 | 64.919 | 7,700 | 6,562 |
| 10 | 78.694 | 9,069 | 7,635 |
| **Total** | **707.447** | **88,474** | **76,790** |

The 0.017-second difference from normalization stage timing covers surrounding
application work. Reasoning accounted for **86.79% of reported output tokens**;
no reasoning content, prompts, secrets or complete abstracts are logged in the
new diagnostic lines. Remote wall time includes provider/network waiting; this
instrumentation does not claim to split those two components.

[DeepSeek's current official documentation](https://api-docs.deepseek.com/guides/thinking_mode/)
states that thinking defaults to enabled/high and that temperature is ignored in
thinking mode. The application requests temperature 0.1; it must not be described
as evidence that this provider's thinking-mode output is deterministic. The
reported reasoning-token counts confirm that substantial reasoning was used.

Traceability also changes the amount of normalization work: 30 papers retain
their individual 15-candidate inputs, producing 10 whole-paper batches here.
The former anonymous merged phrase pool could have fewer requests. It is unsafe
to regain speed by discarding paper identity, assigning every batch tag to every
paper, or silently omitting required papers/evidence.

## Changes made and directly measured improvement

1. **Bounded LLM overlap:** `NLP_LLM_CONCURRENCY=2` (validated range 1–2) runs two
   independent batches in each wave. It retains the same paper grouping, prompts,
   provider/model, evidence checks and result ordering across batches. A failed
   wave is fully drained, no later wave starts, and no partial results commit.
   Setting one restores serial execution. Global remote concurrency is bounded
   by worker processes multiplied by this per-job setting.
2. **Batch abstract embeddings:** send selected abstract texts through the
   existing `embed_texts` implementation once, preserving paper order. Reject
   missing/empty vectors before marking any abstract complete.
3. **Stage/token diagnostics:** `sync_stage` records profile loading, fetch,
   persistence checks, abstract embeddings, keywords, normalization, tag/evidence
   saving and final commit. `nlp_llm_batch` records per-call wall time and token
   counts. Job IDs support correlation; no excerpt/request body is added to these
   diagnostic lines. Processing metadata now records LLM batch concurrency.

Paired live six-paper probe, same saved input and grouping:

| Measurement | Before | After | Observed change |
|---|---:|---:|---:|
| Two LLM batches, provider-default mode | 82.5226 s serial | 47.8227 s concurrency 2 | **42.05% lower LLM wall time** |
| Six abstract embeddings, warm model | 0.3204 s serial | 0.2177 s batched | 32.05% lower for this small stage |

The embedding maximum absolute vector difference was `6.71e-8`; model, text,
dimensionality and normalization were unchanged. These are small paired probes,
not repeated p50/p95 statistics, a full 30-paper optimized-run measurement or a
load test. Provider variation and stochastic outputs remain. Do not multiply
these percentages into a guaranteed quarterly completion time.

A controlled thinking-disabled probe returned faster but failed the existing
publication-evidence validation. It was not enabled in production and was not
counted as a successful speedup. A tiny JSON connectivity check succeeding does
not establish that the full NLP evidence schema is correct. A future mode/model
change requires the same frozen human-labelled dataset and separate structural
and semantic quality evaluation; these timing results do not prove accuracy.

## Authorized cleanup and verification

After the user explicitly requested first all tags, then publications, then
**Recent Profile Updates**, two backed-up transactions were applied:

| Applied scope | Removed / reset |
|---|---:|
| Personal tag links, including the 8 reviewed/custom links | 387 |
| Publication/tag evidence links | 147 |
| Unreferenced canonical tag definitions | 369 |
| User dismissals | 0 present |
| Publications | 1,225 |
| Abstracts removed through publication cascade | 798 |
| Recent Profile Updates (`sync_jobs`) | 33 |
| ORCID last-sync timestamps | Cleared for reset staff |

Accounts, login/password data, departments, phones, portfolios, ORCID bindings,
cached author mappings and unrelated historical analytical reports were not
deleted. Existing analytical reports remain historical snapshots and need to be
regenerated after new profile data exists. Login first-completion flags were not
reset, avoiding unintended first-login jobs during performance work.

Complete custom-format backups were inspected successfully with `pg_restore
--list`:

- `backend/demo_backups/pre_tag_reset_20261203_141411.dump` — 4,923,575 bytes;
  SHA-256 `c76d813a7a0803c0b22b0218c801072604c2adf2e029045069829db3bed1b5da`.
  This is the pre-cleanup backup including original tags, publications and history.
- `backend/demo_backups/pre_publications_reset_20261203_141732.dump` — 3,548,115 bytes;
  SHA-256 `31a90edbd0b8ebc19b083a09206dd2fe35e0be7da6f01dab4a1fe39fe708407f`.
  This is after tag reset but before publication/history deletion.

The earlier archive's scientific tables were selectively restored only into a
disposable database for profiling. A full production/account restore was not
attempted. Backup files, reset receipts and identifiable inventories are ignored
by Git and were not committed.

Read-only ASGI checks covered all 12 staff identities: own profile, publications,
expertise, sync history and sync status all returned the expected empty/inactive
state. Authentication was overridden for this data verification only; this was
not a new login/security test. A first one-off verification script mixed event
loops; its diagnostic setup was corrected to a single loop and the read-only
checks then passed. It made no reset or application changes.

After the real replay, explicit `public.*` counts remained zero for publications,
abstracts, profile tags and sync jobs. Disposable replay schemas and temporary
sample databases were also zero. No all-staff rebuild or quarterly stress test
was started.

## Targeted verification and reproducibility

**39 targeted tests passed** for this change:

- 5 bounded-normalization checks (`test_nlp_performance.py`): serial/two-way
  bounds, identity/order, no calls for empty work, failure drainage/no later waves.
- 18 existing provider/evidence validation checks (`test_publication_normalization.py`).
- 4 API batch-vector checks (`api/test_nlp_batch_performance.py`): one ordered
  embedding batch, incomplete vector count/empty vector rejection and durable failure.
- 11 directly related existing API regressions: no false success across provider
  stages, late-batch failure, retry, queryable progress, unchanged skipping,
  source replacement rollback and new-paper support without full recomputation.
- 1 metadata/traceability regression after adding concurrency metadata.

The initial test command encountered duplicate module basenames for the two new
test files; the API file was renamed and collection/execution then passed. No
full test suite, frontend build or Alembic check was run: no frontend source,
client response contract or database schema was changed by this optimization.
Unrelated concurrent user edits in frontend files were preserved.

Reproduction tools, from backend with its existing virtual environment:

```powershell
# Read-only local sample, explicit bounded/billable provider comparison:
python -m evaluation.archive.scripts.profile_nlp_performance --staff-name "<staff name>" --limit 6 --live-llm --compare-concurrency

# After cleanup, use an ignored scientific snapshot instead of the empty DB:
python -m evaluation.archive.scripts.profile_nlp_performance --sample-file evaluation/private/performance/20261203/sample.json --limit 6 --live-llm --compare-concurrency

# Full baseline replay, using the ignored backed-up snapshots:
python -m evaluation.archive.scripts.replay_sync_performance --staff-name "<staff name>" --inventory evaluation/private/performance/20261203/inventory.json --publications evaluation/private/performance/20261203/replay_publications.json --out evaluation/private/performance/20261203/replay_serial.json --serial-baseline

# Default maintenance invocation is preview-only; --apply is destructive and
# requires its own explicit authorized scope and a successful backup:
# Retired one-time reset tool; no longer part of the evaluation workflow.
```

`extract_profile_sample` restores scientific tables into a uniquely named local
temporary database, exports a sample and drops that temporary database. It never
restores into the application database. `replay_sync_performance` writes only to
its uniquely named disposable schema. Keep the private snapshots out of Git.

## Deployment and remaining work

Restart the worker to load the optimization. Stage logs must be retained to
answer future historical timing questions; the local runbook provides a command
that saves only `sync_stage`/`nlp_llm_batch` lines into an ignored private log.

An unchanged quarterly profile still skips NLP; initial reconstruction and new
or modified abstracts are the expensive cases. The first full rebuild after this
explicit cleanup must fetch publications again and continue bounded jobs until
pending abstracts are exhausted. One capped success is not a complete initial
corpus rebuild.

Windows solo serializes different staff jobs. A Linux/Docker worker deployment
and measured process count are the normal next step; each process adds model
memory and CPU threads. This task did not guess worker counts, introduce a new
queue/cache, or establish capacity for a large audience. The remaining dominant
cost is remote reasoning and response generation. Provider/mode selection and
quality comparison should precede an all-staff throughput test.

FYP report source is unavailable. Update UC-8/12 performance implementation,
bounded asynchronous normalization, experimental conditions/model parameters,
local-vs-production worker deployment, results/limitations and test-data reset
provenance when the report is available. These are measured engineering timings,
not semantic NLP accuracy or completed participant UAT evidence.
