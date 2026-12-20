import asyncio
import os
from types import SimpleNamespace

import pytest

from evaluation.scripts import eval_llm


def test_failure_contributes_to_end_to_end_scores_and_latency():
    result = eval_llm.ProviderResult("synthetic", "fixture")
    result.record_success(1, ["networks"], ["networks"], 1)
    result.record_failure("api_timeout", ["networks"], 3)
    summary = result.summary()
    assert summary["n_total"] == 2
    assert summary["f1_hard"] == .5
    assert summary["hard"]["micro"]["fn"] == 1
    assert summary["latency_p50_s"] == 2
    assert summary["latency_p95_s"] is None
    assert summary["estimated_cost_per_1k_papers"] is None
    assert eval_llm.ProviderResult("empty", "fixture").summary()["f1_soft"] is None


def test_provider_uses_frozen_inputs_and_restores_environment(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "original-test-value")
    monkeypatch.setenv("LLM_API_BASE", "https://original.invalid")
    monkeypatch.setenv("LLM_MODEL", "original-model")
    seen = []

    async def normalize(papers):
        assert os.environ["LLM_API_BASE"] == ""
        seen.append(papers[0].phrases)
        if papers[0].abstract == "fails":
            raise TimeoutError("test timeout")
        return [SimpleNamespace(tags=[SimpleNamespace(canonical_label="networks"),
                SimpleNamespace(canonical_label="networking")])]

    async def embed(tag):
        return [1.0, 0.0]

    monkeypatch.setattr(eval_llm, "normalize_publication_batch", normalize)
    monkeypatch.setattr(eval_llm, "_embed_cached", embed)
    result = asyncio.run(eval_llm._eval_provider(
        eval_llm._ProviderConfig("synthetic", "fixture", "test-key", None),
        [("a", "works", ["networks"]), ("b", "fails", ["networks"])],
        {"a": ["frozen a"], "b": ["frozen b"]}))
    assert seen == [["frozen a"], ["frozen b"]]
    assert result.summary()["soft"]["micro"] == {
        "tp": 1, "fp": 1, "fn": 1, "precision": .5, "recall": .5, "f1": .5}
    assert result.success_count == result.failure_count == 1
    assert os.environ["LLM_API_KEY"] == "original-test-value"
    assert os.environ["LLM_API_BASE"] == "https://original.invalid"
    assert os.environ["LLM_MODEL"] == "original-model"


def test_evaluator_failure_is_not_misreported_as_provider_failure(monkeypatch):
    async def normalize(*args, **kwargs):
        return [SimpleNamespace(tags=[SimpleNamespace(canonical_label="networks")])]

    async def embed(tag):
        raise RuntimeError("local embedding evaluator failed")

    monkeypatch.setattr(eval_llm, "normalize_publication_batch", normalize)
    monkeypatch.setattr(eval_llm, "_embed_cached", embed)
    with pytest.raises(RuntimeError, match="local embedding"):
        asyncio.run(eval_llm._eval_provider(
            eval_llm._ProviderConfig("synthetic", "fixture", "test-key", None),
            [("a", "works", ["networks"])], {"a": ["frozen"]}))


def test_report_renders_unavailable_cost_and_small_sample_p95():
    result = eval_llm.ProviderResult("synthetic", "fixture")
    result.record_failure("api_timeout", ["networks"], 1)
    markdown = eval_llm._build_markdown({
        "generated_at": "fixture", "gold_path": "synthetic", "n_papers": 1,
        "k": 15, "soft_threshold": .7, "providers_tested": ["synthetic"],
        "results": [result.summary()]})
    assert "N/A" in markdown
    assert "Metric v2" in markdown
    assert "metric that matters" not in markdown


def test_comparison_extracts_once_and_records_configuration(monkeypatch, tmp_path):
    import json
    path = tmp_path / "synthetic.jsonl"
    path.write_text(json.dumps({"publication_id": "a", "abstract": "synthetic text",
                               "gold_tags": ["networks"]}) + "\n", encoding="utf-8")
    extracted, inputs, saved = [], [], []

    async def extract(abstract, *, top_k):
        extracted.append(abstract)
        return [("networks", .9)]

    async def evaluate(provider, abstracts, raw_by_id, timeout):
        inputs.append(raw_by_id)
        result = eval_llm.ProviderResult(provider.key, provider.model)
        result.record_success(1, ["networks"], ["networks"], 1)
        return result

    monkeypatch.setattr(eval_llm, "extract_keywords", extract)
    monkeypatch.setattr(eval_llm, "_eval_provider", evaluate)
    monkeypatch.setattr(eval_llm, "_resolve_providers", lambda keys: [
        eval_llm._ProviderConfig(key, "fixture", "test", None) for key in keys])
    monkeypatch.setattr(eval_llm, "write_report", lambda name, payload, md:
                        (saved.append(payload) or path, path))
    asyncio.run(eval_llm.main_async(SimpleNamespace(
        gold=path, sample=0, quiet=True, providers="gpt4o,gpt4o-mini,custom",
        k=15, timeout_seconds=180)))
    assert extracted == ["synthetic text"]
    assert len(inputs) == 2 and inputs[0] is inputs[1]
    assert saved[0]["providers_skipped"] == []
    assert saved[0]["providers_tested"] == ["gpt4o-mini", "custom"]
    assert saved[0]["prompt_template"]
    assert saved[0]["metric_version"] == 2
