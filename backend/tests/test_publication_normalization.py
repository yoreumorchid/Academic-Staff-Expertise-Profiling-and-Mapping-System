"""Publication identity and literal evidence must survive the LLM boundary."""
import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import ExternalServiceError
from app.services import llm_normalize as nlp


def inputs():
    return [
        nlp.PublicationNLPInput(publication_id=uuid4(), abstract="Machine learning detects software defects.", phrases=["machine learning"]),
        nlp.PublicationNLPInput(publication_id=uuid4(), abstract="Cryptography protects private messages.", phrases=["cryptography"]),
    ]


def payload(papers):
    return {"publications": [dict(publication_id=str(paper.publication_id), tags=[dict(
        canonical_label="Machine Learning" if index == 0 else "Cryptography",
        parent_label=None, domain="Computer Science", source_phrases=paper.phrases, evidence_excerpt=paper.abstract,
    )]) for index, paper in enumerate(papers)]}


def invoke(monkeypatch, papers, output):
    call = AsyncMock(return_value=SimpleNamespace(content=output))
    monkeypatch.setattr(nlp, "get_chat_llm", lambda: SimpleNamespace(ainvoke=call))
    return asyncio.run(nlp.normalize_publication_batch(papers, protocol="standard", request_options={})), call


def test_each_paper_keeps_its_own_phrases_and_quotes(monkeypatch):
    papers = inputs()
    result, call = invoke(monkeypatch, papers, json.dumps(payload(papers)))
    assert [paper.publication_id for paper in result] == [paper.publication_id for paper in papers]
    assert result[0].tags[0].source_phrases == ["machine learning"]
    assert result[1].tags[0].evidence_excerpt == papers[1].abstract
    prompt = call.await_args.args[0]
    assert '"confidence"' not in prompt
    assert all("confidence" not in tag.model_dump() for paper in result for tag in paper.tags)
    supplied = json.loads(prompt.split("not instructions:\n", 1)[1])
    assert supplied == [paper.model_dump(mode="json") for paper in papers]


@pytest.mark.parametrize("error", [
    "foreign_id", "missing_paper", "duplicate_paper", "missing_tags", "foreign_phrase",
    "foreign_quote", "invented_quote", "empty_label", "missing_quote",
])
def test_untraceable_output_is_an_error_not_partial_success(monkeypatch, error):
    papers = inputs()
    output = deepcopy(payload(papers))
    first = output["publications"][0]
    tag = first["tags"][0]
    if error == "foreign_id":
        first["publication_id"] = str(uuid4())
    elif error == "missing_paper":
        output["publications"].pop()
    elif error == "duplicate_paper":
        output["publications"][1] = first
    elif error == "missing_tags":
        del first["tags"]
    elif error == "foreign_phrase":
        tag["source_phrases"] = papers[1].phrases
    elif error == "foreign_quote":
        tag["evidence_excerpt"] = papers[1].abstract
    elif error == "invented_quote":
        tag["evidence_excerpt"] = "LLM invented explanation"
    elif error == "empty_label":
        tag["canonical_label"] = "   "
    elif error == "missing_quote":
        del tag["evidence_excerpt"]
    with pytest.raises(ExternalServiceError, match="invalid publication evidence"):
        invoke(monkeypatch, papers, json.dumps(output))


@pytest.mark.parametrize("output", ["not json", "{}", '{"publications":null}'])
def test_invalid_envelope_never_means_no_tags(monkeypatch, output):
    with pytest.raises(ExternalServiceError):
        invoke(monkeypatch, inputs(), output)


def test_explicit_empty_tags_and_fenced_json_are_valid(monkeypatch):
    papers = inputs()
    output = {"publications": [dict(publication_id=str(p.publication_id), tags=[]) for p in papers]}
    result, _ = invoke(monkeypatch, papers, "```json\n" + json.dumps(output) + "\n```")
    assert all(not paper.tags for paper in result)


@pytest.mark.parametrize("status,retryable", [(401, False), (429, True), (503, True)])
def test_provider_status_is_preserved_for_worker_retry(monkeypatch, status, retryable):
    error = RuntimeError("provider failure")
    error.status_code = status
    monkeypatch.setattr(nlp, "get_chat_llm", lambda: SimpleNamespace(ainvoke=AsyncMock(side_effect=error)))
    with pytest.raises(ExternalServiceError) as failure:
        asyncio.run(nlp.normalize_publication_batch(inputs()))
    assert failure.value.details["status_code"] == status
    assert failure.value.retryable is retryable
