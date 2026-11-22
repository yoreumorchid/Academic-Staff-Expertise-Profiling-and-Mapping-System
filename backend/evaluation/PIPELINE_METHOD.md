# Runtime methodology (METHOD-01)

Code inspection and instrumented staff pilot, 2026-11-14. This describes the
implementation, not validated accuracy. The report source is unavailable; use
this document for Methodology / NLP / Implementation and limitations.

```mermaid
flowchart LR
  O[ORCID identity] --> A[OpenAlex author works]
  A --> D[DOI normalization and deduplication]
  D --> P[Persist publication metadata]
  D --> S[Newest available new abstracts: cap 30]
  S --> C[SciBERT candidate ranking]
  C --> M[Staff phrase merge: cap 300]
  M --> L[LLM normalization: batches of 50]
  L --> T[Case-insensitive label union]
  T --> E[MiniLM label embeddings]
  E --> U[Tags and user links]
  P --> B[MiniLM abstract embeddings]
  U --> H[Human validate / remove / add]
```

## Inputs, selection and model roles

| Stage / implementation | Actual input and output | Parameters and limitations |
|---|---|---|
| `external_apis.py`, `harvest.py` retrieval | Stored ORCID resolves an OpenAlex author; cached author ID can be reused. Author works supply DOI, title, year and inverted abstract index. ORCID DOI retrieval is a fallback when author resolution yields no author. | First author match is used; multiple same-ORCID records are not merged. Current basic paging uses 100 works/page and defaults to a 1,000-work cap. Failures propagate; a later-page failure does not return a partial bibliography. |
| Harvest selection | Normalize/deduplicate DOI, reconstruct abstracts, exclude previously stored DOI, sort descending year (missing year zero). Persist eligible new publication metadata; select up to 30 available new abstracts for extraction. | Titles are metadata, not SciBERT/normalization inputs. No DOI means exclusion. Abstract availability, recent-paper cap and author attribution affect coverage. Ties retain source order. |
| `nlp_pipeline.py` | Lowercase regex tokens (`[A-Za-z][A-Za-z0-9\\-]{2,}`), stopword filtering, unique unigrams and bigrams. SciBERT embeds candidate phrases and abstract; returns up to 15 phrases per paper. | `allenai/scibert_scivocab_uncased`; attention-mask mean pooling and L2 normalization. Abstract is first limited to 2,000 characters; tokenizer limit is **64 tokens for both abstract and phrases**. Candidate generation uses the full text. Batch size 32. Filtering can form bigrams across removed stopwords. |
| Candidate scoring | Rank by cosine(abstract, phrase) + `0.05 * min(frequency, 5)`; suppress phrases contained in an already selected phrase. | Returned scores are raw cosine, not the frequency-adjusted ranking score. This is embedding similarity, not attention-weight saliency or a trained keyword classifier. |
| Staff phrase aggregation | Merge repeated phrases across selected papers using maximum returned cosine; sort and retain 300. | A frequent collaborative topic is not proof of the person's individual expertise. No author-contribution weighting exists. |
| `llm_normalize.py` | Sequential 50-phrase batches request broad CV-style domains, parent/domain, source phrases and confidence. Each batch gets a sliding slice of up to ten abstracts starting at batch index times five, falling back to first ten. | Helper limits input to 80 phrases and 4,000 context characters. Structured JSON validation plus array fallback; malformed output raises an external-service error. Temperature defaults to 0.1. Union deduplicates case-insensitive exact labels; no semantic merge. Per-prompt 5–10 label guidance is not a profile-wide cap. |
| `embeddings.py` | MiniLM embeds full abstract strings and final tag labels separately from SciBERT extraction. | Config default `sentence-transformers/all-MiniLM-L6-v2`, normalized 384-dimensional vectors, batch size 32. Effective text truncation follows the loaded sentence-transformer model. Record loaded revision/configuration per experiment; do not assume provider/model aliases identify immutable weights. |
| Persistence / review | Global canonical labels are looked up exactly; user links store confidence, source and validated flag. Existing user links are skipped. Human-added tags have confidence 1 and validated true; validating an AI tag changes source/validated, not its confidence. | LLM confidence is self-reported, not a calibrated probability. Source phrases are not persisted as publication-to-tag relations in production; the pilot retains them separately. |

## Alternate paths and failures

If no new publications exist and tags already exist, harvesting returns no-new
data. If tags are missing, recovery uses saved abstracts, capped at 30, and one
normalization call (therefore at most 80 phrases), with first-five-abstract
context. That recovery path does not enforce the same newest-first ordering as
fresh collection. UC-9 processes one supplemented abstract. These paths must
not be described as identical to fresh batched generation.

The worker records terminal external-service failures in the durable SyncJob.
However, per-paper extraction and per-batch normalization exceptions are caught
inside harvest and processing can continue. Job success alone therefore does
not establish complete NLP processing. The research collector records these
failures explicitly and excludes incomplete predictions from review packets.
Its follow-up run imposes a 180-second batch deadline; the application LLM
factory does not configure that deadline. External API retries and transport
timeouts are separate from a whole-job deadline.

## Downstream analytical boundaries

- Course/grant matching ranks deterministically: 0.7 direct similarity plus
  0.3 co-tag spreading activation. Direct score is the maximum tag cosine times
  `(0.5 + 0.5 * confidence)`, not a staff centroid. Spreading uses the staff/tag
  graph with decay 0.5; minimum returned score is 0.05. LLM explanations for top
  results do not determine rank.
- Internal benchmarking builds normalized weighted staff vectors, includes
  validated tags or confidence >= 0.7, weights validated tags at 1, and selects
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
SciBERT supplies similarity scores; if a phrase occurs in both papers, the staff
merge keeps its larger returned cosine. The LLM might normalize those phrases
to `Computer Vision`. That label is hypothetical: no measured score or model
output is asserted here. If returned in a valid response, its label is embedded
and linked to the staff member as unvalidated AI output. The researcher may
judge it correct but request narrower wording, or reject it because the papers
reflect a collaborator's contribution. Accuracy and acceptance are separate.

## Reproduction and research responsibility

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
