"""Subprocess fixture: a real Celery worker stalled with uncommitted data."""
import asyncio
import re
import sys
from pathlib import Path
from uuid import uuid4

# Running this file directly should resolve the backend app without installation.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.models import Publication
from app.db import session as db
from app.services.harvest import HarvestService
from app.tasks import sync
from app.worker import celery_app

schema, queue, marker = sys.argv[1:]
assert re.fullmatch(r"test_sync_recovery_[0-9a-f]{32}", schema)
assert re.fullmatch(r"test_sync_recovery_[0-9a-f]{32}", queue)
celery_app.conf.broker_transport_options = {
    **celery_app.conf.broker_transport_options, "global_keyprefix": queue + ":",
}
engine = create_async_engine(
    get_settings().database_url, poolclass=NullPool,
    execution_options={"schema_translate_map": {None: schema}},
    connect_args={"server_settings": {"search_path": f"{schema},public"}},
)
db.SessionLocal = sync.SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
sync.engine = engine


async def stall(self, user, orcid, job_id):
    self._session.add(Publication(
        id=uuid4(), user_id=user.id, doi=f"10.synthetic-crash/{job_id}",
        title="Uncommitted synthetic publication", abstract_missing=True,
    ))
    await self._session.flush()
    Path(marker).write_text(str(job_id), encoding="utf-8")
    await asyncio.Event().wait()


HarvestService._harvest = stall
celery_app.Worker(pool="solo", concurrency=1, queues=[queue],
                  loglevel="ERROR", without_gossip=True, without_mingle=True).start()
