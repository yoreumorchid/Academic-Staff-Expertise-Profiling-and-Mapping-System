"""Private, resumable comparisons using the production publication NLP boundary.

No database access or production configuration changes. Run --help for commands.
Only --live permits billable requests. Raw final answers are private; reasoning
content and credentials are never saved. Gold labels must come from humans.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import html
import importlib.metadata
import json
import random
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from threading import RLock
from time import perf_counter, sleep
from uuid import UUID, NAMESPACE_URL, uuid5

from dotenv import dotenv_values
from langchain_openai import ChatOpenAI

from app.core.config import get_settings
from app.services import llm_normalize as nlp
from app.services.nlp_pipeline import extract_keywords
from evaluation.scripts._common import canonicalise
from evaluation.scripts.tag_metrics import maximum_matches, summarize_counts

PRIVATE = Path(__file__).resolve().parents[1] / "private"
RUNNER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
EXPERIMENT_MAX_CONCURRENCY = 12
_SAVE_LOCK = RLock()


def private_path(value: str | Path) -> Path:
    path = Path(value).resolve()
    if not path.is_relative_to(PRIVATE.resolve()):
        raise ValueError("Experiment files must stay inside backend/evaluation/private.")
    return path


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(path: Path, value) -> None:
    with _SAVE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
        for attempt in range(5):
            try:
                temp.replace(path)
                break
            except PermissionError as exc:
                # Windows readers/indexers can briefly deny atomic replacement.
                # Retry the local write only; never repeat a paid model request.
                if getattr(exc, "winerror", None) not in {5, 32} or attempt == 4:
                    raise
                sleep(.02 * (attempt + 1))


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def profiles() -> dict:
    """Read local credentials without changing .env, environment, or factories."""
    cfg = get_settings()
    env = dotenv_values(Path(__file__).resolve().parents[2] / ".env.eval")
    # The application may now use Gemini; never send its credentials to DeepSeek.
    legacy_deepseek = str(getattr(cfg, "llm_model", "")).startswith("deepseek")
    base = {"provider": "deepseek", "model": env.get("DEEPSEEK_MODEL") or (cfg.llm_model if legacy_deepseek else "deepseek-flash"),
            "api_base": env.get("DEEPSEEK_API_BASE") or (cfg.llm_api_base if legacy_deepseek else "https://api.deepseek.com/v1"),
            "api_key": env.get("DEEPSEEK_API_KEY") or (cfg.llm_api_key if legacy_deepseek else None)}
    values = {}
    for name, thinking, json_mode in [
        ("deepseek_high_plain", "high", False), ("deepseek_high_json", "high", True),
        ("deepseek_low_json", "low", True), ("deepseek_off_json", "off", True),
    ]:
        values[name] = dict(base, thinking=thinking, json_mode=json_mode)
    values["openai_json"] = dict(provider="openai", model=env.get("OPENAI_MODEL") or "gpt-6.2-sol",
        api_base=env.get("OPENAI_API_BASE") or "https://api.openai.com/v1",
        api_key=env.get("OPENAI_API_KEY"), thinking="provider_default", json_mode=True)
    if values["openai_json"]["model"] in {"gpt-6-luna", "gpt-6.2-sol"}:
        values["openai_json"]["temperature"] = None
    values["openai_legacy_mini_json"] = dict(values["openai_json"], model="gpt-4o-mini",
        thinking="provider_default", temperature=getattr(cfg, "llm_temperature", .1))
    # Explicit candidates, independent of the locally configured baseline model.
    for effort in ["off", "low", "high"]:
        values[f"openai_luna_{effort}_json"] = dict(values["openai_json"],
            model="gpt-6-luna", thinking=effort)
        if effort == "off":
            values[f"openai_luna_{effort}_json"].pop("temperature", None)
        else:
            # Verified API 400: custom temperature is unsupported with reasoning.
            values[f"openai_luna_{effort}_json"]["temperature"] = None
    values["gemini_json"] = dict(provider="gemini", model=env.get("GEMINI_MODEL") or "gemini-3.5-flash-lite",
        api_base="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key=env.get("GEMINI_API_KEY"), thinking="provider_default", json_mode=True)
    for effort in ["minimal", "low", "high"]:
        values[f"gemini_{effort}_json"] = dict(values["gemini_json"], thinking=effort)
    # Quality-oriented candidates for the faculty deployment, not just small models.
    for effort in ["low", "high"]:
        values[f"openai_sol_{effort}_json"] = dict(values["openai_json"],
            model="gpt-6.2-sol", thinking=effort, temperature=None)
        values[f"gemini_flash38_{effort}_json"] = dict(values["gemini_json"],
            model="gemini-3.8-flash", thinking=effort)
        values[f"deepseek_pro_{effort}_json"] = dict(base,
            model="deepseek-v4-pro", thinking=effort, json_mode=True)
    return values


def public_profile(profile: dict) -> dict:
    return {k: v for k, v in profile.items() if k != "api_key"}


def request_options(profile: dict) -> dict:
    options = {"response_format": {"type": "json_object"}} if profile["json_mode"] else {}
    if profile["provider"] == "deepseek":
        options["extra_body"] = {"thinking": {"type": "disabled" if profile["thinking"] == "off" else "enabled"}}
        if profile["thinking"] != "off":
            options["reasoning_effort"] = profile["thinking"]
    elif profile["provider"] == "gemini" and profile["thinking"] != "provider_default":
        options["reasoning_effort"] = profile["thinking"]
    elif (profile["provider"] == "openai" and profile["model"] in {"gpt-6-luna", "gpt-6.2-sol"}
          and profile["thinking"] != "provider_default"):
        options["reasoning_effort"] = "none" if profile["thinking"] == "off" else profile["thinking"]
    return options


def estimate_cost(records: list[dict], profile: dict) -> dict:
    """Dated standard API estimates, including failed outputs; never an invoice.

    DeepSeek output usage includes reasoning; do not add it again. Gemini's
    compatibility API can exclude thoughts from completion_tokens while keeping
    them in total_tokens. Include total-input as output in this text-only task,
    explicitly recording that accounting inference.
    DeepSeek ranges cover peak/off-peak prices and unknown cache use. Gemini
    assumes uncached paid-tier standard inference, with no credits/discounts.
    """
    result = dict(currency="USD", price_date="2026-12-03", invoice=False)
    if any(not r.get("usage") or any(r["usage"].get(k) is None for k in ["input_tokens", "output_tokens"]) for r in records) or not records:
        return dict(result, status="incomplete_usage", low=None, high=None)
    input_tokens = sum(r["usage"]["input_tokens"] for r in records)
    output_tokens = sum(r["usage"]["output_tokens"] for r in records)
    if profile["provider"] == "openai" and profile["model"] in {"gpt-4o-mini", "gpt-6-luna", "gpt-6.2-sol"}:
        model = profile["model"]
        input_rate, output_rate = {"gpt-4o-mini": (.15, .60), "gpt-6-luna": (.10, .50),
                                   "gpt-6.2-sol": (2., 10.)}[model]
        amount = (input_tokens * input_rate + output_tokens * output_rate) / 1e6
        # Luna has separately priced cache writes; compatibility usage does not
        # always identify them. Bound the estimate by treating all inputs as writes.
        upper = amount if model == "gpt-4o-mini" else (input_tokens * input_rate * 1.25 + output_tokens * output_rate) / 1e6
        return dict(result, price_date="2026-12-13", status="estimated", low=amount, high=upper,
                    source=f"https://developers.openai.com/api/docs/models/{model}",
                    assumption="standard uncached comparison; completion includes reasoning; no credits/tax; GPT-6 upper bound assumes all input billed as 30-minute cache writes (no 12-hour retention requested)")
    if profile["provider"] == "deepseek" and profile["model"] == "deepseek-v4-pro":
        known_cache = all("cache_read" in (r["usage"].get("input_token_details") or {}) for r in records)
        cached = sum((r["usage"].get("input_token_details") or {}).get("cache_read", 0) for r in records)
        low_input = (input_tokens - cached) * .66 + cached * .022 if known_cache else input_tokens * .022
        high_input = (input_tokens - cached) * 1.32 + cached * .044 if known_cache else input_tokens * 1.32
        return dict(result, price_date="2026-12-13", status="estimated",
                    low=(low_input + output_tokens * 1.98) / 1e6,
                    high=(high_input + output_tokens * 3.96) / 1e6,
                    source="https://api-docs.deepseek.com/quick_start/pricing/",
                    assumption="peak/off-peak range; actual reported cache use when available")
    if profile["provider"] == "deepseek" and profile["model"] == "deepseek-flash":
        known_cache = all("cache_read" in (r["usage"].get("input_token_details") or {}) for r in records)
        cached = sum((r["usage"].get("input_token_details") or {}).get("cache_read", 0) for r in records)
        low_input = (input_tokens - cached) * .15 + cached * .003 if known_cache else input_tokens * .003
        high_input = (input_tokens - cached) * .30 + cached * .006 if known_cache else input_tokens * .30
        return dict(result, status="estimated", low=(low_input + output_tokens * .6) / 1e6,
                    high=(high_input + output_tokens * 1.2) / 1e6, cache_tokens=cached if known_cache else None,
                    source="https://api-docs.deepseek.com/quick_start/pricing/", assumption="peak/off-peak range; actual reported cache use when available")
    if profile["provider"] == "gemini" and profile["model"] == "gemini-3.5-flash-lite":
        extra = sum(max(r["usage"].get("total_tokens", r["usage"]["input_tokens"] + r["usage"]["output_tokens"])
                        - r["usage"]["input_tokens"] - r["usage"]["output_tokens"], 0) for r in records)
        amount = (input_tokens * .30 + (output_tokens + extra) * 2.50) / 1e6
        return dict(result, status="estimated", low=amount, high=amount,
                    inferred_extra_output_tokens=extra,
                    source="https://aistudio.google.com/docs/models/gemini-3.5-flash-lite#pricing",
                    assumption="paid standard, uncached; output includes total-input-completion gap (inferred thoughts); no free credits, tax, discounts or cache savings")
    if profile["provider"] == "gemini" and profile["model"] == "gemini-3.8-flash":
        extra = sum(max(r["usage"].get("total_tokens", r["usage"]["input_tokens"] + r["usage"]["output_tokens"])
                        - r["usage"]["input_tokens"] - r["usage"]["output_tokens"], 0) for r in records)
        amount = (input_tokens * .75 + (output_tokens + extra) * 3.75) / 1e6
        return dict(result, price_date="2026-12-13", price_valid_through="2026-12-31", status="estimated",
                    low=amount, high=amount, inferred_extra_output_tokens=extra,
                    source="https://aistudio.google.com/docs/models/gemini-3.8-flash#pricing",
                    assumption="paid standard uncached promotional price through 2026-12-31; output includes total-token gap; 2027 prices double")
    return dict(result, status="unknown_price", low=None, high=None)


def load_inputs(path: Path) -> tuple[dict, list[nlp.PublicationNLPInput]]:
    data = read(path)
    if digest(data["papers"]) != data["papers_sha256"]:
        raise ValueError("Frozen inputs changed; prepare a new experiment directory.")
    return data, [nlp.PublicationNLPInput.model_validate(p) for p in data["papers"]]


def evidence_units(text: str) -> dict[str, str]:
    return nlp.evidence_units(text)


def alternative_prompt(papers, workflow):
    return nlp.referenced_publication_prompt(papers, workflow)


def validate_alternative(content, papers, workflow):
    return nlp.validate_referenced_publication_response(content, papers, workflow)


async def prepare(args):
    out = private_path(args.out)
    if out.exists():
        raise ValueError("Use a new directory to avoid overwriting frozen experiments.")
    rows = read(private_path(args.sample))
    rows = [r for r in rows if r.get("abstract", "").strip()][:args.limit]
    if not rows or len({r["publication_id"] for r in rows}) != len(rows):
        raise ValueError("Require nonempty abstracts and unique publication IDs.")
    papers, durations = [], []
    for index, row in enumerate(rows, 1):
        start = perf_counter()
        keywords = await extract_keywords(row["abstract"], top_k=15)
        durations.append(perf_counter() - start)
        papers.append(nlp.PublicationNLPInput(publication_id=UUID(row["publication_id"]),
            abstract=row["abstract"][:4000], phrases=list(dict.fromkeys(p for p, _ in keywords))[:15]))
        print(f"Prepared paper {index}/{len(rows)}", flush=True)
    serialized = [p.model_dump(mode="json") for p in papers]
    groups = nlp.publication_batches(papers)
    cfg = get_settings()
    manifest = dict(created_at=datetime.now(timezone.utc).isoformat(), purpose="development engineering comparison; not held-out accuracy",
        pipeline_version=nlp.PUBLICATION_NLP_VERSION, papers=serialized, papers_sha256=digest(serialized),
        source_sha256=hashlib.sha256(private_path(args.sample).read_bytes()).hexdigest(),
        scibert_model=cfg.scibert_model, extraction_seconds=durations,
        packages={p: importlib.metadata.version(p) for p in ["torch", "transformers", "langchain-openai", "openai"]},
        normalization_source_sha256=hashlib.sha256(Path(nlp.__file__).read_bytes()).hexdigest(),
        prompts=[nlp.publication_prompt(g) for g in groups],
        prompt_hashes=[digest(nlp.publication_prompt(g)) for g in groups])
    save(out / "inputs.json", manifest)
    # Human reference packet deliberately contains no candidates or predictions.
    with (out / "human_reference.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["paper_id", "title", "doi", "abstract", "annotated", "gold_tags", "evidence", "annotator_id", "notes"])
        writer.writeheader()
        for index, row in enumerate(rows, 1):
            writer.writerow(dict(paper_id=f"P{index:03}", title=row.get("title", ""), doi=row.get("doi", ""),
                abstract=row["abstract"][:4000], annotated="", gold_tags="", evidence="", annotator_id="", notes=""))
    body = "".join(f'<article><h2>P{i:03}</h2><p>{html.escape(r.get("title", ""))}</p><p>{html.escape(r["abstract"][:4000])}</p><p>Research areas: ____________________</p><p>Supporting text: ____________________</p></article>' for i, r in enumerate(rows, 1))
    (out / "human_reference.html").write_text('<!doctype html><meta charset="utf-8"><title>Independent paper annotation</title><style>body{max-width:900px;margin:40px auto;font:16px/1.6 Arial}article{page-break-after:always}</style><h1>Independent paper annotation</h1><p>Read each abstract before viewing model outputs. List supported academic research areas; do not force a label count. Include specific fields and justified umbrella fields. Avoid generic methods and unrelated neighbouring fields. Copy supporting text. Mark uncertainty.</p>'+body, encoding="utf-8")
    print(json.dumps({"papers": len(papers), "batches": len(groups), "inputs": str(out / "inputs.json")}), flush=True)


async def prepare_reference(args):
    """Freeze existing project labels before generation, without inventing truth."""
    out = private_path(args.out)
    if out.exists():
        raise ValueError("Use a new directory to preserve frozen references.")
    source = Path(args.dataset).resolve()
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [r["publication_id"] for r in rows]
    if not rows or len(set(ids)) != len(ids):
        raise ValueError("Reference source must contain unique nonempty papers.")
    sample, refs = [], []
    for row in rows:
        abstract, labels = row["abstract"].strip(), row["gold_tags"]
        if not abstract or not isinstance(labels, list) or any(not isinstance(t, str) or not t.strip() for t in labels):
            raise ValueError("Require an abstract and explicit reference labels for every paper.")
        pid = str(uuid5(NAMESPACE_URL, "expertise-insight/reference/" + row["publication_id"]))
        sample.append(dict(publication_id=pid, title=row.get("title", ""), abstract=abstract))
        refs.append(dict(publication_id=pid, source_id=row["publication_id"],
            abstract_sha256=hashlib.sha256(abstract[:4000].encode()).hexdigest(), labels=labels))
    reference = dict(kind="existing_project_development_reference", independent_human_ground_truth=False,
        annotation_origin="pre-existing labels; annotator provenance unverified; not generated for these predictions",
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        frozen_at=datetime.now(timezone.utc).isoformat(), papers=refs)
    save(out / "sample.json", sample)
    save(out / "reference.json", reference)
    await prepare(argparse.Namespace(sample=str(out / "sample.json"), out=str(out / "frozen"), limit=len(sample)))
    manifest_path = out / "frozen/inputs.json"
    manifest = read(manifest_path)
    manifest["reference_sha256"] = hashlib.sha256((out / "reference.json").read_bytes()).hexdigest()
    save(manifest_path, manifest)


async def probe(args):
    import httpx
    result = []
    async with httpx.AsyncClient(timeout=20) as client:
        for name in ["deepseek_high_json", "openai_json", "gemini_json"]:
            p = profiles()[name]
            if not p["api_key"]:
                result.append(dict(profile=name, status="missing_key"))
                continue
            base = p["api_base"].rstrip("/")
            if p["provider"] == "deepseek" and not base.endswith("/v1"):
                base += "/v1"
            try:
                response = await client.get(base + "/models", headers={"Authorization": "Bearer " + p["api_key"]})
                data = response.json()
                available = any(v.get("id", "").removeprefix("models/") == p["model"] for v in data.get("data", []))
                result.append(dict(profile=name, model=p["model"], status=response.status_code, model_available=available))
            except Exception as exc:
                result.append(dict(profile=name, error_type=type(exc).__name__))
    save(private_path(args.out), result)
    print(json.dumps(result), flush=True)


async def attempt(papers, client, options, timeout, workflow="standard"):
    """One timed runtime normalization call; no reasoning text retention."""
    record = {"paper_ids": [str(p.publication_id) for p in papers]}

    class Capture:
        async def ainvoke(self, prompt, **kwargs):
            try:
                response = await client.ainvoke(prompt, **kwargs)
            except Exception as exc:
                body = getattr(exc, "body", None)
                if isinstance(body, dict):
                    error = body.get("error", body)
                    if isinstance(error, dict):
                        code = error.get("code")
                        if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_\-]{1,80}", code):
                            record["provider_error_code"] = code
                raise
            metadata = getattr(response, "response_metadata", {}) or {}
            record.update(content=getattr(response, "content", ""), usage=getattr(response, "usage_metadata", {}) or {},
                          response_model=metadata.get("model_name"), finish_reason=metadata.get("finish_reason"))
            return response

    start = perf_counter()
    try:
        if workflow == "standard":
            output = await nlp.normalize_publication_batch(papers, client=Capture(), request_options=options, timeout_seconds=timeout)
        else:
            response = await asyncio.wait_for(Capture().ainvoke(alternative_prompt(papers, workflow), **options), timeout=timeout)
            output = validate_alternative(response.content, papers, workflow)
        record.update(status="validated", predictions=[r.model_dump(mode="json") for r in output])
    except Exception as exc:
        details = getattr(exc, "details", {})
        status_code = details.get("status_code", getattr(exc, "status_code", None))
        category = details.get("validation_stage")
        if not category:
            category = ("timeout" if isinstance(exc, TimeoutError) or isinstance(exc.__cause__, TimeoutError)
                        else "rate_limit" if status_code == 429 else "provider")
        record.update(status="failed", error_type=type(exc).__name__,
                      error_category=category, status_code=status_code)
    record["seconds"] = perf_counter() - start
    return record


def summarize(records: list[dict]) -> dict:
    times = [r["seconds"] for r in records]
    return dict(attempts=len(records), validated=sum(r["status"] == "validated" for r in records),
        errors=dict(Counter(r.get("error_category") for r in records if r["status"] != "validated")),
        request_p50_seconds=median(times) if times else None,
        input_tokens=sum(r.get("usage", {}).get("input_tokens", 0) or 0 for r in records),
        output_tokens=sum(r.get("usage", {}).get("output_tokens", 0) or 0 for r in records),
        reasoning_tokens=(sum(r["usage"]["output_token_details"]["reasoning"] or 0 for r in records)
                          if records and all("reasoning" in (r.get("usage", {}).get("output_token_details") or {}) for r in records) else None),
        unattributed_tokens=sum(max(r.get("usage", {}).get("total_tokens", 0) - (r.get("usage", {}).get("input_tokens", 0) or 0)
                                   - (r.get("usage", {}).get("output_tokens", 0) or 0), 0) for r in records))


async def run(args):
    frozen, papers = load_inputs(private_path(args.inputs))
    groups = nlp.publication_batches(papers)
    if [digest(nlp.publication_prompt(g)) for g in groups] != frozen["prompt_hashes"]:
        raise ValueError("Production prompt/grouping changed; prepare new inputs.")
    chosen = args.profiles.split(",")
    available = profiles()
    if any(n not in available for n in chosen):
        raise ValueError("Unknown profile name.")
    if any(not available[n]["api_key"] for n in chosen):
        raise ValueError("A requested profile has no configured API key.")
    calls = len(groups) * len(chosen) * args.repetitions
    if calls > args.max_requests:
        raise ValueError(f"Planned {calls} requests exceeds --max-requests {args.max_requests}.")
    if not 1 <= args.concurrency <= EXPERIMENT_MAX_CONCURRENCY:
        raise ValueError(f"Experiment concurrency must be between 1 and {EXPERIMENT_MAX_CONCURRENCY}.")
    plan = dict(profiles={n: public_profile(available[n]) for n in chosen}, requests=calls,
                repetitions=args.repetitions, concurrency=args.concurrency, timeout_seconds=args.timeout,
                temperature_requested=get_settings().llm_temperature,
                max_retries=0, papers=len(papers), workflow=args.workflow,
                prompt_hashes=[digest(nlp.publication_prompt(g) if args.workflow == "standard" else alternative_prompt(g, args.workflow)) for g in groups],
                options={n: request_options(available[n]) for n in chosen})
    print(json.dumps({k: v for k, v in plan.items() if k != "prompt_hashes"}), flush=True)
    if not args.live:
        return
    out = private_path(args.out)
    config_hash = digest(dict(plan=plan, inputs=frozen["papers_sha256"], prompts=frozen["prompt_hashes"]))
    if out.exists():
        data = read(out)
        if data["config_sha256"] != config_hash:
            raise ValueError("Existing result belongs to a different configuration.")
    else:
        data = dict(created_at=datetime.now(timezone.utc).isoformat(), plan=plan, config_sha256=config_hash,
                    inputs_sha256=frozen["papers_sha256"], rounds=[], semantic_accuracy="not evaluated; independent labels required")
        data["runner_sha256"] = RUNNER_SHA256
        data["prompts"] = [nlp.publication_prompt(g) if args.workflow == "standard" else alternative_prompt(g, args.workflow) for g in groups]
        save(out, data)
    # Deterministic alternating/randomized order; sequential variants avoid
    # competing with each other for provider capacity. Every round uses all batches.
    order = []
    for repetition in range(args.repetitions):
        names = chosen[:]
        random.Random(42 + repetition).shuffle(names)
        order.extend((repetition, n) for n in names)
    for repetition, name in order:
        if any(r["repetition"] == repetition and r["profile"] == name for r in data["rounds"]):
            continue
        p = available[name]
        client = ChatOpenAI(model=p["model"], api_key=p["api_key"], base_url=p["api_base"],
                            temperature=p.get("temperature", get_settings().llm_temperature),
                            max_retries=0, timeout=args.timeout)
        inflight_path = out.with_suffix(".inflight.json")
        partial = read(inflight_path) if inflight_path.exists() else {}
        records = (partial["records"] if partial.get("config_sha256") == config_hash
                   and partial.get("profile") == name and partial.get("repetition") == repetition else [])
        previous_seconds = partial.get("elapsed_seconds", 0) if records else 0
        start = perf_counter()
        for offset in range(len(records), len(groups), args.concurrency):
            values = await asyncio.gather(*[attempt(g, client, request_options(p), args.timeout, args.workflow)
                                           for g in groups[offset:offset + args.concurrency]])
            records.extend(values)
            # Save each completed wave, including failures, before continuing.
            save(inflight_path, dict(config_sha256=config_hash, profile=name, repetition=repetition,
                                    records=records, elapsed_seconds=previous_seconds + perf_counter() - start))
            print(json.dumps(dict(profile=name, repetition=repetition + 1, completed=len(records),
                                  batches=len(groups), summary=summarize(values))), flush=True)
        round_data = dict(profile=name, repetition=repetition, wall_seconds=previous_seconds + perf_counter() - start,
                          summary=summarize(records), records=records, cost_estimate=estimate_cost(records, p))
        data["rounds"].append(round_data)
        save(out, data)
    lines = ["# Publication LLM engineering comparison", "", "Independent semantic accuracy: pending human annotation.", "",
             "| Profile | Round | Whole workload seconds | Valid requests | Requests | Reasoning tokens |", "|---|---:|---:|---:|---:|---:|"]
    for r in data["rounds"]:
        s = r["summary"]
        lines.append(f'| {r["profile"]} | {r["repetition"] + 1} | {r["wall_seconds"]:.3f} | {s["validated"]} | {s["attempts"]} | {s["reasoning_tokens"]} |')
    out.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def score(args):
    frozen, papers = load_inputs(private_path(args.inputs))
    data = read(private_path(args.results))
    if data["inputs_sha256"] != frozen["papers_sha256"]:
        raise ValueError("Results and annotation inputs differ.")
    with private_path(args.annotations).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = {f"P{i:03}": str(p.publication_id) for i, p in enumerate(papers, 1)}
    gold = {}
    for row in rows:
        pid = row["paper_id"]
        if pid not in expected or pid in gold or row["annotated"].strip().lower() not in {"yes", "true", "1"} or not row["annotator_id"].strip():
            raise ValueError("Require unique known paper IDs, explicit annotated=yes, and annotator IDs.")
        raw_labels = row["gold_tags"].strip()
        if not raw_labels:
            raise ValueError("Enter labels or explicit [] for an annotated negative.")
        labels = json.loads(raw_labels) if raw_labels.startswith("[") else [v.strip() for v in raw_labels.split(";")]
        if not isinstance(labels, list) or any(not isinstance(v, str) or not v.strip() for v in labels):
            raise ValueError("gold_tags must be a JSON string list; [] means an annotated negative.")
        gold[pid] = {canonicalise(t) for t in labels}
    if set(gold) != set(expected):
        raise ValueError("Annotate every frozen paper; missing labels must not be treated as negatives.")
    rounds = []
    for r in data["rounds"]:
        predicted = {}
        for attempt_record in r["records"]:
            if attempt_record["status"] == "validated":
                predicted.update({p["publication_id"]: {canonicalise(t["canonical_label"]) for t in p["tags"]} for p in attempt_record["predictions"]})
        counts = []
        for alias, original in expected.items():
            pred = predicted.get(original, set())
            counts.append((len(pred & gold[alias]), len(pred), len(gold[alias])))
        rounds.append(dict(profile=r["profile"], repetition=r["repetition"], exact=summarize_counts(counts)))
    save(private_path(args.out), dict(metric="canonicalized exact paper-level; failed requests scored empty",
        annotation_sha256=hashlib.sha256(private_path(args.annotations).read_bytes()).hexdigest(), rounds=rounds))


def score_reference_records(papers, reference, results, vectors, threshold=.7):
    """Compare saved predictions to pre-existing development labels, not new AI truth."""
    from app.services.embeddings import cosine_similarity
    expected = {str(p.publication_id): p for p in papers}
    reference_rows = reference["papers"]
    refs = {r["publication_id"]: r for r in reference_rows}
    if len(refs) != len(reference_rows) or set(refs) != set(expected):
        raise ValueError("Reference must cover every input exactly once.")
    gold = {}
    for pid, row in refs.items():
        if hashlib.sha256(expected[pid].abstract.encode()).hexdigest() != row["abstract_sha256"]:
            raise ValueError("Reference abstract differs from model input.")
        labels = row["labels"]
        if not isinstance(labels, list) or any(not isinstance(t, str) or not t.strip() for t in labels):
            raise ValueError("Require an explicit reference-label list for every paper.")
        gold[pid] = {canonicalise(t) for t in labels if canonicalise(t)}
    planned = results["plan"]["repetitions"]
    aggregate, rounds = [], []
    for name, profile in results["plan"]["profiles"].items():
        selected = [r for r in results["rounds"] if r["profile"] == name]
        if len(selected) != planned or {r["repetition"] for r in selected} != set(range(planned)):
            raise ValueError("Finish all planned rounds before ranking reference scores.")
        exact_all, semantic_all = [], []
        paper_f1 = {pid: [] for pid in expected}
        failed_papers = 0
        for rd in selected:
            submitted, predicted = [], {}
            for record in rd["records"]:
                submitted.extend(record["paper_ids"])
                if record["status"] == "failed":
                    failed_papers += len(record["paper_ids"])
                    continue
                if record["status"] != "validated":
                    raise ValueError("Unfinished attempt cannot be silently scored empty.")
                rows = record["predictions"]
                ids = [r["publication_id"] for r in rows]
                if len(set(ids)) != len(ids) or set(ids) != set(record["paper_ids"]):
                    raise ValueError("Validated predictions do not match the submitted batch.")
                for row in rows:
                    pid = row["publication_id"]
                    if pid in predicted:
                        raise ValueError("Repeated paper predictions within a round.")
                    predicted[pid] = {canonicalise(t["canonical_label"]) for t in row["tags"] if canonicalise(t["canonical_label"])}
            if len(submitted) != len(expected) or set(submitted) != set(expected):
                raise ValueError("Round must attempt every input paper exactly once.")
            exact, semantic, details = [], [], []
            for index, pid in enumerate(expected, 1):
                pred, target = sorted(predicted.get(pid, set())), sorted(gold[pid])
                hard = (len(set(pred) & set(target)), len(pred), len(target))
                matrix = [[1.0 if p == g else cosine_similarity(vectors[p], vectors[g]) for g in target] for p in pred]
                soft = (maximum_matches(matrix, threshold), len(pred), len(target))
                exact.append(hard)
                semantic.append(soft)
                paper_f1[pid].append(summarize_counts([hard])["macro"]["f1"])
                details.append(dict(paper_id=f"P{index:03}", publication_id=pid, predicted=pred,
                    reference=target, failed=pid not in predicted, exact_counts=hard, semantic_counts=soft))
            exact_all.extend(exact)
            semantic_all.extend(semantic)
            rounds.append(dict(profile=name, repetition=rd["repetition"], exact=summarize_counts(exact),
                               semantic=summarize_counts(semantic), papers=details))
        # Resample distinct papers, averaging repeated outputs within each paper.
        # Repeated generations/tags are not independent evaluation observations.
        per_paper = [sum(v) / len(v) for v in paper_f1.values()]
        rng = random.Random(42)
        boot = sorted(sum(rng.choices(per_paper, k=len(per_paper))) / len(per_paper) for _ in range(1000))
        aggregate.append(dict(profile=name, provider=profile["provider"], model=profile["model"],
            thinking=profile["thinking"], unique_papers=len(expected), generations=len(expected) * planned,
            failed_paper_generations=failed_papers, exact=summarize_counts(exact_all), semantic=summarize_counts(semantic_all),
            exact_macro_f1_bootstrap_95=[boot[24], boot[974]]))
    return dict(reference_kind=reference["kind"], independent_human_ground_truth=reference["independent_human_ground_truth"],
        interpretation="agreement with pre-existing development labels; not independent human accuracy or held-out validation",
        primary_metric="document-macro canonical exact F1; all rounds and failed papers included",
        auxiliary_metric=f"one-to-one semantic F1 at fixed development cosine threshold {threshold}",
        semantic_threshold=threshold, bootstrap_unit="distinct paper; repeated generations averaged within paper",
        profiles=aggregate, rounds=rounds)


async def score_reference(args):
    from app.services.embeddings import embed_texts
    frozen, papers = load_inputs(private_path(args.inputs))
    reference_path = private_path(args.reference)
    if frozen.get("reference_sha256") != hashlib.sha256(reference_path.read_bytes()).hexdigest():
        raise ValueError("Reference differs from the pre-generation frozen reference hash.")
    reference = read(reference_path)
    results_path = private_path(args.results)
    results = read(results_path)
    if results["inputs_sha256"] != frozen["papers_sha256"]:
        raise ValueError("Model outputs and reference inputs differ.")
    if not 0 < args.semantic_threshold <= 1:
        raise ValueError("Semantic threshold must be in (0, 1].")
    terms = {canonicalise(t) for r in reference["papers"] for t in r["labels"] if canonicalise(t)}
    terms.update(canonicalise(t["canonical_label"]) for rd in results["rounds"] for rec in rd["records"]
                 if rec["status"] == "validated" for row in rec["predictions"] for t in row["tags"] if canonicalise(t["canonical_label"]))
    terms = sorted(terms)
    vectors = dict(zip(terms, await embed_texts(terms)))
    output = score_reference_records(papers, reference, results, vectors, args.semantic_threshold)
    output.update(reference_sha256=frozen["reference_sha256"], inputs_sha256=frozen["papers_sha256"],
        results_sha256=hashlib.sha256(results_path.read_bytes()).hexdigest(), embedding_model=get_settings().embedding_model)
    save(private_path(args.out), output)
    print(json.dumps(dict(profiles=len(output["profiles"]), distinct_papers=len(papers),
                         reference_kind=output["reference_kind"])), flush=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("--sample", required=True)
    a.add_argument("--limit", type=int, default=6)
    a.add_argument("--out", required=True)
    a = sub.add_parser("prepare-reference")
    a.add_argument("--dataset", required=True)
    a.add_argument("--out", required=True)
    a = sub.add_parser("probe")
    a.add_argument("--out", required=True)
    a = sub.add_parser("run")
    a.add_argument("--inputs", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--profiles", default="deepseek_high_plain,deepseek_high_json,deepseek_low_json,deepseek_off_json")
    a.add_argument("--repetitions", type=int, default=3)
    a.add_argument("--concurrency", type=int, choices=range(1, EXPERIMENT_MAX_CONCURRENCY + 1), default=1)
    a.add_argument("--timeout", type=float, default=180)
    a.add_argument("--workflow", choices=["standard", "indexed", "direct"], default="standard")
    a.add_argument("--max-requests", type=int, default=48)
    a.add_argument("--live", action="store_true")
    a = sub.add_parser("score")
    for flag in ["inputs", "results", "annotations", "out"]:
        a.add_argument("--" + flag, required=True)
    a = sub.add_parser("score-reference")
    for flag in ["inputs", "results", "reference", "out"]:
        a.add_argument("--" + flag, required=True)
    a.add_argument("--semantic-threshold", type=float, default=.7)
    return p


if __name__ == "__main__":
    args = parser().parse_args()
    if any(getattr(args, key, 1) <= 0 for key in ["limit", "repetitions", "timeout", "max_requests"]):
        raise SystemExit("Limits, repetitions and timeout must be positive.")
    if args.command == "score":
        score(args)
    else:
        asyncio.run({"prepare": prepare, "prepare-reference": prepare_reference, "probe": probe, "run": run, "score-reference": score_reference}[args.command](args))
