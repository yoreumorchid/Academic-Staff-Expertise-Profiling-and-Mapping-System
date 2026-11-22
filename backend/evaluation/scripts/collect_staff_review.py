"""Fresh, file-only staff-tag pilot; never read or write application records.

Run from backend: python -m evaluation.scripts.collect_staff_review
  --participants evaluation/private/2026-11-14/participants.json
  --out evaluation/private/2026-11-14/run

Reuses the harvest service's extraction and normalization only. Records every
paper and batch duration, failures, source snapshots and code hashes. Existing
output directories are rejected so later tuning cannot overwrite the baseline.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import logging
import platform
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from app.core.config import get_settings
from app.services import harvest, nlp_pipeline, llm_normalize
from app.services.external_apis import OpenAlexClient


def save(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class NoDatabase:
    def __getattr__(self, name):
        raise RuntimeError("This evaluation must not access a database session")


async def run(participants: Path, out: Path) -> None:
    people = json.loads(participants.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=False)
    settings = get_settings()
    if not settings.llm_api_key:
        raise RuntimeError("An LLM key is required for the full-pipeline pilot")
    logging.disable(logging.CRITICAL)  # external exceptions may contain URLs/keys
    save(out / "participants.json", people)
    started = perf_counter()
    metadata = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(), "platform": platform.platform(),
        "scibert_model": settings.scibert_model, "llm_model": settings.llm_model,
        "temperature": settings.llm_temperature,
        "max_publications": settings.max_publications_per_sync,
        "top_k": 15, "candidate_cap": 300, "batch_size": 50,
        "abstract_context_chars": 4000,
        "llm_batch_timeout_seconds": 180,
        "selection": "Fresh OpenAlex author works, DOI deduplication, descending year, first N nonempty abstracts; source-order ties retained, as in harvest",
        "database_access": False, "concurrency": 1,
        "scope": "Extraction and normalization pilot; excludes queue wait, embeddings and database persistence",
        "versions": {p: importlib.metadata.version(p) for p in ["torch", "transformers", "httpx", "langchain-openai"]},
        "code_sha256": {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in [
            "app/services/harvest.py", "app/services/nlp_pipeline.py",
            "app/services/llm_normalize.py", "app/services/llm.py",
            "app/services/external_apis.py"]},
    }
    save(out / "run.json", metadata)
    print("Loading SciBERT once", flush=True)
    t = perf_counter()
    tokenizer, model = await asyncio.to_thread(nlp_pipeline._load_pipeline)
    metadata["model_load_seconds"] = perf_counter() - t
    metadata["model_revision"] = getattr(model.config, "_commit_hash", None)
    metadata["torch_threads"] = __import__("torch").get_num_threads()
    metadata["device"] = str(next(model.parameters()).device)
    save(out / "run.json", metadata)
    api = OpenAlexClient()
    service = harvest.HarvestService(NoDatabase())
    original_extract, original_normalize = harvest.extract_keywords, harvest.normalize_keywords
    summaries = []
    for person in people:
        pid = person["id"]
        person_out = out / pid
        person_out.mkdir()
        result = {"participant_id": pid, "status": "running", "papers": [], "batches": []}
        begin = perf_counter()
        print(pid, "fetching fresh publications", flush=True)
        try:
            t = perf_counter()
            author = await api.fetch_author_by_orcid(person["orcid"])
            if not author:
                raise ValueError("No author resolved; manual identity review required")
            works = await api.fetch_works_by_author(author)
            result["fetch_seconds"] = perf_counter() - t
            result["author_id"] = author
            result["fetched_count"] = len(works)
            result["retrieved_at_utc"] = datetime.now(timezone.utc).isoformat()
            save(person_out / "openalex_works.json", works)
            works.sort(key=lambda w: w.get("publication_year") or 0, reverse=True)
            by_doi = {harvest._normalize_doi(w["doi"]): w for w in works if w.get("doi")}
            selected = []
            for doi, w in by_doi.items():
                abstract = api.reconstruct_abstract(w.get("abstract_inverted_index"))
                if abstract:
                    selected.append({"doi": doi, "id": w["id"], "title": w.get("title"),
                                     "year": w.get("publication_year"), "abstract": abstract})
            result["doi_count"] = len(by_doi)
            result["available_abstract_count"] = len(selected)
            selected = selected[:settings.max_publications_per_sync]
            result["selected"] = selected
            save(person_out / "result.json", result)
            if not selected:
                raise ValueError("No abstracts available")
            async def timed_extract(text, *, top_k):
                t0 = perf_counter()
                record = {"paper_index": len(result["papers"]) + 1}
                try:
                    value = await original_extract(text, top_k=top_k)
                    record["keywords"] = value
                    record["status"] = "succeeded"
                    return value
                except Exception as exc:
                    record.update(status="failed", error_type=type(exc).__name__)
                    raise
                finally:
                    record["seconds"] = perf_counter() - t0
                    result["papers"].append(record)
                    print(pid, "paper", len(result["papers"]), "of", len(selected), flush=True)
            async def timed_normalize(phrases, *, abstract):
                t0 = perf_counter()
                record = {"phrases": phrases, "abstract_context": abstract[:4000]}
                record["prompt"] = llm_normalize._PROMPT_TEMPLATE.format(
                    abstract=abstract[:4000], phrases="\n".join(f"- {p}" for p in phrases[:80]))
                try:
                    value = await asyncio.wait_for(
                        original_normalize(phrases, abstract=abstract), timeout=180
                    )
                    record.update(status="succeeded", tags=[v.model_dump() for v in value])
                    return value
                except Exception as exc:
                    record.update(status="failed", error_type=type(exc).__name__)
                    raise
                finally:
                    record["seconds"] = perf_counter() - t0
                    result["batches"].append(record)
                    save(person_out / "result.json", result)
            harvest.extract_keywords, harvest.normalize_keywords = timed_extract, timed_normalize
            abstracts = [w["abstract"] for w in selected]
            t = perf_counter()
            phrases = await service._extract_candidate_phrases(abstracts)
            result["extract_seconds"] = perf_counter() - t
            result["candidates"] = phrases
            print(pid, "normalizing", len(phrases), "candidates", flush=True)
            t = perf_counter()
            tags = await service._normalize_in_batches(phrases, abstracts)
            result["normalize_seconds"] = perf_counter() - t
            result["tags"] = [v.model_dump() for v in tags]
            failed = any(x["status"] == "failed" for x in result["papers"] + result["batches"])
            result["status"] = "partial" if failed else ("succeeded" if tags else "no_tags")
        except Exception as exc:
            result.update(status="failed", error_type=type(exc).__name__)
        finally:
            harvest.extract_keywords, harvest.normalize_keywords = original_extract, original_normalize
            result["total_seconds"] = perf_counter() - begin
            save(person_out / "result.json", result)
            summaries.append({k: result.get(k) for k in ["participant_id", "status", "fetched_count",
                "available_abstract_count", "fetch_seconds", "extract_seconds", "normalize_seconds", "total_seconds"]})
            save(out / "summary.json", summaries)
            print(pid, result["status"], len(result.get("tags", [])), "tags", flush=True)
    metadata["total_seconds"] = perf_counter() - started
    metadata["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    save(out / "run.json", metadata)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--participants", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args.participants, args.out))
