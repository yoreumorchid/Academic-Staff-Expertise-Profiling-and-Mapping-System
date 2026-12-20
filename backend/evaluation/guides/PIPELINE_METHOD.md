# Runtime methodology (METHOD-01)

Runtime selection/failure behavior updated 2026-12-02; model descriptions and instrumented staff pilot date remain 2026-11-14. This describes the
implementation, not validated accuracy. The report source is unavailable; use
this document for Methodology / NLP / Implementation and limitations.

2026-12-13 opt-in controls: the default concurrency remains 2, with a validated
configuration range 1–12. Publication NLP can select native JSON output,
provider-specific Thinking and the indexed evidence protocol. The latter returns
candidate/snippet IDs and reconstructs literal quotes locally; invalid IDs still
fail. Opt-in processing signatures include provider/model, prompt rules and
output settings; execution-only concurrency/loading changes do not invalidate
completed work. Local-only model loading resolves cached physical snapshots for
SciBERT/MiniLM. Defaults are not automatically deployed by an experiment.
See the [current performance workflow](../NLP_PERFORMANCE_WORKFLOW.md).

```mermaid
flowchart LR
  O[ORCID identity] --> A[OpenAlex author works]
  A --> D[DOI normalization and deduplication]
  D --> P[Persist publication metadata]
  D --> S[Newest pending nonempty abstracts: cap 30]
  S --> C[SciBERT candidate ranking]
  C --> M[Keep per-paper candidates and IDs]
  M --> L[Whole-paper batches: 50 candidate budget]
  L --> V[Validate IDs, own phrases and literal quotes]
  V --> T[Canonical label union preserving all sources]
  T --> E[MiniLM label embeddings]
  E --> U[Tags, user links and publication evidence]
  S --> B[MiniLM abstract embeddings]
  U --> H[Human validate / remove / add]
```

## Inputs, selection and model roles

| Stage / implementation | Actual input and output | Parameters and limitations |
|---|---|---|
| `external_apis.py`, `harvest.py` retrieval | Stored ORCID resolves an OpenAlex author; cached author ID can be reused. Author works supply DOI, title, year and inverted abstract index. ORCID DOI retrieval is a fallback when author resolution yields no author. | First author match is used; multiple same-ORCID records are not merged. Current basic paging uses 100 works/page and defaults to a 1,000-work cap. Failures propagate; a later-page failure does not return a partial bibliography. |
| Harvest selection | Normalize/deduplicate DOI, reconstruct abstracts, exclude previously stored DOI, sort descending year (missing year zero). Persist eligible new publication metadata; select up to 30 pending saved nonempty abstracts for embedding and extraction, including changed, previously failed or deferred abstracts. | Titles are metadata, not SciBERT/normalization inputs. No DOI means exclusion. Abstract availability, recent-paper cap and author attribution affect coverage. Ties use publication UUID ascending; unknown years are last. Completion is recorded per current abstract after all required stages succeed. |
| `nlp_pipeline.py` | Lowercase regex tokens (`[A-Za-z][A-Za-z0-9\\-]{2,}`), stopword filtering, unique unigrams and bigrams. SciBERT embeds candidate phrases and abstract; returns up to 15 phrases per paper. | `allenai/scibert_scivocab_uncased`; attention-mask mean pooling and L2 normalization. Abstract is first limited to 2,000 characters; tokenizer limit is **64 tokens for both abstract and phrases**. Candidate generation uses the full text. Batch size 32. Filtering can form bigrams across removed stopwords. |
| Candidate scoring | Rank by cosine(abstract, phrase) + `0.05 * min(frequency, 5)`; suppress phrases contained in an already selected phrase. | Returned scores are raw cosine, not the frequency-adjusted ranking score. This is embedding similarity, not attention-weight saliency or a trained keyword classifier. |
| Publication identity | Keep up to 15 unique candidates and the original publication ID for each abstract. No anonymous cross-paper phrase merge. | A frequent collaborative topic is not proof of individual contribution. No author-contribution weighting exists. |
| `llm_normalize.py` | Production uses `normalize_publication_batch`: whole-paper inputs with at most 50 candidates per call; each abstract context is capped at 4,000 characters. Require exact paper-ID coverage, per-paper source phrases and literal quoted evidence. | 180-second call deadline; malformed/foreign/missing evidence fails the job. Domain/parent/CV-style instructions are retained. Labels merge case-insensitively without discarding evidence. Empty explicit tag lists are valid. Legacy pooled helpers remain for historical collector reproduction only. |
| `embeddings.py` | MiniLM embeds full abstract strings and final tag labels separately from SciBERT extraction. | Config default `sentence-transformers/all-MiniLM-L6-v2`, normalized 384-dimensional vectors, batch size 32. Effective text truncation follows the loaded sentence-transformer model. Record loaded revision/configuration per experiment; do not assume provider/model aliases identify immutable weights. |
| Persistence / review | Store user links and unique paper/tag evidence with normalized abstract fingerprints, original excerpts, phrases, provider/model/version metadata. Editing a paper replaces only its evidence after successful recomputation. | Human-added/validated tags are protected. Unsupported previously evidenced unvalidated AI links are retired; user dismissals prevent silent reintroduction. Legacy tags without evidence are preserved without fabricated sources. |

## Alternate paths and failures

2026-12-03 execution optimization: abstract vectors use one ordered `embed_texts`
call and whole-paper LLM batches run in waves of at most two
(`NLP_LLM_CONCURRENCY`; 1 restores serial). Candidate selection, prompts, models,
paper identities and strict evidence validation are unchanged. A failed wave
finishes its in-flight calls, starts no later wave and commits no partial result.
Concurrency is recorded in processing metadata; stage/token counts are logged
without adding abstract text. See the
[read-only replay and timing evidence](../reports/history/nlp_performance_20261203.md).
No claim of faster model reasoning or improved accuracy follows from overlap.

No new DOI and no pending abstract returns no-new-data without embedding,
SciBERT or LLM calls. A completed abstract with zero resulting tags is still
complete. Existing user-level tags are no longer a proxy for paper completion.
UC-9 saves abstracts first; the user starts Update AI for pending saved abstracts.
It reuses the same batched NLP and job path without scholarly fetching. Ordinary
Sync can also process pending abstracts and skips those already completed.
Title is not an NLP input; title-only and whitespace-only changes do not trigger
recomputation. Detailed scenarios are in `docs/NLP_UPDATE_WORKFLOW.md`.

Extraction and normalization failures now propagate to the worker; no abstract
or failed LLM batch is silently skipped. Results, completion timestamps and
terminal job state commit atomically. A failed attempt rolls back the selected
batch's NLP results and leaves previously saved user input pending. Retryable
provider failures use the existing bounded Celery retry; exhaustion/permanent
errors become FAILED. Capped successes explicitly report remaining pending rows.
Malformed output and invalid publication evidence now have privacy-safe failure
categories (JSON, schema, IDs, phrases, excerpts). These validation failures are
terminal and do not trigger the transient-provider automatic retry budget.
A missing current evidence-pipeline version triggers a bounded one-time catch-up,
including old completed abstracts. Old evidence stays visibly stale after an edit
or failed attempt, until a successful replacement. New evidence is available in
both publication and refinement views; manual review decisions remain protected.

The historical research collector records incomplete predictions explicitly and
excludes them from review packets; its old outputs are not retroactively repaired.
Its follow-up run imposes a 180-second batch deadline; the application LLM
factory does not configure that deadline. External API retries and transport
timeouts are separate from a whole-job deadline.

## Downstream analytical boundaries

- Course/grant matching ranks deterministically: 0.7 direct similarity plus
  0.3 co-tag spreading activation. Direct score is the maximum tag cosine, not a staff centroid. Spreading uses the staff/tag
  graph with decay 0.5; minimum returned score is 0.05. LLM explanations for top
  results do not determine rank.
- Internal benchmarking builds normalized equal-weight mean staff vectors, includes
  all retained tags with valid embeddings, gives each tag equal weight, and selects
  K-means cluster count using cosine silhouette (seed 42, ten initializations).
  These clusters are not independently annotated expertise ground truth.
- Global benchmarking uses external OpenAlex topic evidence. Gap priority is
  relative semantic distance, not a prediction of future trends or staffing need.
  Peer curriculum overview is descriptive and uses neither embeddings nor LLM
  interpretation. Optional Gap explanations cannot change deterministic scores.

## Synthetic walkthrough (illustration, not a model run)

Suppose two new DOI-bearing papers contain abstracts about image classification
and convolutional networks. Both pass DOI deduplication and fit within the cap.
Token filtering can yield `image`, `classification`, and `image classification`.
SciBERT supplies similarity scores; even if a phrase occurs in both papers,
per-paper inputs retain separate candidate lists. The LLM might normalize those phrases
to `Computer Vision`. That label is hypothetical: no measured score or model
output is asserted here. If returned in a valid response, its label is embedded
and linked to the staff member as unvalidated AI output. The researcher may
judge it correct but request narrower wording, or reject it because the papers
reflect a collaborator's contribution. Accuracy and acceptance are separate.

## Reproduction and research responsibility

The historical 2026-11-14 pilot used the old pooled helper and is not a run of
`publication-evidence-v1`. The current `eval_nlp` defaults to the new per-paper
normalization prompt; `--normalization-mode legacy` retains the old single-paper
prompt for controlled comparison on the same gold set and metric version 2.
No live accuracy comparison has been executed for the evidence-preserving change.

The fresh pilot records selected publications, exact prompts, outputs, package
versions, settings and service hashes in ignored run artifacts. Its configured
provider alias was `deepseek-flash`, temperature 0.1, with SciBERT revision
`24f92d32b1bfb0bcaf9ab193ff3ad01e87732fc1`. This differs from the configuration
file's default LLM alias `gpt-4o-mini`. No LLM seed or immutable provider revision
was available. Timing excludes queueing, initial imports, embedding persistence
and database writes; it is not end-to-end capacity evidence.

Runtime AI consists of embedding models and the normalization/explanation LLM.
AI-assisted programming is a separate development practice. This work includes
agent-assisted implementation and documentation; historical tool usage cannot
be reconstructed from current code. The student remains responsible for design
choices, inspecting changes, validating sources, interpreting tests, collecting
independent labels and defending limitations. Panel 1's ambiguous wording must
not be converted into a claim that every module uses runtime AI.

Related model papers and comparison rationale: [RELATED_WORK.md](RELATED_WORK.md).
Accuracy/acceptance instruments and denominators:
[STAFF_REVIEW_PROTOCOL.md](STAFF_REVIEW_PROTOCOL.md). Formal extraction metrics,
provider comparison and embedding comparison remain NLP-01/02/03 and EMBED-01;
this explanatory task does not close them.
