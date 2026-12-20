# Staff expertise review pilot

**Historical v0.1. New collection follows [combined v0.2](STAFF_REVIEW_V2.md):
eight candidates, two per department, one form, maximum 12-tag subset and the
current publication-evidence pipeline. Do not pool instrument versions.**

Protocol v0.1, 2026-11-14. Supports UAT-01, NLP-01 and METHOD-01; participant
feedback and formal test-set evaluation remain pending.

## Scope and recruitment

Recruit 5-8 academic staff whose official UMExpert pages explicitly identify
Universiti Malaya's Faculty of Computer Science and Information Technology.
Prefer substantial publication histories across different departments. This is
a purposive pilot, not a random or faculty-representative sample. Existing ORCID
identifiers may be reused after official-source verification; existing database
tags and publications must not be used as evaluation inputs.

The version-2 local package contains seven complete candidates from four
FCSIT departments. Original P01-P06 predictions are unchanged. P07 originally
failed on cursor page two; its separate successful follow-up retrieved all 233
works using basic paging. Preserve both runs and report timing separately.
Contact and respondent files live in ignored `evaluation/private/`, including
source URLs, the ORCID register, source snapshots and unedited predictions.
Do not commit identifiable responses. Do not infer a complete email address from
a shortened CV contact field. The researcher sends invitations individually and
CCs the supervisor after checking addresses. No invitations have been sent.

## Collection sequence

1. Send part A first: confirm identity and ORCID, obtain independent current
   expertise areas, and record permission to use anonymous feedback. Do not show
   predictions or UMExpert research areas before this response is returned.
2. Send part B: all frozen generated tags and their publication evidence. Obtain
   two separate judgements per tag: accuracy (correct, partly correct, incorrect,
   unsure) and desired action (keep, edit, remove, unsure). Ask for replacement
   wording, missing expertise and attribution/publication errors.
3. Collect separate 1-5 ratings for overall representation, usefulness, clarity,
   and willingness to use after correction; include N/A and an open improvement
   question. These are feedback items, not a validated psychometric scale.
4. Pilot wording with one participant. Record changes and instrument versions;
   do not silently pool differently worded instruments. Pilot data belong to
   development, not the final held-out NLP test set.
5. Management ranking/coverage evaluation and live UI task observation are
   separate UAT activities. A document review cannot establish UI intuitiveness.

Include a respondent's feedback in reported evaluation statistics only when
they agree to its anonymous use. Record declines and missing permission in
recruitment counts, without treating them as negative quality judgements.

## Fresh generation and provenance

From `backend/`, run:

```powershell
.\.venv\Scripts\python.exe -m evaluation.scripts.collect_staff_review --participants evaluation/private/2026-11-14/participants.json --out evaluation/private/2026-11-14/run
```

The file-only runner calls the existing extraction and normalization methods
with a session guard that rejects database access. It does not enqueue a sync,
create accounts, persist tags, or change application behavior. Research CLI work
does not introduce a second application job mechanism.

For this baseline, preserve current harvest behavior: resolve the first
OpenAlex author returned for the ORCID, fetch author works (existing 1,000-work
guard), retain DOI-bearing records, deduplicate DOI, order by year descending,
and process up to the configured 30 available abstracts. Source-order ties are
preserved. Keep all raw works, selected abstracts, per-paper candidates, prompts,
batch outputs, failures, model settings, package versions and source-code hashes.
Do not feed UMExpert research-area labels into extraction or normalization.

Actual text limits matter: candidate extraction uses regex unigrams/bigrams
after stopword removal; the document embedding receives the first 2,000
characters and the shared tokenizer truncates both abstracts and phrases to
64 tokens. Mean-pooled normalized vectors supply cosine scores, with a
`0.05 * min(frequency, 5)` ranking boost. Keep 15 phrases per abstract, merge up
to 300 candidates, and normalize in batches of 50. Batch context starts five
abstracts later per batch and includes up to ten abstracts, then the LLM helper
cuts that combined context to 4,000 characters. This is the current baseline,
not a claim that every complete abstract reaches the LLM or SciBERT encoder.

Independently save all author-lookup results. The initial lookup found multiple
same-ORCID author records for two candidates. The baseline's first-record rule
must be reported as a source-coverage limitation. Do not silently combine author
records or treat the first record as a complete bibliography. Ask staff to flag
misattributed or missing publications. A future author-resolution fix requires
its own focused change and comparison against the frozen baseline.

The seven official identity sources and exact ORCIDs are in the private package.
One official CV (Chan) omits ORCID; his public ORCID record supplies the ID and
matches the CV's Scopus and ResearcherID identifiers and UM affiliation. Other
CVs explicitly link the ORCID. Website research-area wording is reference
material, not independent gold labels.

Source-review discrepancies to retain for METHOD-01/DOC-01: UC-8 in
`use_cases.md` describes ORCID DOI retrieval first, whereas current code uses
OpenAlex author retrieval first and ORCID DOI retrieval as fallback. The NLP
module's introductory comment says attention-based extraction, but its actual
implementation ranks candidate phrase embeddings by cosine similarity to the
abstract embedding plus a frequency boost. The LLM prompt requests broad CV
domains while older evaluation prose describes intentionally fine-grained tags.
This pilot follows the code and preserves its output; it does not settle the
desired label granularity before staff feedback.

API references checked on 2026-11-14:

- [OpenAlex author fields](https://help.openalex.org/data/authors/)
- [OpenAlex ORCID filtering](https://help.openalex.org/api/filtering/)
- [OpenAlex API and CC0 data](https://help.openalex.org/api/)
- [OpenAlex paging and key requirements](https://help.openalex.org/api/paging/)

The original keyless cursor request failed on page two. A focused SYNC-01 fix
now uses supported basic paging with 100 results per page, preserving the
1,000-work default cap. Eight paging tests passed; the live P07 follow-up
retrieved 233 works. This resolves retrieval for the pilot, not worker recovery
or concurrency acceptance. See [follow-up evidence](../reports/history/staff_review_followup_20261114.md).

## Timing before optimization

First collect the unoptimized baseline together with predictions. Use monotonic
wall-clock timings for model loading, author/work fetching, each paper's SciBERT
extraction, each LLM batch, and each participant's total. Record serial execution,
CPU/device, package versions, prompt sizes and publication counts. Model loading
is recorded once separately; subsequent people share the loaded model.

The instrumented total includes model loading, metadata capture, file I/O and
orchestration. It excludes initial process/module imports, Celery queue wait, tag
embedding and database writes. It is not an end-to-end sync or
concurrency benchmark and does not close SYNC-01 or PERF-02. This pilot has one
observation per person; report observed durations and counts, not capacity or a
stable p95/SLA. Provider latency includes any retries internal to the client;
token usage/cost is not measured by this runner.

No LLM seed or immutable provider-model revision is configured. Retain the
configured model alias, temperature, dates, exact prompts and original outputs;
rerunning a prompt is not guaranteed to reproduce identical labels.

Only optimize a measured bottleneck after freezing predictions. Compare the
same saved inputs and configuration, report output differences and failures,
and keep the original run. Do not reduce the paper cap or skip normalization
and call the resulting different task a speed improvement.

## Analysis rules

Use staff as the primary reporting unit; also give pooled tag counts with their
denominators. Never prefill answers, treat nonresponse as approval, or classify
an unmatched tag as a discovery without reviewer confirmation.

- Accuracy judgement rate = correct / (correct + partly correct + incorrect).
  Report all four category counts, including unsure, plus unanswered and total
  generated tags. Partial correctness is not silently promoted to correct.
- Unchanged acceptance = keep / (keep + edit + remove). Report unsure and
  unanswered separately. Also report edit and remove rates. An accurate tag can
  still be unwanted; do not conflate the two axes.
- Report missing staff-declared expertise and suggested additions descriptively.
  Do not calculate recall/F1 from additions alone: the universe of valid expertise
  and the matching/adjudication protocol have not been frozen.
- Report 1-5 ratings as counts and median, with each item's valid n and N/A count.
- Preserve negative feedback, reasons, proposed fixes and unresolved feedback.
- If no valid judgements exist, report N/A, not zero or 100%.

Publication-level precision/recall/F1 requires separately annotated publications,
independent human labels, a frozen matching rule and held-out evaluation under
NLP-01. `eval_staff_tags.py` measures semantic coverage, not these human accuracy
or acceptance rates. Its legacy "discovery" terminology is not an evaluation
conclusion. AI labels and author keywords do not constitute two independent
human annotators for agreement claims.

## Supervisor and report handoff

This implements preparation requested at 22:59-25:01 and 35:07-39:20 in the
2026-10-20 meeting: small reviewer group, statistics, staff contact assistance
and supervisor CC. The user's seven-person request expands the suggested 3-5
target; it does not imply seven responses or five people per role.

The management contact transcribed as Pam Ramzani remains unverified. Skip
contacting that person until identity is confirmed. Defer ambiguous panel AI
wording, Peer alignment, provider comparisons and model changes to their named
README tasks. Do not infer new features from those comments.

Report source is unavailable. Revise Evaluation Design / Participants, Dataset
and Annotation, NLP Implementation, Performance Evaluation, and Threats to
Validity when restored. Add participant feedback/results only after collection.
