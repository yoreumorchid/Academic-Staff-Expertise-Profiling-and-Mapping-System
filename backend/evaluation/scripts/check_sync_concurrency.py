"""Local PostgreSQL sync submission check in a disposable, isolated schema.

Run: python -m evaluation.scripts.check_sync_concurrency --run-local
Creates only synthetic identities; never publishes Celery work or calls APIs.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.db.base import Base
from app.db.models import AccountStatus, OrcidProfile, SyncJob, SyncTrigger, User, UserRole
from app.services.harvest import HarvestService


async def run() -> dict:
    settings = get_settings()
    url = make_url(settings.database_url)
    if url.host not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("This check only permits a local PostgreSQL server.")
    schema = "eval_sync_" + uuid4().hex
    assert re.fullmatch(r"eval_sync_[0-9a-f]{32}", schema)
    admin = create_async_engine(settings.database_url)
    engine = create_async_engine(
        settings.database_url,
        execution_options={"schema_translate_map": {None: schema}},
        connect_args={"server_settings": {"search_path": f'{schema},public'}},
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    created = False
    try:
        async with admin.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            created = True
        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: Base.metadata.create_all(
                sync, tables=[User.__table__, OrcidProfile.__table__, SyncJob.__table__]))
        users = []
        async with sessions() as session:
            for index in range(6):
                user = User(full_name=f"Synthetic sync {index}",
                            email=f"synthetic-{index}@example.invalid", password_hash="not-a-login",
                            role=UserRole.ACADEMIC_STAFF, status=AccountStatus.ACTIVE)
                user.orcid_profile = OrcidProfile(orcid_id=f"0000-0000-0000-{index:04}")
                session.add(user)
                users.append(user)
            await session.commit()

        barrier = asyncio.Barrier(5)

        async def submit(user_id, force_race=False):
            async with sessions() as session:
                if force_race:
                    execute = session.execute

                    async def race_execute(statement, *args, **kwargs):
                        result = await execute(statement, *args, **kwargs)
                        if any(column.get("entity") is SyncJob for column in getattr(statement, "column_descriptions", [])):
                            # All five prechecks see no job before any insert.
                            await asyncio.wait_for(barrier.wait(), timeout=15)
                        return result

                    session.execute = race_execute
                try:
                    job = await HarvestService(session).create_job(user_id, trigger=SyncTrigger.MANUAL)
                    return {"status": "queued", "user_id": str(job.user_id)}
                except ConflictError:
                    return {"status": "conflict", "user_id": str(user_id)}

        duplicate = await asyncio.gather(*(submit(users[0].id, True) for _ in range(5)))
        distinct = await asyncio.gather(*(submit(user.id) for user in users[1:]))
        async with sessions() as session:
            count = await session.scalar(select(func.count()).select_from(SyncJob))
        assert sum(r["status"] == "queued" for r in duplicate) == 1, duplicate
        assert sum(r["status"] == "conflict" for r in duplicate) == 4, duplicate
        assert all(r["status"] == "queued" for r in distinct), distinct
        assert len({r["user_id"] for r in distinct}) == 5
        assert count == 6, count
        return {"same_user_submissions": 5, "queued": 1, "conflicts": 4,
                "distinct_user_submissions": 5, "distinct_queued": 5,
                "persisted_jobs": count, "forced_precheck_race": True,
                "scope": "real PostgreSQL create_job; no broker or worker"}
    finally:
        await engine.dispose()
        if created:
            # Only this invocation's random test schema, never public/user tables.
            assert re.fullmatch(r"eval_sync_[0-9a-f]{32}", schema)
            async with admin.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-local", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(asyncio.run(run()), indent=2))
