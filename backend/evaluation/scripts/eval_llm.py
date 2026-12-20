"""Compare configured LLM providers on identical precomputed extraction inputs.

Metric v2 matches publication evaluation: one-to-one semantic assignment,
document-macro and pooled-micro scores, with failures counted as empty output.
Latency covers normalization attempts only, including failures, not extraction,
embedding evaluation or the application sync flow. Cost is unavailable without
measured token usage and dated pricing. See evaluation/guides/GOLD_PROTOCOL.md before final runs.

Use --providers deepseek,gpt4o-mini,gemini,custom as configured in .env.eval.
Missing credentials are reported as skipped, never as a successful comparison.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from math import ceil
import hashlib
from uuid import NAMESPACE_URL, uuid5
from typing import Dict, List, Optional, Sequence

# Load .env.eval BEFORE importing app code so evaluation keys are in
# os.environ before pydantic-settings reads them.  This file is separate
# from the production .env — your production LLM config stays untouched.
_EVAL_ENV = Path(__file__).resolve().parent.parent.parent / ".env.eval"
if _EVAL_ENV.exists():
    from dotenv import load_dotenv
    load_dotenv(_EVAL_ENV)

from evaluation.scripts.tag_metrics import maximum_matches, summarize_counts
from app.services.embeddings import cosine_similarity, embed_text
from app.services.llm_normalize import PublicationNLPInput, normalize_publication_batch, publication_prompt
from app.services.nlp_pipeline import extract_keywords
from evaluation.scripts._common import (
    canonicalise,
    jsonl_lines,
    write_report,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SOFT_COSINE_THRESHOLD = 0.70  # Same as Study 1

_EMBED_CACHE: Dict[str, list[float]] = {}

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class ProviderResult:
    provider_key: str
    model_name: str
    latencies: List[float] = field(default_factory=list)
    hard_counts: list[tuple[int, int, int]] = field(default_factory=list)
    soft_counts: list[tuple[int, int, int]] = field(default_factory=list)
    success_count: int = 0
    failure_count: int = 0
    error_types: Dict[str, int] = field(default_factory=dict)
    per_paper: List[dict] = field(default_factory=list)

    def record_success(self, latency: float, predicted: Sequence[str], gold: Sequence[str], soft_tp: int) -> None:
        p_set = {v for t in predicted if (v := canonicalise(t))}
        g_set = {v for t in gold if (v := canonicalise(t))}
        self.latencies.append(latency)
        self.success_count += 1
        self.hard_counts.append((len(p_set & g_set), len(p_set), len(g_set)))
        self.soft_counts.append((soft_tp, len(p_set), len(g_set)))

    def record_failure(self, error_type: str, gold: Sequence[str], latency: float) -> None:
        self.latencies.append(latency)
        self.failure_count += 1
        self.error_types[error_type] = self.error_types.get(error_type, 0) + 1
        count = len({v for t in gold if (v := canonicalise(t))})
        self.hard_counts.append((0, 0, count))
        self.soft_counts.append((0, 0, count))

    def summary(self) -> dict:
        n = self.success_count + self.failure_count
        hard, soft = summarize_counts(self.hard_counts), summarize_counts(self.soft_counts)
        result = {
            "metric_version": 2, "provider": self.provider_key, "model": self.model_name,
            "n_total": n, "n_success": self.success_count, "n_failure": self.failure_count,
            "success_rate": self.success_count / n if n else None,
            "hard": hard, "soft": soft,
            "latency_scope": "normalization attempts, including failures; excludes extraction and evaluation",
            "latency_p50_s": round(median(self.latencies), 3) if self.latencies else None,
            "latency_p95_s": round(sorted(self.latencies)[ceil(len(self.latencies) * .95) - 1], 3) if len(self.latencies) >= 20 else None,
            "latency_max_s": round(max(self.latencies), 3) if self.latencies else None,
            "estimated_cost_per_1k_papers": None,
            "error_categories": dict(self.error_types),
        }
        for kind, metrics in (("hard", hard), ("soft", soft)):
            for metric in ("precision", "recall", "f1"):
                result[f"{metric}_{kind}"] = round(metrics["macro"][metric], 4) if metrics["macro"] else None
        return result


# ---------------------------------------------------------------------------
# Provider resolver
# ---------------------------------------------------------------------------

class _ProviderConfig:
    def __init__(self, key: str, model: str, api_key: str, api_base: str | None):
        self.key = key
        self.model = model
        self.api_key = api_key
        self.api_base = api_base


def _resolve_providers(requested: List[str]) -> List[_ProviderConfig]:
    """Resolve the requested provider keys against environment variables.

    Missing keys are skipped with a warning.
    """
    available: List[_ProviderConfig] = []
    for key in requested:
        key = key.strip().lower()
        if key == "deepseek":
            api_key = os.getenv("DEEPSEEK_API_KEY", "")
            api_base = os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1")
            model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
            if not api_key:
                print(f"[warn] DEEPSEEK_API_KEY not set — skipping 'deepseek' provider.")
                continue
            available.append(_ProviderConfig("deepseek", model, api_key, api_base))
        elif key in ("gpt4o-mini", "gpt4o_mini", "gpt4o"):
            api_key = os.getenv("OPENAI_API_KEY", "")
            if not api_key:
                print(f"[warn] OPENAI_API_KEY not set — skipping '{key}' provider.")
                continue
            available.append(_ProviderConfig("gpt4o-mini", "gpt-4o-mini", api_key, None))
        elif key == "gemini":
            api_key = os.getenv("GEMINI_API_KEY", "")
            model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
            api_base = "https://generativelanguage.googleapis.com/v1beta/openai/"
            if not api_key:
                print(f"[warn] GEMINI_API_KEY not set — skipping 'gemini' provider.")
                continue
            available.append(_ProviderConfig("gemini", model, api_key, api_base))
        elif key == "custom":
            api_key = os.getenv("EVAL_LLM_API_KEY", "")
            api_base = os.getenv("EVAL_LLM_API_BASE", "")
            model = os.getenv("EVAL_LLM_MODEL", "")
            if not api_key or not model:
                print(f"[warn] EVAL_LLM_API_KEY or EVAL_LLM_MODEL not set — skipping 'custom' provider.")
                continue
            available.append(_ProviderConfig("custom", model, api_key, api_base or None))
        else:
            print(f"[warn] Unknown provider key '{key}' — skipping.")
    return available


# ---------------------------------------------------------------------------
# Core evaluation logic
# ---------------------------------------------------------------------------

async def _embed_cached(tag: str) -> list[float]:
    if tag not in _EMBED_CACHE:
        _EMBED_CACHE[tag] = await embed_text(tag)
    return _EMBED_CACHE[tag]


async def _eval_provider(
    provider: _ProviderConfig,
    abstracts: List[tuple],
    raw_by_id: dict[str, list[str]],
    timeout_seconds: float = 180,
) -> ProviderResult:
    result = ProviderResult(provider.key, provider.model)

    from app.services.llm import get_chat_llm
    from app.core.config import get_settings

    saved_api_key = os.environ.get("LLM_API_KEY")
    saved_api_base = os.environ.get("LLM_API_BASE")
    saved_model = os.environ.get("LLM_MODEL")

    os.environ["LLM_API_KEY"] = provider.api_key
    os.environ["LLM_MODEL"] = provider.model
    # Empty env override prevents a production .env gateway leaking into this provider.
    os.environ["LLM_API_BASE"] = provider.api_base or ""
    get_chat_llm.cache_clear()
    get_settings.cache_clear()

    try:
        for i, (pub_id, abstract, gold) in enumerate(abstracts, start=1):
            print(f"  [{provider.key}] {i}/{len(abstracts)} {pub_id}...", end=" ", flush=True)
            raw_terms = raw_by_id[pub_id]
            t0 = time.perf_counter()
            error_type = None
            try:
                paper = PublicationNLPInput(publication_id=uuid5(NAMESPACE_URL, pub_id),
                    abstract=abstract[:4000], phrases=raw_terms[:15])
                normalized = await asyncio.wait_for(
                    normalize_publication_batch([paper]), timeout=timeout_seconds)
                norm_terms = [t.canonical_label for result in normalized for t in result.tags]
            except Exception as exc:
                text = str(exc).lower()
                validation_stage = getattr(exc, "details", {}).get("validation_stage")
                if validation_stage:
                    error_type = "evidence_" + validation_stage
                elif isinstance(exc, TimeoutError) or "timeout" in text:
                    error_type = "api_timeout"
                elif any(word in text for word in ("json", "parse", "unparseable")):
                    error_type = "json_parse_error"
                elif "empty" in text:
                    error_type = "empty_response"
                else:
                    error_type = "api_other"
                norm_terms = []
            latency = time.perf_counter() - t0
            if error_type:
                result.record_failure(error_type, gold, latency)
            else:
                # Evaluator failures abort the experiment; they are not provider failures.
                p_set = sorted({v for t in norm_terms if (v := canonicalise(t))})
                g_set = sorted({v for t in gold if (v := canonicalise(t))})
                p_vecs = [await _embed_cached(t) for t in p_set]
                g_vecs = [await _embed_cached(t) for t in g_set]
                scores = [[1.0 if p == g else cosine_similarity(pv, gv)
                           for g, gv in zip(g_set, g_vecs)] for p, pv in zip(p_set, p_vecs)]
                result.record_success(latency, norm_terms, gold,
                                      maximum_matches(scores, SOFT_COSINE_THRESHOLD))
            result.per_paper.append({
                "publication_id": pub_id, "gold": gold, "predicted": norm_terms,
                "latency_s": round(latency, 3), "success": error_type is None,
                "error": error_type, "raw_terms": raw_terms,
                "hard_metrics": summarize_counts([result.hard_counts[-1]]),
                "soft_metrics": summarize_counts([result.soft_counts[-1]]),
            })
            print(f"{error_type or 'OK'} ({latency:.1f}s)", flush=True)
    finally:
        if saved_api_key is not None:
            os.environ["LLM_API_KEY"] = saved_api_key
        else:
            os.environ.pop("LLM_API_KEY", None)
        if saved_model is not None:
            os.environ["LLM_MODEL"] = saved_model
        else:
            os.environ.pop("LLM_MODEL", None)
        if saved_api_base is not None:
            os.environ["LLM_API_BASE"] = saved_api_base
        else:
            os.environ.pop("LLM_API_BASE", None)
        get_chat_llm.cache_clear()
        get_settings.cache_clear()

    return result


# ---------------------------------------------------------------------------
# Markdown report builder
# ---------------------------------------------------------------------------

def _build_markdown(payload: dict) -> str:
    lines: list[str] = []
    lines.append(f"# LLM Provider Comparison Report")
    lines.append(f"")
    lines.append(f"* Generated: {payload['generated_at']}")
    lines.append(f"* Gold set: `{payload['gold_path']}` (n={payload['n_papers']})")
    lines.append(f"* K (SciBERT raw phrases): {payload['k']}")
    lines.append(f"* Soft match threshold: cosine ≥ {payload['soft_threshold']}")
    lines.append(f"* Providers compared: {', '.join(payload['providers_tested'])}")
    lines.append(f"")

    lines.append("Metric v2: document-macro table; pooled-micro counts in JSON. Failures are empty predictions.")
    lines.append("Latency includes failed normalization attempts; p95 is unavailable below 20 attempts. Cost is not measured.")
    lines.append(f"## Aggregate Metrics")
    lines.append(f"")
    headers = ["Metric"] + [r["provider"] for r in payload["results"]]
    metrics = [
        ("Success Rate", "success_rate", "{:.1%}"),
        ("Hard Precision", "precision_hard", "{:.4f}"),
        ("Hard Recall", "recall_hard", "{:.4f}"),
        ("Hard F1", "f1_hard", "{:.4f}"),
        ("Soft Precision", "precision_soft", "{:.4f}"),
        ("Soft Recall", "recall_soft", "{:.4f}"),
        ("Soft F1", "f1_soft", "{:.4f}"),
        ("Latency p50", "latency_p50_s", "{:.2f}s"),
        ("Latency p95", "latency_p95_s", "{:.2f}s"),
        ("Est. cost / 1k papers", "estimated_cost_per_1k_papers", "${:.4f}"),
    ]
    lines.append("| " + " | ".join(h.ljust(24) for h in headers) + " |")
    lines.append("| " + " | ".join("-" * 24 for _ in headers) + " |")
    for label, key, fmt in metrics:
        vals = []
        for r in payload["results"]:
            val = r.get(key, 0)
            if val is None:
                vals.append("N/A".ljust(24))
            elif isinstance(val, float):
                vals.append(f"{fmt.format(val)}".ljust(24))
            else:
                vals.append(str(val).ljust(24))
        lines.append("| " + label.ljust(24) + " | " + " | ".join(vals) + " |")
    lines.append("")

    lines.append(f"## Error Breakdown")
    lines.append(f"")
    for r in payload["results"]:
        lines.append(f"### {r['provider']} ({r['model']})")
        lines.append(f"")
        errors = r.get("error_categories", {})
        if errors:
            for etype, count in errors.items():
                if count > 0:
                    lines.append(f"- **{etype}**: {count}")
        else:
            lines.append(f"- *No errors*")
        lines.append(f"")

    for r in payload["results"]:
        lines.append(f"## {r['provider']} — Per-Paper Detail")
        lines.append(f"")
        per_paper = r.get("per_paper", [])
        if per_paper:
            lines.append(f"| pub_id | Success | Latency | Gold Tags | Predicted Tags |")
            lines.append(f"| --- | --- | --- | --- | --- |")
            for pp in per_paper[:10]:
                status = "✓" if pp["success"] else f"✗ ({pp.get('error', '?')})"
                lines.append(
                    f"| {pp['publication_id']} | {status} | {pp['latency_s']:.2f}s | "
                    f"{', '.join(pp['gold'][:3])} | {', '.join(pp.get('predicted', [])[:4])} |"
                )
            if len(per_paper) > 10:
                lines.append(f"| ... | ... | ... | ... | ... |")
                lines.append(f"")
                lines.append(f"*Full per-paper data in companion JSON file.*")
        lines.append("")

    lines.append("## Interpretation")
    lines.append("Exact matching uses the recorded canonicalization rule. Semantic matching is one-to-one and uses the configured sentence-transformer, not SciBERT.")
    lines.append("The inherited 0.70 threshold is development-only. Formal conclusions require independently annotated held-out data and a frozen threshold.")
    lines.append("Failures describe normalization reliability, not human expertise accuracy. No provider winner or cost advantage is assumed.")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

async def main_async(args: argparse.Namespace) -> None:
    gold = jsonl_lines(args.gold)
    abstracts = [
        (row["publication_id"], row["abstract"], row.get("gold_tags", []))
        for row in gold
        if row.get("abstract") and row.get("gold_tags")
    ]
    if not abstracts:
        raise SystemExit("Gold file has no usable rows.")

    if args.sample and args.sample < len(abstracts):
        abstracts = abstracts[: args.sample]
        if not args.quiet:
            print(f"Sampling first {args.sample} papers for comparison.")

    requested = list(dict.fromkeys(
        {"gpt4o_mini": "gpt4o-mini", "gpt4o": "gpt4o-mini"}.get(key.strip().lower(), key.strip().lower())
        for key in (args.providers or "deepseek,gpt4o-mini,gemini").split(",")))
    providers = _resolve_providers(requested)
    if not providers:
        raise SystemExit(
            "No providers could be resolved. Set at least one of:\n"
            "  DEEPSEEK_API_KEY + DEEPSEEK_API_BASE\n"
            "  OPENAI_API_KEY\n"
            "  GEMINI_API_KEY\n"
            "  EVAL_LLM_API_KEY + EVAL_LLM_API_BASE + EVAL_LLM_MODEL"
        )

    ids = [row[0] for row in abstracts]
    if len(set(ids)) != len(ids):
        raise SystemExit("Duplicate publication IDs; deduplicate the dataset before comparison.")
    raw_by_id = {}
    for pub_id, abstract, _ in abstracts:
        raw_by_id[pub_id] = [phrase for phrase, _ in await extract_keywords(abstract, top_k=args.k)]

    results: List[ProviderResult] = []
    for provider in providers:
        if not args.quiet:
            print(f"\n{'='*60}")
            print(f"Evaluating {provider.key} ({provider.model})...")
            print(f"{'='*60}")
        result = await _eval_provider(provider, abstracts, raw_by_id, args.timeout_seconds)
        results.append(result)
        s = result.summary()
        if not args.quiet:
            print(f"  Success: {s['n_success']}/{s['n_total']} ({s['success_rate']:.1%})")
            print(f"  Hard F1: {s['f1_hard']:.4f}  |  Soft F1: {s['f1_soft']:.4f}")
            print(f"  p50 latency: {s['latency_p50_s']}s  |  p95: {s['latency_p95_s']}")


    from app.core.config import get_settings
    from app.services.llm_normalize import _PROMPT_TEMPLATE
    settings = get_settings()
    payload = {
        "generated_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        "gold_path": str(args.gold),
        "metric_version": 2,
        "gold_sha256": hashlib.sha256(args.gold.read_bytes()).hexdigest(),
        "raw_inputs_sha256": hashlib.sha256(json.dumps(raw_by_id, sort_keys=True).encode()).hexdigest(),
        "timeout_seconds": args.timeout_seconds,
        "temperature": settings.llm_temperature,
        "embedding_model": settings.embedding_model,
        "scibert_model": settings.scibert_model,
        "prompt_template": publication_prompt([]),
        "normalization_path": "production publication evidence; one paper per evaluation request",
        "prompt_limits": {"abstract_characters": 4000, "phrases": 15},
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "n_papers": len(abstracts),
        "k": args.k,
        "soft_threshold": SOFT_COSINE_THRESHOLD,
        "providers_tested": [r.provider_key for r in results],
        "providers_skipped": [key for key in requested if key not in {p.key for p in providers}],
        "results": [r.summary() for r in results],
        "per_paper": {r.provider_key: r.per_paper for r in results},
    }

    for r, s in zip(results, payload["results"]):
        s["per_paper"] = r.per_paper
        s["error_categories"] = r.error_types

    markdown = _build_markdown(payload)
    json_path, md_path = write_report("llm_comparison", payload, markdown)
    print(f"\nWrote {json_path}")
    print(f"Wrote {md_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare LLM providers on tag normalisation quality.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--gold", type=Path, default=Path("evaluation/datasets/gold_tags.jsonl"),
        help="Path to gold_tags.jsonl."
    )
    parser.add_argument(
        "--k", type=int, default=15,
        help="How many raw phrases SciBERT extracts per abstract (default 15)."
    )
    parser.add_argument(
        "--providers",
        default="deepseek,gpt4o-mini,gemini",
        help="Comma-separated provider keys: deepseek,gpt4o-mini,gemini,custom"
    )
    parser.add_argument(
        "--sample", type=int, default=0,
        help="Limit to first N papers for quick testing (0 = all)."
    )
    parser.add_argument(
        "--quiet", action="store_true",
        help="Suppress per-paper console output."
    )
    parser.add_argument("--timeout-seconds", type=float, default=180, help="Whole normalization attempt deadline, including client retries.")
    args = parser.parse_args()
    if args.timeout_seconds <= 0 or args.k <= 0 or args.sample < 0:
        parser.error("timeout and k must be positive; sample must be nonnegative")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
