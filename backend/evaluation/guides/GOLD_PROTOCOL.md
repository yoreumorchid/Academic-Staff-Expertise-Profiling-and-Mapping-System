# Publication evaluation protocol — draft v0.2

2026-11-14, NLP-01. Metric implementation v2 is ready for development use;
independent annotation, instruction piloting and the final test freeze remain
pending. Do not mark NLP-01 complete or call the existing labels an independent
gold standard. No new model outputs or human judgements were generated here.

2026-12-13 scope note: this remains a draft annotation protocol. Its emphasis on
specific paper topics must be reconciled with the runtime prompt's CV-style
research fields and umbrella labels before independent scoring. The current
engineering model selection does not treat these existing labels, or AI review,
as independent accuracy evidence. See the [current workflow](../NLP_PERFORMANCE_WORKFLOW.md).

2026-12-13 development scoring update: the existing 27-paper, 141-label
`datasets/gold_tags.jsonl` reference was frozen before the new predictions.
Nine configurations each generated three rounds. Canonical exact and one-to-one
semantic precision/recall/F1 are now computed, with failed papers scored empty.
This is agreement with existing development labels of unverified annotator
provenance, not independent human accuracy or a held-out test. Labels were not
rewritten after viewing predictions. Timing now uses a separate 30-paper,
single-author ORCID/OpenAlex workload after the user reduced the scope; earlier
100-paper timings remain historical evidence. Results and limitations are in
[LLM_EVALUATION.md](../../../docs/LLM_EVALUATION.md).

## Units and separation

| Question | Unit / reference | Outcome |
|---|---|---|
| Does extraction identify a paper's topics? | Unique DOI with abstract; independent paper-level labels | Exact and exploratory semantic P/R/F1 |
| Does a profile represent a person? | Staff member; independent self-description plus their judgement of frozen tags | Accuracy and acceptance under STAFF_REVIEW_PROTOCOL.md |
| Does matching retrieve suitable staff? | Specification; independently judged staff relevance | Ranking evaluation under MAP-01 |

Do not reuse one unit's labels to score another. Author keywords and AI labels
are auxiliary evidence, not two independent human annotators. The seven-person
review materials are not a held-out publication test set: predictions have
already been inspected during development.

## Sampling and annotation proposal

Use fresh external abstracts with source URL/ID, retrieval date, normalized DOI
and attribution checks. Deduplicate by DOI before sampling; keep duplicate
records and near-identical abstracts in the same split. Reject missing text and
document exclusion reasons. Do not silently sample only successful generations.

Proposed small study: 12 development and 24 held-out test publications spanning
the four sampled FCSIT departments, with fixed seed 42 and recorded membership.
These are recruitment targets, not collected counts. Shared-author works must
not be assigned to different splits solely by department; record overlap and
avoid claiming unseen-author generalization. If topic definitions or thresholds
were tuned after viewing a paper's prediction, that paper is development data.
No training split is needed because this study does not train a model.

Pilot six development abstracts with two domain-informed human annotators.
Annotators first see the abstract and title without generated labels, staff
profile tags or another annotator's answer. Record 3–8 specific research topics
supported by the abstract, evidence spans, uncertainty and exclusions. This
range is guidance, not a forced label count. Agree granularity using development
examples: distinguish a paper topic such as image segmentation from a broad
staff expertise label such as computer vision. A normalization output broader
than the paper reference is an error/granularity mismatch to inspect, not an
automatic synonym. Revise instructions only before test annotation starts.

Record annotator IDs/roles, independent answers and timestamps, then adjudicate
disagreements without erasing originals. Agreement on unrestricted label lists
is not ordinary Cohen's kappa: report pre-adjudication matched-set agreement and
disagreement examples. Kappa requires a separately defined common item/label
universe; do not construct negatives after seeing model output.

## Metric version 2

`eval_nlp.py` now uses the following rules:

- Canonicalize using the existing `_common.canonicalise` rule (lowercase,
  punctuation/whitespace normalization and its legacy trailing-s removal).
  Drop empty strings and deduplicate within each paper. Record this rule because
  it is a heuristic, not linguistic lemmatization. Exact score means equality
  after this transformation, not byte-for-byte equality.
- Exact TP is set intersection. Semantic edges use the configured
  sentence-transformer cosine at an inclusive threshold; exact canonical pairs
  have similarity 1. Maximum-cardinality bipartite matching allows each
  prediction/reference to count once. It does not permit several generated
  synonyms to earn several TPs against one reference.
- `TP = matched pairs`, `FP = unique predictions - TP`,
  `FN = unique references - TP`. A zero precision/recall denominator scores zero.
  No scored documents yields unavailable metrics. The CLI currently excludes
  rows without abstracts or gold labels; report these exclusions, and do not
  treat an unannotated blank as an adjudicated negative document.
- Document-macro P, R and F1 are each the arithmetic mean of their per-document
  values. Pooled-micro metrics use summed TP/FP/FN. This is a document average,
  not a macro average over topic classes. Aggregation follows the distinction in
  [scikit-learn's metric definitions](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.precision_recall_fscore_support.html).
- LLM normalization failure is recorded by exception class, with empty output
  scored against the reference. It no longer silently receives extraction-only
  predictions. Report failure counts alongside end-to-end metrics; conditional
  success-only analysis must be labelled separately.
- `k` limits raw extraction only; normalization output is uncapped. Do not call
  both outputs Precision@K. JSON retains per-paper metrics and pooled counts.

The inherited 0.70 threshold is **development-only**. Use human-labelled
equivalent/non-equivalent term pairs from development data to select a threshold
and audit broader/narrower-topic false matches. Freeze that threshold, embedding
model and revision before opening test results. Semantic F1 remains an auxiliary
metric dependent on another model; exact F1 and human error analysis remain
necessary. Do not adjust thresholds until a desired result appears.

The v2 extractor report records the configured embedding model rather than
incorrectly calling it SciBERT. Historical reports remain unchanged and are not
directly comparable. `eval_llm.py` uses one-to-one v2 matching, includes failures,
and now calls production publication-evidence normalization (one paper per
request). The private workload comparison tool uses actual production batch
packing. Neither tool supplies independent human ground truth.

For normalized expertise evaluation, annotate supported academic research areas
and justified umbrella fields separately from raw keyword/topic extraction.
Do not score narrow raw keywords against broad expertise labels as if they were
the same target. The 2026-12-03 optimization packet targets normalized expertise,
contains abstracts without generated labels, imposes no forced label count, and
requires explicit completion and annotator identity before scoring. Existing
backup-derived performance samples are development data, not an untouched test
set. A fresh, independently annotated held-out set remains required.

## Final freeze and reporting gate

Before a final run, retain a manifest with dataset hash/version, split membership,
source dates, annotation/adjudication version, prompt text/hash, service revision,
model/provider aliases and available immutable revisions, selection caps,
threshold, random seed, package versions and run date. Record all attempted
papers and failures. Keep private identity/source artifacts outside Git.

Report per-paper values and sample sizes, document-macro and pooled-micro values,
and paired pipeline differences on identical inputs. Bootstrap uncertainty must
resample papers (or shared-author groups when applicable), not individual tags
as independent observations. Small purposive samples cannot establish faculty-
wide performance. Do not claim acceptance thresholds were stakeholder-approved
or label a result PASS solely because it crosses an old hard-coded target.

Report handoff: Dataset / Annotation / Evaluation Methodology / Ablation /
Threats to Validity. Report source is unavailable; preserve this note for later
integration. Human feedback and final evaluation remain outstanding.
