# SYNC-01 focused verification — 2026-11-14

## Defect and implemented correction

The service previously persisted FAILED before Celery scheduled another
attempt. That prematurely released the one-active-job constraint and the UI
guard, permitting a new manual job while the old task still intended to retry.
The old runner also allowed any failed job to start again on redelivery.

Retryable external failures now roll back pipeline changes and persist QUEUED
on the same job while the existing two retries wait 30/60 seconds. Connectivity
errors and HTTP 408/429/5xx are retryable; other HTTP errors are terminal.
Exhaustion and retry-publication failure persist FAILED. Terminal jobs are
skipped on redelivery. A SELECT FOR UPDATE claim serializes the initial read
and RUNNING commit; it does not hold a lock throughout external processing.
No database migration, new queue, status value or frontend contract was added.

Implementation references:
[Celery retry semantics](https://docs.celeryq.dev/en/stable/userguide/tasks.html#retrying),
[SQLAlchemy row locking](https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.GenerativeSelect.with_for_update).

## Observed verification

Commands run from `backend/` using the existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_sync_retry.py tests/test_sync_queue.py -q
.\.venv\Scripts\python.exe -m evaluation.scripts.check_sync_concurrency --run-local
```

- 18 tests passed in 9.34 seconds. Coverage includes backoff state, exhausted
  retries, permanent HTTP failures, terminal/recent-running duplicate delivery,
  successful retry, retry-publication failure and initial broker-publication
  failure. Unit tests use controlled service/session substitutes, not Redis.
- Real local PostgreSQL: five same-user submissions were forced past the
  precheck together; one queued and four conflicted. Five distinct users each
  queued one job. Six jobs were persisted in the isolated synthetic test schema;
  the script cleaned up that schema on exit. No Celery work was published.
- No frontend build or Alembic check: neither frontend/API schemas nor database
  models changed. No full test suite was run.

## Remaining evidence and boundaries

SYNC-01 remains partial. The database submission experiment does not test
concurrent worker claims, Redis delivery, worker termination or external APIs.
The RUNNING-age heuristic remains unchanged: delivery within an hour returns
without work, and older RUNNING jobs may restart. This does not establish safe
recovery for a crashed worker or prevent overlap with a legitimately long job.
The crash window between a QUEUED commit and broker publication also remains.
These require a separately tested recovery policy; this change is not a claim
of exactly-once execution or complete failure recovery.

First/repeat-sync timings, unchanged-profile behavior and cross-user worker
results remain outstanding. No parameter tuning or performance claim is made.
Update the absent FYP report's UC-8/12 exception flows, Concurrency,
Operational Recovery and Evaluation/Limitations sections when restored.
