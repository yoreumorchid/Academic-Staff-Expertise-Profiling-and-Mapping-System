"""Registration conflicts identify the field, including concurrent insert races."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.exc import IntegrityError
from app.services.auth import AuthService
from app.core.exceptions import ConflictError
from app.db.models import UserRole

@pytest.mark.parametrize('scenario,field', [('email','email'), ('orcid','orcid_id'), ('flush_race','email'), ('commit_race','orcid_id'), ('unknown',None)])
def test_registration_conflicts(monkeypatch, scenario, field):
    session = SimpleNamespace(add=Mock(), flush=AsyncMock(), commit=AsyncMock(), rollback=AsyncMock(), execute=AsyncMock())
    service = AuthService(session)
    service._load_user_by_email = AsyncMock(side_effect=[object()] if scenario == 'email' else [None, object() if scenario == 'flush_race' else None])
    results = [object()] if scenario == 'orcid' else [None, object() if scenario == 'commit_race' else None]
    session.execute.side_effect = [SimpleNamespace(scalar_one_or_none=lambda value=value: value) for value in results]
    monkeypatch.setattr('app.services.auth.hash_password', lambda value: 'test-hash')
    failure = IntegrityError('insert', {}, Exception('constraint'))
    if scenario == 'flush_race': session.flush.side_effect = failure
    if scenario in ('commit_race', 'unknown'): session.commit.side_effect = failure
    payload = SimpleNamespace(email='test@um.edu.my', full_name='TEST', password='not-a-real-password', role=UserRole.ACADEMIC_STAFF, department='Software Engineering', phone_number=None, orcid_id='0000-0002-1825-0097', portfolio=None)
    with pytest.raises(ConflictError) as caught:
        asyncio.run(service.register(payload))
    assert caught.value.details.get('field') == field
    assert 'due to a conflict' not in caught.value.message
    assert session.rollback.await_count == (1 if scenario in ('flush_race', 'commit_race', 'unknown') else 0)
