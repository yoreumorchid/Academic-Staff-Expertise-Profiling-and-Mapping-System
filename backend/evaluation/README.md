# Evaluation Suite

This directory contains reproducible evaluation scripts to measure the reliability of this system. Each script produces a Markdown report and a companion JSON file under `reports/`.

For the 2026-11-14 staff pilot, start with
[Staff Review Protocol](STAFF_REVIEW_PROTOCOL.md). It uses fresh external
publications, records stage timing and separates human accuracy from acceptance.
`scripts/collect_staff_review.py` writes private JSON snapshots and predictions
under an explicitly supplied new output directory, without database access.
Do not use `build_gold_set.py` or `eval_staff_tags.py --user-id` for this pilot.
The older tools/results below are not evidence of completed human validation;
unmatched "discovery tags" remain unconfirmed candidates. Peer coverage
calibration below is a superseded experiment, not current UC-16 behavior.

---

## Metric-version warning

`eval_nlp.py` now emits metric version 2: one-to-one semantic matching,
document-macro F1, pooled-micro counts, and empty predictions for failed LLM
normalization. See [the draft gold protocol](GOLD_PROTOCOL.md). Historical
reports are unchanged; their scores must not be compared directly with v2.
`eval_llm.py` still uses legacy matching and needs alignment before formal
provider comparison. Existing annotation files are development evidence, not
independently validated human ground truth.

## Publication evidence pipeline (2026-12-02)

Production now uses `publication-evidence-v1`, preserving each paper's identity,
candidates and literal supporting excerpts. `eval_nlp` defaults to this prompt;
use `--normalization-mode legacy` to compare the earlier single-paper prompt.
Hold the gold set, provider/model, temperature, top-K and metric version fixed.
Reports record the mode/model/version and current-mode source evidence. Per-paper
precision/recall/F1 and source-association correctness are distinct measurements.
Neither source traceability nor passing functional tests proves improved accuracy.
The historical pooled collector and legacy `eval_llm` provider comparisons remain
available but are not measurements of the new production normalization prompt.

## Current evidence documents

- [Related systems and methods](RELATED_WORK.md): LIT-01.
- [Actual pipeline and model responsibilities](PIPELINE_METHOD.md): METHOD-01.
- [Requirements, architecture and proposed workload](../../docs/DESIGN_TRACEABILITY.md): DESIGN-01.
- [Separate successful paging follow-up](reports/staff_review_followup_20261114.md): seven complete review packets; human results pending.

## Quick Start

All scripts run from the `backend/` directory with the virtual environment activated:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1

# Example: run NLP evaluation
python -m evaluation.scripts.eval_nlp --gold evaluation/datasets/gold_tags.jsonl
```

---

## NLP Tag Extraction Accuracy

**`eval_nlp.py`**

| Aspect | Detail |
|--------|--------|
| **Purpose** | Measure how accurately the SciBERT → LLM pipeline extracts expertise tags from publication abstracts |
| **Input** | `datasets/gold_tags.jsonl` — hand-curated (publication_id, title, abstract, gold_tags) |
| **Metrics** | **Precision**, **Recall**, **F1** (both *hard match* — exact string after normalisation, and *soft match* — SciBERT cosine similarity ≥ 0.70) |
| **Runs** | Two pipelines compared side-by-side: **SciBERT-only** (raw keyword extraction) vs **SciBERT + LLM** (normalised canonical tags) |
| **Acceptance** | Hard-match F1 ≥ 0.85, Soft-match F1 ≥ 0.90 |
| **Usage** | `python -m evaluation.scripts.eval_nlp --gold evaluation/datasets/gold_tags.jsonl --k 10` |
| **Flags** | `--k 5` for stricter Top-5; `--verbose` to print per-paper predictions; `--emit-pairs <csv>` to dump raw/normalised/gold triples for Study 3 |

---

## LLM Provider Comparison

**`eval_llm.py`**

| Aspect | Detail |
|--------|--------|
| **Purpose** | Quantitatively compare multiple LLM providers (DeepSeek, GPT-4o-mini, Gemini 2.0 Flash, custom) on the same tag-normalisation task to answer: *"Is DeepSeek's quality acceptable despite its lower cost? What is the concrete trade-off?"* |
| **Input** | `datasets/gold_tags.jsonl` — the same gold set used by Study 1 |
| **Metrics** | **Hard/Soft Precision, Recall, F1** (same definitions as Study 1), **Success Rate** (fraction of papers where the LLM returned parseable JSON), **p50/p95 Latency**, **Estimated Cost per 1 000 papers**, **Error Categorisation** (json_parse_error, api_timeout, empty_response, api_other) |
| **Runs** | Each provider goes through the identical SciBERT → LLM pipeline. The script temporarily overrides the LLM factory with provider-specific credentials, runs all gold-set papers, then restores the original configuration |
| **Providers** | `deepseek` (needs `DEEPSEEK_API_KEY`), `gpt4o-mini` (needs `OPENAI_API_KEY`), `gemini` (needs `GEMINI_API_KEY`, uses Google's OpenAI-compatible endpoint), `custom` (generic OpenAI-compatible endpoint via `EVAL_LLM_*` env vars) |
| **Usage** | `python -m evaluation.scripts.eval_llm --gold evaluation/datasets/gold_tags.jsonl --providers deepseek,gpt4o-mini,gemini` |
| **Flags** | `--sample 10` to test on first N papers only; `--k 15` for SciBERT top-K; `--quiet` to suppress console output; `--providers deepseek` for single-provider run |
| **Output** | A Markdown + JSON pair under `reports/llm_comparison_*.md` and `.json` containing the aggregate metrics table, per-provider error breakdown, per-paper predictions, and an interpretation guide |

---

## Staff Tag Validation

**`eval_staff_tags.py`**

| Aspect | Detail |
|--------|--------|
| **Purpose** | Validate AI-extracted tags against staff self-declared expertise areas — do the fine-grained publication-anchored tags semantically cover what the staff member said they do? |
| **Input** | AI tags (from DB via `--user-id`, or CLI via `--ai-tags`, or JSON file via `--ai-tags-file`) + self-declared areas (`--self-declared` or `--self-declared-file`) |
| **Metrics** | **Self-declared coverage rate** (fraction of self-declared areas covered by ≥1 AI tag above threshold), **AI anchor rate** (fraction of AI tags that map to ≥1 self-declared area), **Discovery tags** (AI tags with no self-declared equivalent), **Gap analysis** (vocab/granularity/publication gap classification) |
| **Method** | SciBERT soft-cosine similarity with parent-chain boosting (walks the `parent_label` hierarchy to bridge vocabulary gaps like "Software Defect Prediction" → "Software Engineering" → "Empirical Software Engineering") |
| **Threshold** | Cosine ≥ 0.65 (softer than Study 1 to accommodate course-catalogue vs. publication vocabulary) |
| **Usage** | `python -m evaluation.scripts.eval_staff_tags --user-id <uuid> --self-declared "Data Mining, Software Engineering"` |
| **Data** | Provide a staff member's self-declared areas (from UMExpert or their CV). AI tags can be pulled from the DB or specified manually |

---

## Internal Expertise Representation Sensitivity (BENCH-01)

**`eval_internal_expertise.py`**

| Aspect | Detail |
|--------|--------|
| **Purpose** | Tune and regression-check the staff-vector confidence threshold, cluster cap, and K-Means initialization count before applying the representation to UC-15/16 |
| **Input** | Two deterministic, DB-independent synthetic faculties with three and six known expertise groups, plus uncertain, noisy, missing, zero, and wrong-dimension evidence |
| **Metrics** | Adjusted Rand index against known groups, cosine silhouette, eligible-staff coverage, and ARI stability across five input permutations |
| **Selection** | Fixed composite: `0.45*ARI + 0.25*coverage + 0.20*normalized silhouette + 0.10*stability`; ties prefer the less restrictive/lower-cost setting |
| **Usage** | `python -m evaluation.scripts.eval_internal_expertise` |
| **Output** | Timestamped Markdown and JSON under `reports/internal_expertise_tuning_*` with every tested setting and per-scenario metrics |
| **Limitation** | Parameter sensitivity and regression evidence only; it is not external validation of real faculty clusters |

---

## Peer Curriculum Coverage Calibration (PEER-01)

**`eval_peer_benchmark.py`**

| Aspect | Detail |
|--------|--------|
| **Purpose** | Select provisional covered / partially covered / candidate-gap distance boundaries for the review UI |
| **Input** | `datasets/peer_benchmark_synthetic.json`, containing independently written synthetic staff capabilities, curriculum segments, labels, and public structure-reference URLs |
| **Formula** | `1 - cosine_similarity(peer segment, nearest staff capability)`; nearest cluster remains a separate institutional summary |
| **Metrics** | Three-class macro F1, per-class precision/recall/F1, confusion matrix, per-example distance and nearest synthetic staff |
| **Usage** | `python -m evaluation.scripts.eval_peer_benchmark` |
| **Output** | Timestamped Markdown and JSON under `reports/peer_benchmark_calibration_*` |
| **Limitation** | Synthetic development baseline only; rerun with faculty/supervisor-labelled institutional examples before accuracy claims |

Representative generated PDF/DOCX and extraction-failure coverage is documented
in `PEER_BENCHMARK.md`; copyrighted third-party curricula are not committed.

---

## Supporting Tools

### `build_gold_set.py` — Sample publications for annotation

```powershell
python -m evaluation.scripts.build_gold_set --n 50 --out evaluation/datasets/_to_annotate.csv
```

Stratified-samples N publications (by department) from the database, outputting a CSV with columns `publication_id`, `title`, `abstract`, `user_full_name`, `department`, plus empty `gold_tags` and `notes` columns for annotators to fill in.

### `prepare_data.py` — Solo-developer annotation workflow

If you are working alone (no external annotators), maintain a single wide CSV (`my_raw_annotation.csv`) with columns:

```
publication_id, title, abstract, author_tags, ai_tags, final_gold_tags
```

Run this script to split it into the three canonical files that feed `iaa_kappa.py` and `eval_nlp.py`:

```powershell
python -m evaluation.scripts.prepare_data --raw evaluation/datasets/my_raw_annotation.csv
```

### `iaa_kappa.py` — Inter-Annotator Agreement

```powershell
python -m evaluation.scripts.iaa_kappa --a evaluation/datasets/annotator_author.csv --b evaluation/datasets/annotator_ai.csv
```

Computes **Cohen's κ** between two annotators on the same gold set. Target: κ ≥ 0.60 ("substantial agreement"). Run this before treating a merged set as ground truth.
