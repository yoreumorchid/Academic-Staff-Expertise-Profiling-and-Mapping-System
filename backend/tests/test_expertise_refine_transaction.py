"""UC-11 must reject an empty profile before committing any edits."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api import routes_profile_expertise as routes
from app.core.exceptions import ValidationFailure
from app.schemas import RefineTagsRequest


@pytest.mark.parametrize("remaining_count", [0, 1])
def test_remove_checks_remaining_before_commit(monkeypatch, remaining_count):
    events = []
    removed = SimpleNamespace(tag_id=uuid4())
    remaining = [object()] * remaining_count
    responses = iter([[], [removed], [], remaining])

    async def execute(statement):
        events.append("query")
        rows = next(responses)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

    async def flush():
        events.append("flush")

    async def commit():
        events.append("commit")

    session = SimpleNamespace(execute=execute, delete=AsyncMock(),
                              flush=flush, commit=AsyncMock(side_effect=commit))
    monkeypatch.setattr(routes, "ensure_user_sync_inactive", AsyncMock())
    monkeypatch.setattr(routes, "expertise_link_to_out", lambda link, *_: "retained")
    monkeypatch.setattr(routes, "load_tag_evidence", AsyncMock(return_value=SimpleNamespace(tags={})))
    remaining[:] = [SimpleNamespace(tag_id=uuid4()) for _ in remaining]
    operation = routes.refine_expertise(
        RefineTagsRequest(remove_tag_ids=[uuid4()]), session,
        SimpleNamespace(id=uuid4()))
    if remaining_count:
        assert asyncio.run(operation) == ["retained"]
        assert events == ["query", "query", "query", "flush", "query", "commit"]
    else:
        with pytest.raises(ValidationFailure, match="at least one"):
            asyncio.run(operation)
        session.commit.assert_not_awaited()
        assert events == ["query", "query", "query", "flush", "query"]
    session.delete.assert_awaited_once_with(removed)
