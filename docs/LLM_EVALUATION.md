# LLM evaluation status and method

Reconciled 2026-11-14 (NLP-02 / DOC-01). No provider winner is established.
Older expected rankings, price tables and claims of independently human-labelled
gold data were unsupported and have been removed. Historical reports remain
unchanged and must be interpreted under their original metric definitions.

## Current responsibilities

SciBERT extracts candidate phrases; the configured OpenAI-compatible LLM
normalizes them into broader labels. A separate sentence-transformer computes
shared embeddings. The configuration default is gpt-4o-mini; the fresh staff
pilot used the configured alias deepseek-flash. Neither alias establishes an
immutable provider revision or proves superiority. Temperature 0.1 is not a
reproducibility guarantee. Exact model settings and source coverage are described
in ../backend/evaluation/PIPELINE_METHOD.md.

The application parses JSON and has code-fence/array handling; it does not
universally enforce provider-native structured output. Per-batch normalization
failure may be skipped in harvest; it does not mean all raw phrases are safely
persisted as equivalent expertise. Mapping/Gap explanations are distinct from
normalization and do not determine deterministic numerical scores.

## Provider comparison tooling: metric v2

`evaluation/scripts/eval_llm.py` now:

- extracts raw phrases once per selected paper, then reuses identical inputs for
  each configured provider in the requested order;
- uses the same canonicalization and one-to-one maximum matching as eval_nlp;
- reports document-macro P/R/F1 and pooled-micro TP/FP/FN;
- counts normalization failures as empty predictions against the gold labels;
- records all normalization-attempt durations, including failures; extraction
  and evaluator embeddings are outside that timer;
- applies a configurable whole-attempt deadline (default 180 seconds, including
  client retries); reports p95 only for at least 20 attempts and max separately;
- restores environment/factory configuration after a provider run, and explicitly
  overrides an absent base URL so production .env routing cannot leak into it;
- aborts on evaluator embedding failures rather than double-counting the paper
  as both a provider success and a provider failure;
- leaves cost unavailable because actual token usage and dated model-specific
  prices have not been collected. Unknown cost is not zero cost.

Four focused provider metric/environment tests passed on 2026-11-14. These are
synthetic software regression checks, not a live comparative experiment.

## Conditions before a formal experiment

Use the independently annotated, frozen development/test protocol in
../backend/evaluation/GOLD_PROTOCOL.md. The inherited semantic threshold 0.70 is
development-only. Report exact scores, auxiliary semantic scores, failure rates
and human error analysis separately. Reliability does not establish factual
expertise accuracy; semantic similarity is not staff acceptance.

Select at least two available model configurations after checking official
availability, terms and prices at run time. Freeze dataset membership, prompts,
raw phrase inputs, model/revision, temperature, timeout/retry conditions and run
order. Run paired comparisons; consider alternating order/repeated passes to
separate transient provider latency from a model effect. Do not tune on the
held-out examples or select a provider from a pre-written preference.

Do not use the old hard-coded 2025 prices or token estimates for a current cost
claim. If usage cannot be observed, keep cost N/A. Before reporting costs,
record actual prompt/completion token usage, cache-price conditions, currency,
price source and date. No new price is asserted by this document.

## Remaining work and report handoff

Independent labels, instruction piloting, held-out freeze, a real paired
multi-provider run, uncertainty/error analysis and a justified final selection
remain pending. This document does not close NLP-02. Update the report's NLP
Implementation, Model Selection, Evaluation and Threats to Validity when its
source is available. Staff review results belong to the separate acceptance
study and cannot substitute for publication-level gold labels.
