# UC-8/9/12 NLP update verification — 2026-12-02

## Result and scope

**56 focused automated cases passed**, across the commands below. No full
regression suite was run. Production backend code was unchanged between these
passing runs; later additions covered further scenarios without repeating
already-passing cases. Frontend TypeScript/production build and Alembic schema
comparison also passed.

The 30 API cases use real HTTP routing, PostgreSQL transactions and the actual
worker coroutine against synthetic users in disposable local schemas. The
opt-in Redis case additionally uses a real local broker, uniquely named queue
and a real Celery solo worker; both success and terminal failure were delivered
and observed through the job polling API. Authentication is replaced in these
API tests; the existing first-login tests run separately. Scholarly requests and
models are controlled substitutes, not live-provider quality measurements.

Browser interaction is **unverified**: computer-use inventory succeeded, but
its safety check stopped further input because it could not reliably determine
the active Windows browser URL. No product UI success is claimed from a build.
The isolated UI harness started and shut down cleanly, but no forms were exercised.

## Scenario results

All PASS rows below refer to executed automated behavior, including persisted
state, HTTP responses and model-call assertions. Display wording was verified
by source/type compilation, not by completed browser interaction.

| Scenario | Observed behavior | Evidence / result |
|---|---|---|
| Save several abstracts consecutively | Each save returns 200, `nlp_processed=false`; no queue publication or model call. One Update AI job handles all three. | `test_save_many_then_one_batch_and_repeat_sync_skips_completed` — PASS |
| Update AI, then ordinary Sync | The first job completes three abstracts; subsequent Sync returns `no_new_data`, with zero embedding/extraction/LLM calls. | Same test — PASS |
| Processing order | Saved abstracts are embedded in descending publication year. SQL uses UUID ascending for same-year ties. | Same test asserts year order; tie rule inspected in query |
| Same abstract / whitespace-only edit | Completion survives whitespace-only editing; next update makes no embedding call. | `test_same_input_and_title_changes_skip_but_changed_abstract_reprocesses_only_one` — PASS |
| Title-only change | Correcting the saved title does not invalidate NLP or cause another embedding call. | Same test — PASS |
| Frequent edits before processing | Two successive edits produce one computation using only the last saved version. | Same test — PASS |
| Only one changed abstract among completed papers | Ordinary Sync processes that abstract once and skips its completed neighbour, despite existing user tags. | Same test — PASS |
| New DOI with abstract | New metadata is saved; its available abstract enters NLP. | `test_sync_ingests_new_dois_but_processes_only_nonempty_abstracts` — PASS |
| New DOI without abstract | Metadata is saved; the absent abstract causes no model call. | Same test — PASS |
| No saved pending abstracts | NLP-only job returns `no_new_data`; no scholarly/model calls. | `test_no_pending_input_finishes_without_any_model_calls` — PASS |
| Missing abstracts alongside a valid saved abstract | Only the nonempty saved abstract is processed. | `test_zero_keywords_is_completed_and_missing_abstracts_never_enter_nlp` — PASS |
| Valid extraction returns no keywords | Abstract completes with zero tags; ordinary Sync does not repeat NLP. | Same test — PASS |
| Valid normalization returns no tags | Abstract completes with zero tags and is skipped next Sync. | `test_valid_empty_normalization_completes_and_is_not_repeated` — PASS |
| No new user tag on reprocessing | Completed neighbours and repeated labels do not prevent correct per-abstract completion. | Changed-abstract and capped-run tests — PASS |
| Corpus exceeds per-job cap | With a cap of two, the first job reports two processed/one pending; next job processes only the remaining one. | `test_cap_exposes_pending_then_only_remaining_rows_are_processed` — PASS |
| Abstract embedding fails | Terminal job is `failed`; saved text survives, no partial embedding/tag completion; ordinary Sync can recover. | Parameterized failure test, embedding case — PASS |
| Keyword extraction fails | Same persisted failure and recovery semantics; no silent skip. | Parameterized failure test, extraction case — PASS |
| LLM normalization fails | Same persisted failure and recovery semantics; no false success. | Parameterized failure test, normalization case — PASS |
| Tag embedding fails | No partial tag links/abstract completion; saved text survives and subsequent Sync recovers. | Parameterized failure test, tag-embedding case — PASS |
| Later LLM batch fails after an earlier batch succeeds | Job fails, processed count stays zero and abstract remains pending; no partial success returned. | `test_later_llm_batch_failure_rolls_back_earlier_batch` and deterministic batch tests — PASS |
| Incomplete tag embedding output | Empty/missing vectors raise an error rather than silently accepting zip truncation. | `test_incomplete_tag_embeddings_are_not_success` — PASS |
| Final result commit fails | Results/markers roll back and the durable job becomes `failed`, rather than remaining an apparent success. | `test_result_commit_failure_is_failed_instead_of_false_success` — PASS |
| Progress during uncommitted processing | Separate requests observe RUNNING with processing/extracting/normalizing/saving stages while publication completion remains false; terminal success appears only afterward. | `test_intermediate_progress_is_queryable_before_results_commit` — PASS |
| Retryable provider failure | Same job remains QUEUED and active during retry backoff; edits are rejected, then the same job succeeds. | `test_retry_backoff_remains_active_then_same_job_completes` — PASS |
| Retry budget / publication failure | Existing 30/60-second backoff, exhausted budget, permanent HTTP errors and retry-publication errors retain the correct queued/failed states. | `tests/test_sync_retry.py` — 17 PASS |
| Permanent provider error | HTTP 401 provider failure becomes terminal without retry; redelivery of that failed job does not execute NLP. | `test_permanent_provider_failure_is_terminal_without_retry` — PASS |
| Duplicate submission while queued | HTTP 409 includes the existing job ID; only one publication occurs. Both another Sync and abstract edits are blocked. | `test_queued_job_blocks_mutations_and_duplicate_submissions` — PASS |
| Edit / duplicate delivery while running | HTTP 409 for editing and another update; a duplicate delivery does not restart the job. | `test_running_job_also_blocks_edits_and_second_update` — PASS |
| Concurrent Update AI submissions | Four simultaneous requests yield one 202 and three 409 responses, all pointing at the same job. | `test_simultaneous_submissions_create_one_active_job` — PASS |
| Save races task submission | Either the new text commits before submission and is processed, or saving is rejected; no old-input/new-completion mismatch. | `test_simultaneous_save_and_submission_do_not_mark_old_input_as_new` — PASS |
| Same-user / different-user contention | Five same-user submissions yield one job/four conflicts; five different users get five jobs. | Isolated PostgreSQL concurrency script — PASS |
| Initial broker publication fails | HTTP 503; durable FAILED job and failed progress stage remain discoverable. Previously saved abstract is intact. | `test_broker_failure_is_503_and_failed_job_is_discoverable`, `test_sync_queue.py` — PASS |
| Real queue delivery | An actual isolated Redis queue and Celery worker produce one polled success, then a polled permanent NLP failure with pending saved input. | `test_real_redis_delivery_success_and_failure_are_observable` — PASS |
| Edit an OpenAlex-provided abstract | Save succeeds; subsequent normal Sync processes the manual correction, preserves it against the external payload, and records `source=manual`. | `test_edit_openalex_abstract_preserves_manual_version_on_sync` — PASS |
| Legacy row already has embedding and user tags | It remains unverified until one successful bounded update; later unchanged Sync skips it. Old tags are not treated as proof of per-paper success. | `test_legacy_embeddings_and_user_tags_do_not_prove_abstract_completion` — PASS |
| Saved abstracts without ORCID | NLP-only update succeeds without external fetching; ordinary harvesting retains its ORCID requirement. | `test_nlp_only_does_not_require_orcid_or_fetch_external_data` — PASS |
| PDF upload save path | Extracted text is saved pending without queueing or calling NLP. | `test_upload_saves_pending_without_running_nlp` — PASS (document extraction replaced) |
| Invalid/unsupported uploaded document | HTTP 422, no abstract saved and no job queued. | `test_invalid_upload_is_not_saved_or_queued` — 2 PASS (real extraction validation) |
| Insufficient / whitespace-only input | HTTP 422; no abstract or job is created. | Validation/ownership and whitespace tests — PASS |
| Other user's publication / job | Publication editing returns 404; job reading returns 403. | `test_input_validation_ownership_and_job_authorization` — PASS |
| First-login trigger compatibility | First login with ORCID still queues through the shared path; other branches do not create an unnecessary job. | `tests/test_first_login_sync.py` — 3 PASS |
| Per-paper UI state, save message, result modal and refresh | Code exposes Pending/Updated, separate save and compute actions, completion refresh, processed/deferred counts and failure messages; production build passes. | Browser interaction UNVERIFIED due to tool safety stop |

## Executed commands

From `backend/`, using `.venv\Scripts\python.exe`:

```powershell
python -m pytest tests/api/test_publication_nlp.py tests/test_harvest_nlp_failures.py tests/test_sync_retry.py tests/test_sync_queue.py -q -x
# 42 passed (19 API + 5 batch/vector failures + 17 retry + 1 queue)

$env:RUN_NLP_REDIS='1'
python -m pytest tests/api/test_publication_nlp.py -k 'no_pending_input or empty_normalization or running_job_also or permanent_provider or legacy_embeddings or does_not_require_orcid or invalid_upload or real_redis_delivery' -q -x
# 9 passed, 19 deselected

python -m pytest tests/api/test_publication_nlp.py -k 'intermediate_progress or whitespace_only_input' -q -x
# 2 passed, 28 deselected

python -m pytest tests/test_first_login_sync.py -q
# 3 passed

python -m evaluation.scripts.check_sync_concurrency --run-local
# Same user: 1 queued / 4 conflicts. Different users: 5 queued. Total: 6 jobs.

python -m alembic upgrade head
# Applied 91c7e4b2d5a0 -> f2a6c8d914e0 to the local development database.
python -m alembic check
# No new upgrade operations detected.
```

From `frontend/`: `npm run build` — passed after the final UI source edit.
The existing stale Browserslist data warning does not fail the build. Generated
tracked TypeScript build metadata was restored to its original bytes.

`tests/api/serve_nlp_ui.py --run-local` started the built frontend with synthetic
authentication and model substitutes, real isolated PostgreSQL and Redis. It
was stopped via its local test-only shutdown endpoint after computer-use was
blocked; its schema/queue cleanup completed. It is a reproducible manual
verification harness, not an additional passing browser test.

## Remaining limits and rollout

- Restart the API and Celery worker to load the changed code; workers do not
  automatically reload source. No existing user worker was terminated here.
- Legacy abstracts receive one bounded catch-up because historic per-paper
  success cannot be reconstructed reliably. There is no recurring full rebuild.
- Selected NLP results are atomic per job: an error in a later batch recomputes
  this bounded selection on retry. Previously completed jobs remain skipped.
- Tags remain additive at user level. Editing an abstract cannot automatically
  retract its historical tags without publication-to-tag provenance.
- Browser interactions, real SciBERT/embedding/LLM quality, and hard worker-kill
  recovery were not tested. Automated workflow/failure tests are not UAT or
  research accuracy evidence.
- FYP report source is unavailable. Update UC-8/9/12 flows, database fields,
  save/queue/polling sequence diagrams, incremental selection, concurrency,
  failure recovery, evaluation evidence and these limitations when restored.

The maintained behavior specification is [NLP_UPDATE_WORKFLOW.md](../../../../docs/NLP_UPDATE_WORKFLOW.md).
