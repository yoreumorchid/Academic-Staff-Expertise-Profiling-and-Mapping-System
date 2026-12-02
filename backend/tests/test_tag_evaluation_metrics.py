import asyncio

import pytest

from evaluation.scripts.tag_metrics import maximum_matches, summarize_counts


@pytest.mark.parametrize("scores,expected", [
    ([[0.9], [0.8]], 1),
    ([[0.9, 0.8]], 1),
    ([[0.9, 0.8], [0.9, 0.1]], 2),  # Requires reassigning the first match.
    ([[0.7, 0.69]], 1),
    ([[float("nan")]], 0),
    ([], 0),
])
def test_one_to_one_matching(scores, expected):
    assert maximum_matches(scores, 0.7) == expected


def test_document_macro_and_pooled_micro_are_distinct():
    result = summarize_counts([(1, 1, 2), (1, 4, 1)])
    assert result["macro"]["f1"] == pytest.approx((2 / 3 + 0.4) / 2)
    assert result["micro"] == {"tp": 2, "fp": 3, "fn": 1,
                               "precision": 0.4, "recall": 2 / 3, "f1": 0.5}
    assert summarize_counts([])["macro"] is None
    assert summarize_counts([(0, 0, 2)])["micro"]["fn"] == 2


def test_normalization_failure_is_not_extraction_fallback(monkeypatch):
    from evaluation.scripts import eval_nlp

    async def extract(*args, **kwargs):
        return [("machine learning", 0.9)]

    async def normalize(*args, **kwargs):
        raise TimeoutError("test failure")

    async def embed(tag):
        return [1.0, 0.0]

    monkeypatch.setattr(eval_nlp, "extract_keywords", extract)
    monkeypatch.setattr(eval_nlp, "normalize_publication_batch", normalize)
    monkeypatch.setattr(eval_nlp, "_embed_cached", embed)
    raw, fused, papers = asyncio.run(eval_nlp._run_pipelines(
        [("synthetic", "Synthetic abstract", ["machine learning"])], 15, None))
    assert raw.summary()["f1_hard"] == 1
    assert fused.summary()["f1_hard"] == 0
    assert fused.summary()["hard"]["micro"]["fn"] == 1
    assert papers[0]["scibert_llm"] == []
    assert papers[0]["normalization_error"] == "TimeoutError"


def test_duplicates_and_blank_labels_do_not_add_predictions(monkeypatch):
    from evaluation.scripts import eval_nlp

    async def embed(tag):
        return [1.0, 0.0]

    monkeypatch.setattr(eval_nlp, "_embed_cached", embed)
    score = eval_nlp.PipelineScore("synthetic")
    asyncio.run(score.add(["Machine learning", "machine learning", "!!!"], ["machine learning"]))
    assert score.summary()["hard"]["micro"] == {
        "tp": 1, "fp": 0, "fn": 0, "precision": 1, "recall": 1, "f1": 1}


@pytest.mark.parametrize("mode", ["publication", "legacy"])
def test_evaluation_selects_prompt_version_and_records_real_evidence(monkeypatch, mode):
    from types import SimpleNamespace
    from evaluation.scripts import eval_nlp
    from app.services.llm_normalize import EvidenceTag, NormalizedTag, PublicationNLPResult

    async def extract(*_, **__):
        return [("machine learning", 0.9)]

    async def normalize_papers(papers):
        assert papers[0].abstract == "Original abstract."
        return [PublicationNLPResult(publication_id=papers[0].publication_id, tags=[EvidenceTag(
            canonical_label="Machine Learning", source_phrases=["machine learning"],
            evidence_excerpt="Original abstract.", confidence=0.8)])]

    async def legacy(*_, **__):
        return [NormalizedTag(canonical_label="Machine Learning")]

    async def embed(_):
        return [1.0, 0.0]

    monkeypatch.setattr(eval_nlp, "extract_keywords", extract)
    monkeypatch.setattr(eval_nlp, "normalize_publication_batch", normalize_papers)
    monkeypatch.setattr(eval_nlp, "normalize_keywords", legacy)
    monkeypatch.setattr(eval_nlp, "_embed_cached", embed)
    _, normalized, papers = asyncio.run(eval_nlp._run_pipelines(
        [("synthetic", "Original abstract.", ["Machine Learning"])], 15, None, mode))
    assert normalized.summary()["f1_hard"] == 1
    assert bool(papers[0]["source_evidence"]) == (mode == "publication")
