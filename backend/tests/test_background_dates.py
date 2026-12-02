"""UC-10 nullable dates must survive create, edit and response validation."""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.api.dependencies import get_current_user
from app.db.session import get_session
from app.main import create_app
from app.schemas import AcademicBackgroundCreate, AcademicBackgroundOut, AcademicBackgroundUpdate


DATE_CASES = [
    (None, None),
    ("2020-09-01", None),
    (None, "2024-06-30"),
    ("2020-09-01", "2024-06-30"),
    ("2024-06-30", "2024-06-30"),
]


@pytest.mark.parametrize("schema", [AcademicBackgroundCreate, AcademicBackgroundUpdate, AcademicBackgroundOut])
@pytest.mark.parametrize("start,end", DATE_CASES)
def test_optional_background_dates(schema, start, end):
    record = schema(id=uuid4(), category="education", title="Example qualification",
                    start_date=start, end_date=end)
    assert record.start_date == (date.fromisoformat(start) if start else None)
    assert record.end_date == (date.fromisoformat(end) if end else None)


@pytest.mark.parametrize("schema", [AcademicBackgroundCreate, AcademicBackgroundUpdate])
def test_background_rejects_reversed_dates(schema):
    with pytest.raises(ValidationError, match="end_date must be on or after start_date"):
        schema(category="appointment", title="Lecturer",
               start_date="2024-06-30", end_date="2020-09-01")


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/v1/profile/background"),
    ("PUT", f"/api/v1/profile/background/{uuid4()}"),
])
def test_background_api_reversed_dates_return_validation_error(method, path):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid4())

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.request(method, path, json={
                "category": "appointment", "title": "Lecturer",
                "start_date": "2024-06-30", "end_date": "2020-09-01",
            })
            assert response.status_code == 422, response.text
            errors = response.json()["error"]["details"]["errors"]
            assert "end_date must be on or after start_date" in errors[0]["msg"]

    asyncio.run(exercise())


@pytest.mark.parametrize("start,end", DATE_CASES)
def test_background_api_create_edit_and_reload_nullable_dates(start, end):
    class Session:
        commit = AsyncMock()
        refresh = AsyncMock()

        def add(self, record):
            record.id = uuid4()
            self.record = record

        async def get(self, model, record_id):
            return self.record if self.record.id == record_id else None

        async def execute(self, statement):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [self.record]))

    session = Session()
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    # Keep the same owner across requests, as authentication would in production.
    actor = SimpleNamespace(id=uuid4())
    app.dependency_overrides[get_current_user] = lambda: actor

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            payload = {"category": "appointment", "title": "Lecturer",
                       "start_date": "2020-09-01", "end_date": "2024-06-30"}
            created = await client.post("/api/v1/profile/background", json=payload)
            assert created.status_code == 201, created.text
            record_id = created.json()["id"]
            payload.update(start_date=start, end_date=end)
            updated = await client.put(f"/api/v1/profile/background/{record_id}", json=payload)
            assert updated.status_code == 200, updated.text
            assert updated.json()["start_date"] == start
            assert updated.json()["end_date"] == end
            reloaded = await client.get("/api/v1/profile/background")
            assert reloaded.status_code == 200, reloaded.text
            assert reloaded.json() == [updated.json()]
            # Creating directly with the nullable pair must also work.
            created = await client.post("/api/v1/profile/background", json=payload)
            assert created.status_code == 201, created.text
            assert created.json()["start_date"] == start
            assert created.json()["end_date"] == end

    asyncio.run(exercise())
