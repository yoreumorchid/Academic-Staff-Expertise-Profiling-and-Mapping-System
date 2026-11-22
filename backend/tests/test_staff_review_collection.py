"""File-only collection keeps incomplete runs distinguishable from valid output."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from evaluation.scripts import collect_staff_review as collector


@pytest.mark.parametrize("fail_normalization", [False, True])
def test_collects_fresh_input_and_records_batch_failure(tmp_path, monkeypatch, fail_normalization):
    settings = SimpleNamespace(llm_api_key="test-only", scibert_model="test-model",
                               llm_model="test-llm", llm_temperature=0,
                               max_publications_per_sync=1)
    monkeypatch.setattr(collector, "get_settings", lambda: settings)
    monkeypatch.setattr(collector.logging, "disable", lambda *_: None)
    monkeypatch.setattr(collector.nlp_pipeline, "_load_pipeline", lambda: (
        None, SimpleNamespace(config=SimpleNamespace(_commit_hash="test"),
                              parameters=lambda: iter([SimpleNamespace(device="cpu")]))))

    class FakeAPI:
        async def fetch_author_by_orcid(self, orcid):
            return "A1"

        async def fetch_works_by_author(self, author):
            return [{"id": "W1", "doi": "https://doi.org/10.0000/a", "title": "New",
                     "publication_year": 2026, "abstract_inverted_index": {"Fresh": [0]}}]

        reconstruct_abstract = staticmethod(lambda index: "Fresh abstract")

    async def extract(text, *, top_k):
        assert text == "Fresh abstract"
        return [("fresh", 0.9)]

    async def normalize(phrases, *, abstract):
        if fail_normalization:
            raise RuntimeError("Simulated provider failure")
        return [collector.llm_normalize.NormalizedTag(canonical_label="Fresh tag")]

    monkeypatch.setattr(collector, "OpenAlexClient", FakeAPI)
    monkeypatch.setattr(collector.harvest, "extract_keywords", extract)
    monkeypatch.setattr(collector.harvest, "normalize_keywords", normalize)
    manifest = tmp_path / "people.json"
    manifest.write_text(json.dumps([{"id": "P01", "orcid": "0000-0002-1825-0097"}]))
    out = tmp_path / "run"
    asyncio.run(collector.run(manifest, out))
    result = json.loads((out / "P01" / "result.json").read_text(encoding="utf-8"))
    assert result["selected"][0]["abstract"] == "Fresh abstract"
    assert result["status"] == ("partial" if fail_normalization else "succeeded")
    assert result["batches"][0]["status"] == ("failed" if fail_normalization else "succeeded")
    assert result["batches"][0]["seconds"] >= 0
    assert collector.harvest.normalize_keywords is normalize
    assert collector.harvest.extract_keywords is extract
    with pytest.raises(RuntimeError, match="database"):
        collector.NoDatabase().execute
