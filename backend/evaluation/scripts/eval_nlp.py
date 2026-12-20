"""Publication-level extraction evaluation, metric version 2.

Exact and one-to-one semantic matching, document-macro and pooled-micro
metrics. The legacy dataset and threshold are development evidence only.
See evaluation/guides/GOLD_PROTOCOL.md before conducting a final evaluation.
Optional --emit-pairs writes predictions to CSV; it does not access the DB.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence
from uuid import NAMESPACE_URL, uuid5

from app.core.config import get_settings
from evaluation.scripts.tag_metrics import maximum_matches, summarize_counts
from app.services.embeddings import cosine_similarity, embed_text
from app.services.llm_normalize import (
    PUBLICATION_NLP_VERSION, PublicationNLPInput, normalize_keywords, normalize_publication_batch,
)
from app.services.nlp_pipeline import extract_keywords
from evaluation.scripts._common import (
    canonicalise,
    jsonl_lines,
    write_report,
)

# Legacy development threshold, not validated for the fresh staff pilot.
SOFT_COSINE_THRESHOLD = 0.70


# A small embedding cache keyed by canonicalised tag string. We call
# embed_text repeatedly on the same handful of canonical labels (per
# paper and across papers), so caching keeps the run reasonably fast.
_EMBED_CACHE: dict[str, list[float]] = {}


async def _embed_cached(tag: str) -> list[float]:
    if tag not in _EMBED_CACHE:
        _EMBED_CACHE[tag] = await embed_text(tag)
    return _EMBED_CACHE[tag]


@dataclass
class PipelineScore:
    name: str
    hard_counts: list[tuple[int, int, int]] = field(default_factory=list)
    soft_counts: list[tuple[int, int, int]] = field(default_factory=list)

    async def add(self, predicted: Sequence[str], gold: Sequence[str]) -> dict:
        p_set = sorted({value for t in predicted if (value := canonicalise(t))})
        g_set = sorted({value for t in gold if (value := canonicalise(t))})
        hard_tp = len(set(p_set) & set(g_set))
        p_vecs = [await _embed_cached(t) for t in p_set]
        g_vecs = [await _embed_cached(t) for t in g_set]
        scores = [[1.0 if p == g else cosine_similarity(pv, gv)
                   for g, gv in zip(g_set, g_vecs)] for p, pv in zip(p_set, p_vecs)]
        soft_tp = maximum_matches(scores, SOFT_COSINE_THRESHOLD)
        hard = (hard_tp, len(p_set), len(g_set))
        soft = (soft_tp, len(p_set), len(g_set))
        self.hard_counts.append(hard)
        self.soft_counts.append(soft)
        return {"hard": summarize_counts([hard]), "soft": summarize_counts([soft])}

    def summary(self) -> dict:
        hard = summarize_counts(self.hard_counts)
        soft = summarize_counts(self.soft_counts)
        # Preserve report keys, with explicit version and aggregation metadata.
        result = {"metric_version": 2, "n": hard["n"], "hard": hard, "soft": soft}
        for kind, value in (("hard", hard), ("soft", soft)):
            for metric in ("precision", "recall", "f1"):
                result[f"{metric}_{kind}"] = round(value["macro"][metric], 4) if value["macro"] else None
        return result


async def _run_pipelines(
    abstracts: list[tuple[str, str, list[str]]],
    k: int,
    pairs_writer: csv.writer | None,
    normalization_mode: str = "publication",
) -> tuple[PipelineScore, PipelineScore, list[dict]]:
    scibert = PipelineScore("scibert_only")
    fused = PipelineScore("scibert_plus_llm")
    per_paper: list[dict] = []

    for pub_id, abstract, gold in abstracts:
        # NOTE: ``k`` only caps the SciBERT raw extraction. The LLM is
        # given those raw phrases and allowed to emit ANY number of
        # canonical labels (3-12 per its own prompt). We deliberately do
        # not truncate the LLM output, because doing so silently caps
        # Recall whenever the LLM happens to ordering-wise put a correct
        # tag at position 6.
        raw = await extract_keywords(abstract, top_k=k)
        raw_terms = [phrase for phrase, _ in raw]
        raw_metrics = await scibert.add(raw_terms, gold)

        normalization_error = None
        source_evidence = []
        try:
            # Pass the abstract as context so the LLM can disambiguate
            # generic candidate words against the paper's actual topic.
            if normalization_mode == "legacy":
                normalized = await normalize_keywords(raw_terms, abstract=abstract)
            elif raw_terms:
                results = await normalize_publication_batch([PublicationNLPInput(
                    publication_id=uuid5(NAMESPACE_URL, str(pub_id)), abstract=abstract[:4000],
                    phrases=list(dict.fromkeys(raw_terms))[:15],
                )])
                normalized = results[0].tags
                source_evidence = [tag.model_dump() for tag in normalized]
            else:
                normalized = []
            norm_terms = [t.canonical_label for t in normalized]
        except Exception as exc:  # noqa: BLE001
            normalization_error = type(exc).__name__
            print(f"[warn] LLM normalize failed for {pub_id}: {normalization_error}")
            norm_terms = []
        normalized_metrics = await fused.add(norm_terms, gold)

        per_paper.append(
            {
                "publication_id": pub_id,
                "gold": gold,
                "scibert_raw": raw_terms,
                "scibert_llm": norm_terms,
                "normalization_error": normalization_error,
                "source_evidence": source_evidence,
                "raw_metrics": raw_metrics,
                "normalized_metrics": normalized_metrics,
            }
        )

        if pairs_writer is not None:
            pairs_writer.writerow(
                [pub_id, "; ".join(raw_terms), "; ".join(norm_terms), "; ".join(gold)]
            )

    return scibert, fused, per_paper


def _markdown(payload: dict) -> str:
    s_a = payload["scibert_only"]
    s_b = payload["scibert_plus_llm"]
    return f"""# NLP Evaluation Report

* Generated: {payload['generated_at']}
* Gold set: `{payload['gold_path']}` (n={payload['n']})
* K (top-K predictions for SciBERT raw): {payload['k']}
* Metric version: 2; document-macro table, pooled-micro and per-document counts in JSON
* Normalization: {payload['normalization_mode']} / {payload['pipeline_version']}
* Soft match: one-to-one cosine >= {payload['soft_match']['threshold']} using {payload['soft_match']['model']}
* Normalization failures (counted as empty output): {payload['normalization_failures']}

| Pipeline | P (hard) | R (hard) | F1 (hard) | P (soft) | R (soft) | F1 (soft) |
|---|---|---|---|---|---|---|
| SciBERT only        | {s_a['precision_hard']} | {s_a['recall_hard']} | **{s_a['f1_hard']}** | {s_a['precision_soft']} | {s_a['recall_soft']} | **{s_a['f1_soft']}** |
| SciBERT + LLM refine | {s_b['precision_hard']} | {s_b['recall_hard']} | **{s_b['f1_hard']}** | {s_b['precision_soft']} | {s_b['recall_soft']} | **{s_b['f1_soft']}** |

The legacy threshold and labels are development-only. No final acceptance
verdict is assigned before independent annotation and a frozen test protocol.

Per-paper predictions are stored in the companion JSON file under
``per_paper`` — open it to see which tags the pipeline emitted for each
abstract, which is the fastest way to diagnose unexpectedly low scores.
"""


async def main_async(gold_path: Path, k: int, pairs_path: Path | None, verbose: bool,
                     normalization_mode: str = "publication") -> None:
    gold = jsonl_lines(gold_path)
    abstracts = [
        (row["publication_id"], row["abstract"], row.get("gold_tags", []))
        for row in gold
        if row.get("abstract") and row.get("gold_tags")
    ]
    if not abstracts:
        raise SystemExit("Gold file has no usable rows.")

    pairs_fh = None
    pairs_writer = None
    if pairs_path is not None:
        pairs_path.parent.mkdir(parents=True, exist_ok=True)
        pairs_fh = pairs_path.open("w", encoding="utf-8", newline="")
        pairs_writer = csv.writer(pairs_fh)
        pairs_writer.writerow(["publication_id", "raw_keywords", "normalized_tags", "gold_tags"])

    try:
        scibert, fused, per_paper = await _run_pipelines(abstracts, k, pairs_writer, normalization_mode)
    finally:
        if pairs_fh is not None:
            pairs_fh.close()

    if verbose:
        # Print every paper's predictions vs gold so the developer can
        # diagnose low scores without opening the JSON report.
        print("\n" + "=" * 78)
        print("PER-PAPER PREDICTIONS")
        print("=" * 78)
        for p in per_paper:
            print(f"\n--- {p['publication_id']} ---")
            print(f"  GOLD       : {p['gold']}")
            print(f"  SciBERT    : {p['scibert_raw']}")
            print(f"  SciBERT+LLM: {p['scibert_llm']}")

    payload = {
        "generated_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        "gold_path": str(gold_path),
        "metric_version": 2,
        "normalization_mode": normalization_mode,
        "pipeline_version": PUBLICATION_NLP_VERSION if normalization_mode == "publication" else "legacy-single-paper",
        "llm_model": get_settings().llm_model,
        "llm_provider": get_settings().llm_provider,
        "llm_temperature": get_settings().llm_temperature,
        "normalization_failures": sum(p["normalization_error"] is not None for p in per_paper),
        "n": len(abstracts),
        "k": k,
        "soft_match": {
            "kind": "one_to_one_sentence_transformer_cosine",
            "model": get_settings().embedding_model,
            "threshold": SOFT_COSINE_THRESHOLD,
        },
        "scibert_only": scibert.summary(),
        "scibert_plus_llm": fused.summary(),
        "per_paper": per_paper,
    }
    json_path, md_path = write_report("nlp", payload, _markdown(payload))
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    if pairs_path is not None:
        print(f"Wrote pair table {pairs_path} — feed this into the Study 3 review.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", type=Path, default=Path("evaluation/datasets/gold_tags.jsonl"))
    parser.add_argument("--normalization-mode", choices=("publication", "legacy"), default="publication",
                        help="Current evidence-preserving prompt, or the old single-paper prompt for comparison.")
    parser.add_argument(
        "--k",
        type=int,
        default=15,
        help=(
            "How many raw phrases SciBERT extracts per abstract before LLM"
            " normalization. Higher K gives the LLM more material to merge"
            " and tends to improve Recall; lower K stress-tests the"
            " SciBERT-only baseline. Default 15."
        ),
    )
    parser.add_argument(
        "--emit-pairs",
        type=Path,
        default=None,
        help="Optional CSV to dump (raw, normalized, gold) triples.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help=(
            "Also print per-paper predictions to the console. By"
            " default only the summary table is printed; per-paper"
            " predictions are always written to the JSON report."
        ),
    )
    args = parser.parse_args()
    asyncio.run(main_async(args.gold, args.k, args.emit_pairs, args.verbose, args.normalization_mode))


if __name__ == "__main__":
    main()
