"""Replay the real sync API/Celery workflow in owned temporary local databases.

prepare freezes a live ORCID/OpenAlex corpus. run previews unless --live is used.
Source/answers remain private. Application accounts/data are never restored.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security import is_valid_orcid
from evaluation.scripts.compare_publication_llms import (
    private_path, read, save, digest, profiles, public_profile, estimate_cost,
)


def normalized_doi(value: str) -> str:
    from app.services.harvest import _normalize_doi
    return _normalize_doi(value)


def text_hash(value: str) -> str:
    return digest(" ".join(value.split()))


def select_corpus(works: list[dict], sample: list[dict] | None, limit: int) -> tuple[list[dict], dict]:
    """Freeze actual retrieved text and deterministic IDs, never synthesize abstracts."""
    from app.services.external_apis import OpenAlexClient
    candidates = {normalized_doi(w["doi"]): w for w in works if w.get("doi")
                  and (OpenAlexClient.reconstruct_abstract(w.get("abstract_inverted_index")) or "").strip()}
    if sample is not None:
        selected = {normalized_doi(r["doi"]): r for r in sample}
        if len(selected) != limit:
            raise ValueError("Sample must contain exactly the requested number of unique DOIs.")
        if set(selected) - candidates.keys():
            raise ValueError("Some selected DOIs no longer have live author abstracts; no corpus silently substituted.")
    else:
        ordered = sorted(candidates, key=lambda d: (-(candidates[d].get("publication_year") or 0), d))[:limit]
        selected = {d: {} for d in ordered}
        if len(selected) != limit:
            raise ValueError("This ORCID/OpenAlex profile has too few nonempty DOI abstracts.")
    keys = ["id", "doi", "title", "publication_year", "primary_location", "host_venue", "abstract_inverted_index"]
    chosen = [{k: candidates[d].get(k) for k in keys} for d in selected]
    ids = {d: str(UUID(selected[d]["publication_id"])) if selected[d].get("publication_id")
           else str(uuid5(NAMESPACE_URL, "nlp-benchmark:" + d)) for d in selected}
    return chosen, ids


async def prepare(args):
    from app.services.external_apis import OpenAlexClient
    if not is_valid_orcid(args.orcid):
        raise ValueError("Invalid ORCID identifier.")
    out = private_path(args.out)
    if out.exists():
        raise ValueError("Use a new snapshot path.")
    client = OpenAlexClient()
    start = perf_counter()
    author = await client.fetch_author_by_orcid(args.orcid)
    if not author:
        raise ValueError("Live OpenAlex author resolution failed; no cached identity substituted.")
    works = await client.fetch_works_by_author(author)
    sample = read(private_path(args.sample)) if args.sample else None
    selected, ids = select_corpus(works, sample, args.limit)
    hashes = {normalized_doi(w["doi"]): text_hash(client.reconstruct_abstract(w["abstract_inverted_index"])) for w in selected}
    changed = sum(hashes[normalized_doi(r["doi"])] != text_hash(r["abstract"]) for r in sample) if sample else None
    save(out, dict(created_at=datetime.now(timezone.utc).isoformat(), orcid=args.orcid,
        author_id=author, total_author_works=len(works), selected_works=selected,
        publication_ids=ids, abstract_hashes=hashes, snapshot_hash=digest(selected),
        abstract_changes_from_previous_sample=changed, preparation_seconds=perf_counter() - start))
    print(json.dumps(dict(snapshot_ready=True, papers=len(selected), author_works=len(works),
                          abstract_changes_from_previous_sample=changed)), flush=True)


def validate_owned_database(name: str, original: str) -> None:
    if not re.fullmatch(r"nlp_perf_[0-9a-f]{32}", name) or name == original:
        raise ValueError("Refusing a database outside the owned benchmark namespace.")


def configure_transport(case: dict):
    from app.worker import celery_app
    cfg = get_settings()
    if make_url(cfg.database_url).database != case["database"]:
        raise ValueError("Worker database differs from the owned benchmark database.")
    validate_owned_database(case["database"], case["application_database"])
    if not re.fullmatch(r"nlpbench_[0-9a-f]{32}:", case["redis_prefix"]):
        raise ValueError("Invalid broker isolation prefix.")
    options = dict(celery_app.conf.broker_transport_options)
    options["global_keyprefix"] = case["redis_prefix"]
    celery_app.conf.update(task_default_queue=case["queue"], broker_transport_options=options)
    return celery_app


async def case_driver(case_path: Path):
    """Real FastAPI routes and broker, with synthetic authentication only here."""
    import httpx
    from fastapi import FastAPI
    from app.api import routes_sync
    from app.api.dependencies import get_current_user
    from app.core.exceptions import register_exception_handlers
    from app.db.models import User, Publication, PublicationAbstract, PublicationTagEvidence, SyncJob
    from app.db.session import SessionLocal, engine, get_session
    from app.services.llm_normalize import publication_pipeline_version
    case = read(case_path)
    configure_transport(case)
    folder = case_path.parent
    async with SessionLocal() as session:
        actor = await session.get(User, UUID(case["user_id"]))
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(routes_sync.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[get_session] = get_session
    env = os.environ.copy()
    env["NLP_BENCHMARK_CASE"] = str(case_path.resolve())
    worker_log = (folder / "worker.log").open("w", encoding="utf-8")
    worker = subprocess.Popen([sys.executable, "-m", "celery", "-A",
        "evaluation.scripts.benchmark_sync_worker:celery_app", "--quiet", "worker",
        "--pool=solo", "--concurrency=1", "--loglevel=WARNING",
        "--queues=" + case["queue"], "--hostname=" + case["queue"] + "@benchmark",
        "--without-gossip", "--without-mingle"], env=env, stdout=worker_log,
        stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    result = dict(profile=case["profile"], configuration=case["configuration"], concurrency=case["concurrency"],
                  corpus_hash=case["snapshot_hash"], jobs=[], authentication="synthetic override; not login/security test")
    startup = perf_counter()
    try:
        while not (folder / "ready.json").exists():
            if worker.poll() is not None or perf_counter() - startup > 90:
                raise RuntimeError("Isolated worker did not become ready; inspect its private log.")
            await asyncio.sleep(.5)
        result["worker_startup_seconds"] = perf_counter() - startup
        print("Isolated worker ready: " + case["profile"], flush=True)
        start = perf_counter()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://benchmark") as api:
            async def submit(nlp_only):
                response = await api.post("/api/v1/sync/me/nlp" if nlp_only else "/api/v1/sync/me")
                if response.status_code != 202:
                    raise RuntimeError("Sync API rejected the isolated submission.")
                job_id = response.json()["id"]
                stage = None
                waited = perf_counter()
                while True:
                    response = await api.get("/api/v1/sync/jobs/" + job_id)
                    response.raise_for_status()
                    job = response.json()
                    if job["progress_stage"] != stage:
                        stage = job["progress_stage"]
                        save(folder / "progress.json", dict(profile=case["profile"], job=len(result["jobs"]) + 1, stage=stage))
                        print(json.dumps(dict(profile=case["profile"], job=len(result["jobs"]) + 1, stage=stage)), flush=True)
                    if job["status"] in {"failed", "succeeded", "no_new_data"}:
                        async with SessionLocal() as session:
                            persisted = await session.get(SyncJob, UUID(job_id))
                            job["queue_seconds"] = (persisted.started_at - persisted.created_at).total_seconds() if persisted.started_at else None
                            job["execution_seconds"] = (persisted.finished_at - persisted.started_at).total_seconds() if persisted.started_at and persisted.finished_at else None
                        return job
                    if worker.poll() is not None or perf_counter() - waited > 1800:
                        raise RuntimeError("Isolated worker stopped or job exceeded the benchmark deadline.")
                    await asyncio.sleep(.5)

            cap = case.get("cap_per_sync", 30)
            for index in range((case["papers"] + cap - 1) // cap):
                job = await submit(index > 0)
                result["jobs"].append(job)
                save(folder / "result.json", result)
                if job["status"] == "failed":
                    break
                if job["abstracts_pending"] == 0:
                    break
            result["initial_flow_seconds"] = perf_counter() - start
            result["status"] = "failed" if result["jobs"][-1]["status"] == "failed" else "succeeded"
            if result["status"] == "succeeded":
                checkpoint = len(read(folder / "trace.json")["llm_calls"])
                unchanged_start = perf_counter()
                result["unchanged_job"] = await submit(False)
                result["unchanged_flow_seconds"] = perf_counter() - unchanged_start
                result["unchanged_llm_calls"] = len(read(folder / "trace.json")["llm_calls"]) - checkpoint
        async with SessionLocal() as session:
            from sqlalchemy import func
            result["counts"] = dict(publications=await session.scalar(select(func.count()).select_from(Publication)),
                completed_abstracts=await session.scalar(select(func.count()).select_from(PublicationAbstract).where(
                    PublicationAbstract.nlp_processed_at.is_not(None), PublicationAbstract.nlp_pipeline_version == publication_pipeline_version())),
                evidence=await session.scalar(select(func.count()).select_from(PublicationTagEvidence)))
        result["trace"] = read(folder / "trace.json")
        result["cost_estimate"] = estimate_cost(result["trace"]["llm_calls"], case["configuration"])
        if result["status"] == "succeeded" and result["counts"]["completed_abstracts"] != case["papers"]:
            raise RuntimeError("Capped success did not complete the frozen corpus.")
        save(folder / "result.json", result)
        print(json.dumps(dict(profile=case["profile"], status=result["status"],
                              seconds=result["initial_flow_seconds"], completed=result["counts"]["completed_abstracts"])), flush=True)
    except Exception as exc:
        result.update(status="driver_failed", error_type=type(exc).__name__)
        save(folder / "result.json", result)
        raise
    finally:
        if worker.poll() is None:
            configure_transport(case).control.broadcast("shutdown", destination=[case["queue"] + "@benchmark"])
            try:
                await asyncio.to_thread(worker.wait, timeout=15)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    await asyncio.to_thread(subprocess.run, ["taskkill", "/PID", str(worker.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                else:
                    worker.kill()
                await asyncio.to_thread(worker.wait)
        worker_log.close()
        await engine.dispose()


async def run(args):
    from app.db.base import Base
    from app.db.models import (User, OrcidProfile, Publication, PublicationAbstract, ExpertiseTag,
        UserExpertiseTag, PublicationTagEvidence, UserTagDismissal, SyncJob, AccountStatus, UserRole)
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from redis import Redis
    snapshot = read(private_path(args.snapshot))
    if digest(snapshot["selected_works"]) != snapshot["snapshot_hash"]:
        raise ValueError("Snapshot changed.")
    cfg = get_settings()
    url = make_url(cfg.database_url)
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("This harness only supports an explicitly local PostgreSQL server.")
    configs = profiles()
    selected = args.profiles.split(",")
    if any(n not in configs or not configs[n]["api_key"] for n in selected):
        raise ValueError("Unknown profile or missing local API key.")
    print(json.dumps(dict(profiles={n: public_profile(configs[n]) for n in selected}, papers=len(snapshot["selected_works"]),
                          concurrency=args.concurrency, cap_per_sync=args.cap_per_sync, live=args.live)), flush=True)
    if not args.live:
        return
    out = private_path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    admin = create_async_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        for name in selected:
            token = uuid4().hex
            database = "nlp_perf_" + token
            validate_owned_database(database, url.database)
            folder = out / name
            folder.mkdir()
            user_id = uuid4()
            p = configs[name]
            case = dict(profile=name, configuration=public_profile(p), concurrency=args.concurrency,
                database=database, application_database=url.database, queue="nlpbench_" + token,
                redis_prefix="nlpbench_" + token + ":", user_id=str(user_id),
                papers=len(snapshot["selected_works"]), snapshot_hash=snapshot["snapshot_hash"],
                snapshot_path=str(private_path(args.snapshot)), cap_per_sync=args.cap_per_sync,
                max_normalization_attempts=120)
            save(folder / "case.json", case)
            created = False
            try:
                async with admin.connect() as connection:
                    await connection.execute(text(f'CREATE DATABASE "{database}"'))
                    created = True
                db_url = url.set(database=database)
                temporary = create_async_engine(db_url, poolclass=NullPool)
                try:
                    async with temporary.begin() as connection:
                        await connection.run_sync(lambda c: Base.metadata.create_all(c, tables=[
                            m.__table__ for m in [User, OrcidProfile, Publication, PublicationAbstract,
                            ExpertiseTag, UserExpertiseTag, PublicationTagEvidence, UserTagDismissal, SyncJob]]))
                    sessions = async_sessionmaker(temporary, expire_on_commit=False)
                    async with sessions() as session:
                        session.add(User(id=user_id, full_name="Synthetic isolated sync benchmark",
                            email=f"benchmark-{token}@example.invalid", password_hash="not-a-login",
                            role=UserRole.ACADEMIC_STAFF, status=AccountStatus.ACTIVE))
                        await session.flush()
                        session.add(OrcidProfile(user_id=user_id, orcid_id=snapshot["orcid"], openalex_author_id=None))
                        await session.commit()
                finally:
                    await temporary.dispose()
                env = os.environ.copy()
                env.update(DATABASE_URL=db_url.render_as_string(hide_password=False),
                    APP_DEBUG="false", APP_LOG_LEVEL="WARNING",
                    NLP_MODELS_LOCAL_ONLY="true", HF_HUB_OFFLINE="1",
                    LLM_PROVIDER=p["provider"], LLM_MODEL=p["model"], LLM_API_KEY=p["api_key"],
                    LLM_API_BASE=p["api_base"] or "", NLP_LLM_CONCURRENCY=str(args.concurrency),
                    NLP_LLM_THINKING=p["thinking"], NLP_LLM_JSON_OUTPUT="true", NLP_EVIDENCE_PROTOCOL="indexed",
                    MAX_PUBLICATIONS_PER_SYNC=str(args.cap_per_sync))
                child = subprocess.Popen([sys.executable, "-m", "evaluation.scripts.benchmark_sync_flow", "_case", "--case", str((folder / "case.json").resolve())],
                    env=env, stdout=sys.stdout, stderr=sys.stderr,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                try:
                    code = await asyncio.to_thread(child.wait)
                finally:
                    if child.poll() is None:
                        child.terminate()
                        await asyncio.to_thread(child.wait)
                if code:
                    print(json.dumps(dict(profile=name, driver_exit_code=code)), flush=True)
            finally:
                if created:
                    validate_owned_database(database, url.database)
                    async with admin.connect() as connection:
                        await connection.execute(text(f'DROP DATABASE "{database}"'))
                r = Redis.from_url(cfg.redis_url, socket_timeout=5)
                try:
                    keys = list(r.scan_iter(match=case["redis_prefix"] + "*"))
                    if keys:
                        r.delete(*keys)
                finally:
                    r.close()
                save(folder / "cleanup.json", dict(database_removed=created, broker_namespace_removed=True))
    finally:
        await admin.dispose()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("--orcid", required=True)
    a.add_argument("--sample")
    a.add_argument("--limit", type=int, default=100)
    a.add_argument("--out", required=True)
    a = sub.add_parser("run")
    a.add_argument("--snapshot", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--profiles", default="openai_sol_low_json,gemini_flash38_low_json")
    a.add_argument("--concurrency", type=int, choices=range(1, 13), default=8)
    a.add_argument("--cap-per-sync", type=int, choices=range(1, 31), default=30)
    a.add_argument("--live", action="store_true")
    a = sub.add_parser("_case", help=argparse.SUPPRESS)
    a.add_argument("--case", required=True)
    args = p.parse_args()
    if args.command == "_case":
        asyncio.run(case_driver(private_path(args.case)))
    else:
        asyncio.run({"prepare": prepare, "run": run}[args.command](args))


if __name__ == "__main__":
    main()
