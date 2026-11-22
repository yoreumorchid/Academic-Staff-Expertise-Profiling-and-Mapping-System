"""Regression for keyless cursor-page failure on prolific author profiles."""
import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.core.exceptions import ExternalServiceError
from app.services import external_apis


def client_for(monkeypatch, count, *, fail_page=None, key=None):
    calls = []
    original_client = httpx.AsyncClient
    monkeypatch.setattr(external_apis, "get_settings", lambda: SimpleNamespace(
        openalex_api_base="https://api.openalex.org", openalex_api_key=key,
        openalex_mailto=None))

    def respond(request):
        params = request.url.params
        calls.append(dict(params))
        assert "cursor" not in params
        assert params["per_page"] == "100"
        assert params["filter"] == "authorships.author.id:A1"
        page = int(params["page"])
        if page == fail_page:
            return httpx.Response(401, json={"error": "test authorization failure"})
        start = (page - 1) * 100
        return httpx.Response(200, json={"meta": {"count": count},
            "results": [{"id": f"W{i}"} for i in range(start, min(start + 100, count))]})

    monkeypatch.setattr(external_apis.httpx, "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs))
    return external_apis.OpenAlexClient(), calls


@pytest.mark.parametrize("count,cap,pages", [(233,1000,3), (100,1000,1),
    (0,1000,1), (233,150,2), (233,17,1), (233,0,0)])
def test_keyless_complete_pages_and_exact_cap(monkeypatch, count, cap, pages):
    client, calls = client_for(monkeypatch, count)
    result = asyncio.run(client.fetch_works_by_author("A1", max_works=cap))
    assert [w["id"] for w in result] == [f"W{i}" for i in range(min(count, cap))]
    assert len(calls) == pages
    assert all("api_key" not in c for c in calls)


def test_later_page_failure_does_not_return_partial_bibliography(monkeypatch):
    client, calls = client_for(monkeypatch, 233, fail_page=2)
    with pytest.raises(ExternalServiceError) as exc:
        asyncio.run(client.fetch_works_by_author("A1"))
    assert exc.value.details["status_code"] == 401
    assert len(calls) == 2  # permanent authorization failures are not retried


def test_optional_key_preserved_and_basic_paging_limit_explicit(monkeypatch):
    client, calls = client_for(monkeypatch, 1, key="synthetic-test-key")
    asyncio.run(client.fetch_works_by_author("A1"))
    assert calls[0]["api_key"] == "synthetic-test-key"
    with pytest.raises(ValueError, match="10,000"):
        asyncio.run(client.fetch_works_by_author("A1", max_works=10_001))
    assert len(calls) == 1
