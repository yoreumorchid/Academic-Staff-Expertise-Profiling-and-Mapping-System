# Publication/tag traceability verification — 2026-12-02

## Result

**103 focused backend cases and 6 actual React component rendering cases passed.**
This includes all 30 earlier publication/NLP request scenarios, 15 new evidence
request scenarios, strict LLM-output validation, review integrity, retry/queue
behavior, first-login compatibility, metric/prompt-mode checks and the existing
profile route surface. No full regression suite was run. Previously passing
cases were retained; only failed/new or outcome-unavailable selections were
executed again. One tool-runtime connection reset lost two terminal outputs;
the unresolved selections were recorded to JUnit XML on recovery.

PostgreSQL schema migration `0c6f38e2a941` was applied locally, and `alembic check`
reported no new upgrade operations. The final frontend production build passed.
No new runtime or testing dependency was installed.

Browser interaction is **unverified**: the computer-use browser inventory
returned `The browser access host is unavailable`. The six frontend checks render
the actual TSX component through ReactDOMServer; they verify output and safe text
handling, not mouse/keyboard interaction in a browser. No live SciBERT/LLM
accuracy comparison, latency benchmark or hard worker-kill test was performed.

## Implemented data flow

1. Retain up to 15 unique candidate phrases and paper ID per abstract.
2. Batch whole papers with a total budget of 50 phrases; retain each paper's
   own first 4,000 abstract characters. Do not use the old anonymous phrase pool.
3. Require exactly one result per paper. Validate phrase ownership and literal
   quoted excerpt membership, along with normal structured tag validation.
4. Reuse canonical labels without dropping per-paper evidence. Persist unique
   paper/tag records, normalized input SHA-256, excerpts, phrases, confidence,
   model/provider names, settings and pipeline version.
5. Replace evidence only for successfully processed papers, in the same commit
   as current-version completion and terminal job state. Preserve human review
   decisions and explicit per-user removals.
6. Expose the same owner-filtered records in publication tag chips and the
   Tag Refinement source disclosure. Old evidence remains visibly awaiting update
   until successful replacement.

Domain/parent-label instructions remain. These fields are optional model-produced
classification metadata, not a validated taxonomy. Provenance validation does
not establish semantic tag correctness or individual author contribution.

## Scenario matrix

Every PASS below represents executed assertions, not an inferred result from a
successful import/build. Browser interaction remains a separate limitation.

| Scenario | Expected and observed result | Evidence |
|---|---|---|
| One tag supported by several papers | One profile tag, all three source papers retained; each paper has the same corresponding tag. Metadata, fingerprint, hierarchy and literal excerpts persist. | `test_one_tag_retains_all_papers_in_both_views_and_metadata` — PASS |
| Unrelated papers in the same LLM batch | Real normalization validation plus controlled provider output assigns each tag only to its own paper. | `test_real_normalizer_never_attaches_a_batch_tag_to_unrelated_papers` — PASS |
| Repeated/case-varied label | One canonical association; both source phrases and both excerpts retained; maximum per-paper confidence used. | `test_case_variants_merge_without_losing_phrases_or_excerpts` — PASS |
| Edit one of several papers | Only that paper is embedded again; its old evidence becomes stale, then is replaced. Untouched paper evidence stays identical. | `test_edit_replaces_only_that_papers_sources_and_retires_unsupported_ai_tag` — PASS |
| Shared tag loses one supporting paper | Tag remains, with only the remaining supporting paper attached. | Same test — PASS |
| Unvalidated AI tag loses its last known support | User link retires after successful replacement; canonical definition is preserved. | Same test — PASS |
| Validated/custom tag loses its sources | Both human decisions remain; neither gets a fabricated source paper. | `test_validated_and_custom_tags_survive_loss_of_all_publication_support` — PASS |
| User removes an AI tag | Source extraction fact remains on the paper as excluded; a later AI update cannot recreate the dismissed profile link. | `test_removed_tag_is_not_reintroduced_and_explicit_custom_add_restores_it` — PASS |
| User explicitly restores a removed label | Dismissal clears; validated custom link returns with its real current sources. | Same test — PASS |
| Removing the last profile tag | HTTP 422; link, evidence and dismissal transaction roll back together. | `test_rejected_empty_refinement_rolls_back_dismissal_and_preserves_evidence` — PASS |
| Whitespace-only edit | Completion and current evidence remain; ordinary Sync makes no new embedding call. | `test_unchanged_and_whitespace_only_edits_preserve_current_evidence` — PASS |
| New paper supports an existing tag | Existing profile link is reused, new source added, previously completed paper not processed again. | `test_new_paper_supports_existing_tag_without_reprocessing_completed_papers` — PASS |
| Failure after evidence replacement | Job fails; prior stored evidence is restored by rollback and remains stale against the edited abstract. A new successful job replaces it. | `test_failed_replacement_keeps_previous_evidence_stale_until_success` — PASS |
| Legacy AI tag without source records | No paper is guessed/attached and the tag is not deleted without provenance. | `test_current_evidence_is_never_fabricated_for_legacy_tags` — PASS |
| Two users share a canonical tag | Each sees only their own papers/quotes. Staff cannot read another profile; administrator target-profile response also remains target-scoped. | `test_evidence_does_not_leak_across_users_sharing_a_canonical_tag` — PASS |
| Refinement races an active task | HTTP 409; sources/review decisions unchanged. | `test_no_sources_can_be_modified_by_refinement_while_a_job_is_active` — PASS |
| Cap reached | Only processed papers acquire evidence; deferred paper has no invented relation, and next batch adds its actual evidence. | `test_cap_produces_only_real_processed_sources_then_continues` — PASS |
| Previously completed old pipeline version | Appears pending for one evidence catch-up, then subsequent unchanged update skips NLP. Existing completion dates are not forged by migration. | `test_old_completed_abstract_needs_one_versioned_catchup_then_skips` — PASS |
| Invalid LLM paper identity | Missing, foreign or duplicate IDs fail the call rather than yielding partial success. | `test_publication_normalization.py` — PASS |
| Wrong source phrase / invented or other-paper quote | Evidence validation fails. Missing required fields, invalid confidence and invalid envelopes also fail. | Same file — PASS |
| Explicit empty tags | Valid computation; absent tags/envelope are not silently interpreted as empty. | Same file and earlier workflow tests — PASS |
| Provider HTTP failure | Permanent status remains non-retryable; transient statuses remain retryable for the existing worker. | Same file and retry tests — PASS |
| Repeated ordinary Sync / no abstracts / zero labels | Completed current-version papers are skipped, including zero-tag results; missing abstracts never enter NLP. | Existing 30 publication request cases — PASS |
| Frequent editing before Update AI | Only last committed input is processed. Same text/title changes cause no NLP invalidation. | Same 30 cases — PASS |
| Queued/running/retry-backoff edits and duplicates | HTTP 409, one job per user, stable input; duplicate running/terminal delivery does not restart work. | Same 30 cases and retry tests — PASS |
| Embedding/extraction/normalization/tag-embedding/late-batch/commit failure | Durable failure or bounded retry, saved text survives, no false completion; subsequent Sync can recover. | Same 30 cases and deterministic failure tests — PASS |
| Intermediate task progress | Requests see the actual stage while completion remains false until the final commit. | Same 30 cases — PASS |
| Real Redis/Celery delivery | Real isolated queue and solo worker produce a polled success followed by a polled permanent failure. | `test_real_redis_delivery_success_and_failure_are_observable` — PASS |
| Uploaded/manual abstracts and authorization | Save only, no implicit NLP; invalid inputs fail; OpenAlex corrections remain manual; ownership is enforced. | Existing 30 cases — PASS |
| Old/new accuracy evaluation modes | Current mode calls evidence-preserving normalization and records evidence; legacy mode uses the old single-paper prompt. Metric version 2 and publication-level counting remain. | `test_tag_evaluation_metrics.py` — PASS |
| Source disclosure rendering | Three source papers, literal excerpts, correct anchor links and initially folded disclosure. | React rendering tests — PASS |
| Stale/excluded/legacy rendering | Stale states visible, excluded chips have no nonexistent profile link, empty sources create no fabricated card. | Same rendering tests — PASS |
| Many tags / untrusted text | Extra tags are folded; titles and quotes are HTML-escaped. | Same rendering tests — PASS |

## Verification commands and counts

Run backend commands with its existing `.venv\Scripts\python.exe`. API test
fixtures create/drop only uniquely named local PostgreSQL schemas. The Redis
check publishes only to its own unique queue and removes that queue afterward.

| Selection | Cases passed |
|---|---:|
| `tests/api/test_publication_nlp.py` (split targeted runs; `RUN_NLP_REDIS=1` for real delivery) | 30 |
| `tests/api/test_tag_evidence.py` (initial 11 and focused follow-up 4) | 15 |
| `tests/test_publication_normalization.py` | 18 |
| `tests/test_harvest_nlp_failures.py` | 5 |
| `tests/test_expertise_refine_transaction.py` | 2 |
| `tests/test_tag_evaluation_metrics.py` (9 plus 2 new mode cases) | 11 |
| `tests/test_sync_retry.py` | 17 |
| `tests/test_sync_queue.py` | 1 |
| `tests/test_first_login_sync.py` | 3 |
| `tests/test_architecture_cleanup.py -k profile_and_mapping_route_contracts` | 1 |
| **Backend total** | **103** |
| `node --test tests/tag-evidence.test.cjs` from frontend | **6** |

The source-isolation fixture initially used a reserved `.invalid` email that
the staff profile response correctly rejected. Its synthetic address was changed
to the reserved example domain `example.com`; the failed/unrun selection then
passed. This was test data, not a bypass of production validation.

```powershell
# Reproduce the relevant API set in a single fresh run:
$env:RUN_NLP_REDIS='1'
python -m pytest tests/api/test_publication_nlp.py tests/api/test_tag_evidence.py -q

# Deterministic evidence/provider checks:
python -m pytest tests/test_publication_normalization.py -q

# Apply/check the matching schema:
python -m alembic upgrade head
python -m alembic check

# From frontend:
node --test tests/tag-evidence.test.cjs
npm run build
```

These combined commands are reproduction instructions, not a claim that all
passing selections were rerun as one redundant suite. Recoverable JUnit records
from the interrupted verification were written under ignored `.pytest_cache/`.
The build emitted the existing non-failing stale Browserslist data warning.

## Accuracy and rollout boundaries

- This change establishes auditable paper/tag associations and update semantics;
  it does not prove increased precision, recall or F1. Per-paper gold-label
  correctness, source assignment correctness and user acceptance are different
  evaluations. No LLM-generated benchmark truth was introduced.
- `eval_nlp --normalization-mode publication` is now the default;
  `--normalization-mode legacy` supports later controlled comparison with the
  earlier single-paper prompt, not a reproduction of the entire old pooled
  production corpus. Keep dataset, model/provider, temperature, top-K and metric
  version fixed. Historical pooled collector/provider scores remain historical.
- More faithful per-paper context can change token use/call counts; no speed or
  cost improvement is claimed without measurement. Unchanged completed papers
  still make zero NLP calls.
- Old evidence is a captured excerpt plus normalized fingerprint, not a full
  abstract revision archive. Whitespace-only edits retain the captured quote.
  Names/settings do not establish immutable model weight/provider revisions.
- Restart API and Celery worker after applying the migration. Existing user
  workers were not forcibly stopped. The one-time version catch-up is bounded
  by the configured per-job cap and does not become a recurring full rebuild.
- Browser clicks, real model quality and hard worker-kill recovery remain
  unverified; passing this engineering check is not completed participant UAT.
- The FYP report source is unavailable. Update UC-8/9/11/12 flows, NLP methodology,
  evidence/dismissal/version database design, sequence/component diagrams,
  research evaluation protocol, human review rules and these limitations when
  the report source is restored.

See the maintained [workflow and business rules](../../../../docs/NLP_UPDATE_WORKFLOW.md).
