"""NLP failures must escape to the durable job's retry/failure handling."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import ExternalServiceError
from app.services import harvest
from app.services.harvest import HarvestService
from app.services.llm_normalize import NormalizedTag


def test_extraction_failure_is_not_skipped(monkeypatch):
    extract = AsyncMock(side_effect=[[("machine learning", 0.9)], RuntimeError("model failed")])
    monkeypatch.setattr(harvest, "extract_keywords", extract)
    with pytest.raises(RuntimeError, match="model failed"):
        asyncio.run(HarvestService(None)._extract_candidate_phrases(["first", "second"]))
    assert extract.await_count == 2


@pytest.mark.parametrize("status_code", [401, 503])
def test_later_normalization_batch_failure_is_not_partial_success(monkeypatch, status_code):
    error = ExternalServiceError("LLM unavailable", details={"status_code": status_code})
    normalize = AsyncMock(side_effect=[
        [NormalizedTag(canonical_label="Machine Learning", confidence=0.9)], error,
    ])
    monkeypatch.setattr(harvest, "normalize_keywords", normalize)
    with pytest.raises(ExternalServiceError) as failure:
        asyncio.run(HarvestService(None)._normalize_in_batches(
            [f"phrase {i}" for i in range(51)], ["abstract"],
        ))
    assert failure.value is error
    assert normalize.await_count == 2


@pytest.mark.parametrize("vectors", [[], [[]]])
def test_incomplete_tag_embeddings_are_not_success(monkeypatch, vectors):
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: []))),
        add=lambda _: None, flush=AsyncMock(),
    )
    monkeypatch.setattr(harvest, "embed_texts", AsyncMock(return_value=vectors))
    with pytest.raises(ExternalServiceError, match="incomplete vectors"):
        asyncio.run(HarvestService(session)._persist_tags(
            SimpleNamespace(id=None),
            [NormalizedTag(canonical_label="Machine Learning", confidence=0.9)],
        ))
    session.flush.assert_not_awaited()
