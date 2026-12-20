# Staff review preparation — 2026-12-14

Status: combined v0.2 instrument and tooling prepared; recruitment, wording pilot,
staff judgements and acceptance results pending. This is preparation evidence,
not a completed UAT or an NLP accuracy result.

Live generation completed: all eight profiles succeeded using 221 selected
abstracts, producing 366 complete canonical tags and a frozen 96-tag reviewed
subset (12 per person). Every generated evidence excerpt was checked against
its corresponding input abstract. The default-thread attempt was interrupted
before the first provider call; retained separately. Completed generation used
OMP_NUM_THREADS=1 and MKL_NUM_THREADS=1; it is not a performance comparison.

| Anonymous ID | Complete tags | Reviewed tags |
|---|---:|---:|
| P01 | 39 | 12 |
| P02 | 28 | 12 |
| P03 | 62 | 12 |
| P04 | 54 | 12 |
| P05 | 24 | 12 |
| P06 | 54 | 12 |
| P07 | 46 | 12 |
| P08 | 59 | 12 |

Private artifacts: `evaluation/private/2026-12-14/packets/`, individual
`send_to_each/Pxx_review.zip` files, and `FCSIT_staff_review_20261214_v02.zip`.
Researcher instructions, sample summary, recruitment/improvement logs, blank TXT
transcription JSON templates and an explicitly empty pre-collection summary are
included alongside the immutable source runs. Source snapshot for the generator
at run time is retained; subsequent packaging-only fixes open DOI links in a new
tab. No generated choices were prefilled and no human replies were fabricated.

| Department | Prepared candidates | Selected abstracts |
|---|---:|---:|
| Artificial Intelligence | 2 | 60 |
| Software Engineering | 2 | 41 |
| Computer System & Technology | 2 | 60 |
| Information System | 2 | 60 |
| Total | 8 | 221 |

Seven November candidates retained. One Information System candidate added after
official UMExpert verification. Official pages were re-fetched privately for all
eight. Seven use saved November inputs, while the new person uses newly collected
OpenAlex inputs. These are purposively selected candidates, not confirmed respondents.

New predictions use the current application publication-level candidate extraction
and evidence-validated Gemini 3.8 Flash low normalization. The November DeepSeek
materials and their legacy pooled pipeline remain historical baselines. Changing
both model and pipeline prevents a controlled provider comparison.

One combined form replaces the two-contact A/B process. Maximum 12 tags per
person are selected by distinct supporting-paper count, alphabetical ties;
the complete set remains available as reference. All choices start blank.
Teachers choose Keep/Edit/Remove/Unsure, optionally give an issue reason, and
answer three 1–5 items plus missing expertise/publication issues. Evidence is
collapsed. Self-description in the same form is not independent gold truth.

Generated materials and original replies stay in ignored private storage.
HTML downloads answers as JSON locally; TXT is an alternative. No application
records are read/written and no invitations are sent by this workflow.

Verified: `python -m pytest tests/test_staff_review_v2.py -q` — 8 passed.
Coverage includes paper evidence aggregation, review subset preservation, blank
choices, consent exclusion, action denominators, packet mismatch/duplicates and
provider failure blocking sendable forms. Generated download JavaScript also
passed a Node VM serialization check using a mock DOM. Real browser/mobile
interaction remains unverified because the browser access host was unavailable.
No frontend application source, public API schema or database schema changed;
no frontend build or Alembic check was needed.

Analysis outputs after collection: per-staff action counts/rates, pooled counts
with denominators, three rating distributions/medians, issue categories and
redacted improvement examples. Keep rate is acceptance for the reviewed subset,
not accuracy. No human responses means quality results remain unmeasured.

See [protocol and private response contract](../guides/STAFF_REVIEW_V2.md) for
reproduction commands and the report handoff (existing 3.3/3.3.1, 3.5, 3.6.3;
proposed new 3.3.4 Staff Expertise Profile Acceptance Review). DOCX not rewritten.
