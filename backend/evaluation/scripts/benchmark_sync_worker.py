"""Instrumentation entry point for an owned, isolated real sync Celery worker."""
import logging
import os
import re
from pathlib import Path
from time import perf_counter
from uuid import UUID

from celery.signals import worker_ready
from sqlalchemy import event

from evaluation.scripts.benchmark_sync_flow import configure_transport, normalized_doi, text_hash
from evaluation.scripts.compare_publication_llms import private_path, read, save, digest
from app.services import harvest, llm_normalize as nlp
from app.services.external_apis import OpenAlexClient
from app.services.llm import get_chat_llm
from app.db.models import Publication
from app.core.exceptions import ExternalServiceError

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
case_path = private_path(os.environ["NLP_BENCHMARK_CASE"])
case = read(case_path)
celery_app = configure_transport(case)
folder = case_path.parent
snapshot = read(private_path(case["snapshot_path"]))
trace = dict(stages=[], llm_calls=[], fetches=[], nlp_inputs=[])


def checkpoint():
    save(folder / "trace.json", trace)


class CaptureStages(logging.Handler):
    def emit(self, record):
        message = record.getMessage()
        if message.startswith("sync_stage "):
            trace["stages"].append(dict(re.findall(r"(\w+)=([^ ]+)", message)))
            checkpoint()


logger = logging.getLogger(harvest.__name__)
logger.setLevel(logging.INFO)
logger.addHandler(CaptureStages())
checkpoint()


class FrozenWorkloadClient(OpenAlexClient):
    """Real network calls, then an explicit fixed-corpus selection for comparison."""
    async def fetch_works_by_author(self, author_id, **kwargs):
        started = perf_counter()
        works = await super().fetch_works_by_author(author_id, **kwargs)
        selected = {normalized_doi(w["doi"]): w for w in works if w.get("doi")
                    and normalized_doi(w["doi"]) in snapshot["publication_ids"]}
        if set(selected) != set(snapshot["publication_ids"]):
            raise ExternalServiceError("Live author corpus changed; comparison stopped.", details={"status_code": 400})
        if any(text_hash(self.reconstruct_abstract(w.get("abstract_inverted_index")) or "") != snapshot["abstract_hashes"][doi]
               for doi, w in selected.items()):
            raise ExternalServiceError("Live abstract text changed; prepare a new frozen comparison.", details={"status_code": 400})
        trace["fetches"].append(dict(seconds=perf_counter() - started, returned=len(works), selected=len(selected)))
        checkpoint()
        return list(selected.values())


harvest.OpenAlexClient = FrozenWorkloadClient


@event.listens_for(Publication, "before_insert")
def fixed_publication_id(mapper, connection, target):
    """Keep production's UUID tie-break and LLM IDs identical across trial DBs."""
    target.id = UUID(snapshot["publication_ids"][normalized_doi(target.doi)])


real_normalize = harvest.normalize_publication_batch
trace["sdk_max_retries"] = get_chat_llm().max_retries


async def measured_normalize(papers):
    if len(trace["llm_calls"]) >= case.get("max_normalization_attempts", case.get("max_llm_requests", 120)):
        raise ExternalServiceError("Benchmark provider request budget exhausted.", details={"status_code": 400})
    record = dict(paper_ids=[str(p.publication_id) for p in papers])
    trace["llm_calls"].append(record)
    trace["nlp_inputs"].extend(dict(publication_id=str(p.publication_id), abstract_sha256=text_hash(p.abstract),
                                    candidate_sha256=digest(p.phrases)) for p in papers)

    class Capture:
        async def ainvoke(self, prompt, **kwargs):
            record["prompt_sha256"] = digest(prompt)
            response = await get_chat_llm().ainvoke(prompt, **kwargs)
            metadata = response.response_metadata or {}
            record.update(content=response.content, usage=response.usage_metadata or {},
                          response_model=metadata.get("model_name"), finish_reason=metadata.get("finish_reason"))
            return response

    started = perf_counter()
    try:
        output = await real_normalize(papers, client=Capture(), protocol="indexed",
                                     request_options=nlp.publication_request_options())
        record.update(status="validated", predictions=[r.model_dump(mode="json") for r in output])
        return output
    except Exception as exc:
        record.update(status="failed", error_type=type(exc).__name__,
                      error_category=getattr(exc, "details", {}).get("validation_stage", "provider"))
        raise
    finally:
        record["seconds"] = perf_counter() - started
        checkpoint()


harvest.normalize_publication_batch = measured_normalize


@worker_ready.connect(weak=False)
def ready(**kwargs):
    save(folder / "ready.json", {"ready": True})
