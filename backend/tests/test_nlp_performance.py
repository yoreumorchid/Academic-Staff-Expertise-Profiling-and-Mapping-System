"""Bounded parallel normalization must preserve identity and failure semantics."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import ExternalServiceError
from app.services import harvest
from app.services.harvest import HarvestService
from app.services.llm_normalize import PublicationNLPInput, PublicationNLPResult


def papers(count=9):
    return [PublicationNLPInput(publication_id=uuid4(), abstract=f"Paper {index}",
            phrases=[f"phrase {phrase}" for phrase in range(15)]) for index in range(count)]


@pytest.mark.parametrize("concurrency", [1, 2])
def test_normalization_is_bounded_and_retains_papers_and_order(monkeypatch, concurrency):
    inputs = papers()
    active = peak = 0
    seen = []
    monkeypatch.setattr("app.core.config.get_settings", lambda: SimpleNamespace(nlp_llm_concurrency=concurrency))

    async def normalize(batch):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        assert sum(len(p.phrases) for p in batch) <= 50
        seen.extend(p.publication_id for p in batch)
        await asyncio.sleep(0.01)
        active -= 1
        return [PublicationNLPResult(publication_id=p.publication_id, tags=[]) for p in batch]

    monkeypatch.setattr(harvest, "normalize_publication_batch", normalize)
    output = asyncio.run(HarvestService(None)._normalize_publications(inputs))
    assert peak == concurrency and active == 0
    assert [p.publication_id for p in output] == [p.publication_id for p in inputs]
    assert seen == [p.publication_id for p in inputs]


def test_failed_wave_finishes_inflight_calls_and_starts_no_later_wave(monkeypatch):
    inputs = papers()
    calls = []
    completed = []
    error = ExternalServiceError("Provider unavailable")
    monkeypatch.setattr("app.core.config.get_settings", lambda: SimpleNamespace(nlp_llm_concurrency=2))

    async def normalize(batch):
        calls.append(batch)
        if batch[0].publication_id == inputs[0].publication_id:
            raise error
        await asyncio.sleep(0.01)
        completed.append(batch)
        return [PublicationNLPResult(publication_id=p.publication_id, tags=[]) for p in batch]

    monkeypatch.setattr(harvest, "normalize_publication_batch", normalize)
    with pytest.raises(ExternalServiceError) as failure:
        asyncio.run(HarvestService(None)._normalize_publications(inputs))
    assert failure.value is error
    assert len(calls) == 2 and len(completed) == 1
    assert all(inputs[6].publication_id not in [p.publication_id for p in batch] for batch in calls)


@pytest.mark.parametrize("empty_phrases", [False, True])
def test_empty_work_does_not_call_provider(monkeypatch, empty_phrases):
    inputs = papers(1) if empty_phrases else []
    if empty_phrases:
        inputs[0].phrases = []
    normalize = AsyncMock()
    monkeypatch.setattr(harvest, "normalize_publication_batch", normalize)
    assert asyncio.run(HarvestService(None)._normalize_publications(inputs)) == []
    normalize.assert_not_awaited()
