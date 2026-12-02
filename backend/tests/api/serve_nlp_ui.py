"""Disposable local UI verification harness; never run against real staff data.

From backend: python tests/api/serve_nlp_ui.py --run-local
Serves the built frontend on 127.0.0.1:8011 and uses an isolated real Redis queue,
solo worker and PostgreSQL schema. Authentication and models are test doubles.
Login with any syntactically valid email/password. Include FAIL_NLP in an
abstract to exercise a terminal provider failure. Ctrl+C cleans up test resources.
"""
import argparse
import asyncio
import importlib.util
import sys
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import pytest
import uvicorn
from celery.contrib.testing.worker import start_worker
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.services import harvest, sync_queue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-local", required=True, action="store_true")
    parser.parse_args()
    if urlparse(get_settings().redis_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Only a local Redis broker is permitted")
    spec = importlib.util.spec_from_file_location("nlp_ui_fixtures", Path(__file__).with_name("test_publication_nlp.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    database = module.sessions.__wrapped__()
    sessions = next(database)
    patches = pytest.MonkeyPatch()
    fixture = module.flow.__wrapped__(sessions, patches)
    flow = next(fixture)
    queue = "test_nlp_ui_" + uuid4().hex
    flow.publish.side_effect = lambda *args, **kwargs: flow.real_publish(*args, **kwargs, queue=queue)
    app = flow.client.app
    assets = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if not assets.joinpath("index.html").exists():
        raise ValueError("Build the frontend before starting this harness")

    async def embedding(text):
        await asyncio.sleep(2)
        return [1.0, 0.0]

    async def normalize(phrases, *, abstract):
        if "FAIL_NLP" in abstract:
            raise ExternalServiceError("Synthetic NLP failure: saved abstracts remain pending.",
                                       details={"status_code": 401})
        return flow.normalization.return_value

    patches.setattr(harvest, "embed_text", embedding)
    flow.normalization.side_effect = normalize
    user = dict(id=str(flow.user_id), full_name="Synthetic NLP UI", email="nlp-ui@example.invalid",
                role="academic_staff", status="active", department="Test Department",
                phone_number=None, is_dual_role=False, portfolios=[], orcid_id=None)

    @app.post("/api/v1/auth/login")
    async def login():
        return dict(access_token="synthetic-ui-session", token_type="bearer", user=user, sync_job_id=None)

    @app.get("/api/v1/auth/me")
    async def me():
        return user

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8011, log_level="warning"))

    @app.post("/__test__/stop")
    async def stop():
        server.should_exit = True
        return {"stopping": True}

    app.mount("/assets", StaticFiles(directory=assets / "assets"), name="assets")

    @app.get("/{path:path}")
    async def frontend(path: str):
        return FileResponse(assets / "index.html")

    try:
        with start_worker(sync_queue.celery_app, pool="solo", queues=[queue],
                          perform_ping_check=False, shutdown_timeout=10, loglevel="ERROR"):
            print("Synthetic UI ready: http://127.0.0.1:8011/staff/publications", flush=True)
            server.run()
    finally:
        with sync_queue.celery_app.connection_for_write() as connection:
            connection.channel().queue_delete(queue)
        fixture.close()
        patches.undo()
        database.close()


if __name__ == "__main__":
    main()
