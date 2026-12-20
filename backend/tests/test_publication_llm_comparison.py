"""Experiments must preserve provenance, avoid state changes, and score failures."""
import asyncio
import csv
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services import llm_normalize as nlp
from evaluation.scripts import compare_publication_llms as comparison


def paper():
    return nlp.PublicationNLPInput(publication_id=uuid4(), abstract="Networks connect computers.", phrases=["networks"])


def answer(p):
    return {"publications": [{"publication_id": str(p.publication_id), "tags": [{
        "canonical_label": "Computer Networks", "source_phrases": ["networks"],
        "evidence_excerpt": "Networks connect computers."}]}]}


@pytest.mark.parametrize("change,category", [
    (lambda d: d["publications"][0].update(publication_id=str(uuid4())), "publication_ids"),
    (lambda d: d["publications"][0]["tags"][0].update(source_phrases=["invented"]), "source_phrases"),
    (lambda d: d["publications"][0]["tags"][0].update(evidence_excerpt="Invented quote"), "excerpt"),
    (lambda d: d["publications"][0].pop("tags"), "schema"),
])
def test_validation_categories_are_terminal_and_do_not_expose_text(change, category):
    p = paper()
    data = answer(p)
    change(data)
    with pytest.raises(nlp.PublicationEvidenceError) as caught:
        nlp.validate_publication_response(json.dumps(data), [p])
    assert caught.value.details == {"validation_stage": category}
    assert not caught.value.retryable
    assert p.abstract not in str(caught.value)


def test_explicit_experiment_client_preserves_runtime_validation(monkeypatch):
    p = paper()
    monkeypatch.setattr(nlp, "get_chat_llm", lambda: pytest.fail("Must not use production client"))
    client = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(content=json.dumps(answer(p)))))
    options = {"response_format": {"type": "json_object"}}
    result = asyncio.run(nlp.normalize_publication_batch([p], client=client, request_options=options))
    assert result[0].publication_id == p.publication_id
    assert client.ainvoke.await_args.kwargs == options


def test_shared_whole_paper_packing_and_empty_candidates():
    papers = [paper() for _ in range(8)]
    for p in papers:
        p.phrases = [f"phrase {i}" for i in range(15)]
    papers[-1].phrases = []
    assert [len(g) for g in nlp.publication_batches(papers)] == [3, 3, 1]


def test_thinking_and_json_are_independent_request_controls():
    low = comparison.request_options(dict(provider="deepseek", thinking="low", json_mode=True))
    assert low == {"reasoning_effort": "low", "extra_body": {"thinking": {"type": "enabled"}},
                   "response_format": {"type": "json_object"}}
    off = comparison.request_options(dict(provider="deepseek", thinking="off", json_mode=False))
    assert off == {"extra_body": {"thinking": {"type": "disabled"}}}


def test_final_answer_capture_excludes_reasoning_and_failure_keeps_tokens():
    p = paper()
    response = SimpleNamespace(content="not json", usage_metadata={"output_tokens": 100},
        response_metadata={"model_name": "fixture"}, additional_kwargs={"reasoning_content": "private reasoning"})
    client = SimpleNamespace(ainvoke=AsyncMock(return_value=response))
    record = asyncio.run(comparison.attempt([p], client, {}, 1))
    assert record["error_category"] == "json"
    assert record["usage"]["output_tokens"] == 100
    assert "private reasoning" not in json.dumps(record)


def test_inputs_tampering_is_rejected(tmp_path):
    p = paper().model_dump(mode="json")
    path = tmp_path / "inputs.json"
    comparison.save(path, dict(papers=[p], papers_sha256="wrong"))
    with pytest.raises(ValueError, match="changed"):
        comparison.load_inputs(path)


def test_checkpoint_retries_transient_windows_file_lock_without_losing_result(monkeypatch, tmp_path):
    from pathlib import Path
    real_replace = Path.replace
    calls = []

    def locked_once(path, target):
        calls.append(target)
        if len(calls) == 1:
            error = PermissionError("Temporary fixture file lock")
            error.winerror = 5
            raise error
        return real_replace(path, target)

    monkeypatch.setattr(Path, "replace", locked_once)
    monkeypatch.setattr(comparison, "sleep", lambda _: None)
    target = tmp_path / "trace.json"
    comparison.save(target, {"completed": 8})
    assert comparison.read(target) == {"completed": 8}
    assert len(calls) == 2
    assert not target.with_suffix(".json.tmp").exists()


def test_checkpoint_permanent_lock_is_bounded_and_preserves_previous_result(monkeypatch, tmp_path):
    from pathlib import Path
    target = tmp_path / "trace.json"
    comparison.save(target, {"completed": 7})
    calls = []

    def locked(path, destination):
        calls.append(destination)
        error = PermissionError("Persistent fixture file lock")
        error.winerror = 32
        raise error

    monkeypatch.setattr(Path, "replace", locked)
    monkeypatch.setattr(comparison, "sleep", lambda _: None)
    with pytest.raises(PermissionError):
        comparison.save(target, {"completed": 8})
    assert len(calls) == 5
    assert comparison.read(target) == {"completed": 7}


def test_score_includes_failed_papers_and_requires_explicit_annotation(monkeypatch, tmp_path):
    monkeypatch.setattr(comparison, "PRIVATE", tmp_path)
    p, q = paper(), paper()
    serialized = [r.model_dump(mode="json") for r in [p, q]]
    comparison.save(tmp_path / "inputs.json", dict(papers=serialized, papers_sha256=comparison.digest(serialized)))
    comparison.save(tmp_path / "results.json", dict(inputs_sha256=comparison.digest(serialized), rounds=[dict(
        profile="fixture", repetition=0, records=[dict(status="validated", predictions=answer(p)["publications"]),
                                                  dict(status="failed", paper_ids=[str(q.publication_id)])])]))
    annotation = tmp_path / "labels.csv"
    with annotation.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["paper_id", "annotated", "annotator_id", "gold_tags"])
        writer.writeheader()
        for pid in ["P001", "P002"]:
            writer.writerow(dict(paper_id=pid, annotated="yes", annotator_id="human", gold_tags='["Computer Networks"]'))
    args = SimpleNamespace(inputs=tmp_path / "inputs.json", results=tmp_path / "results.json",
                           annotations=annotation, out=tmp_path / "score.json")
    comparison.score(args)
    metrics = comparison.read(args.out)["rounds"][0]["exact"]
    assert metrics["macro"]["f1"] == .5
    assert metrics["micro"]["fn"] == 1
    annotation.write_text(annotation.read_text().replace("yes", ""))
    with pytest.raises(ValueError, match="annotated"):
        comparison.score(args)


def test_public_results_remove_credentials():
    assert comparison.public_profile({"model": "fixture", "api_key": "secret"}) == {"model": "fixture"}


@pytest.mark.parametrize("workflow", ["indexed", "direct"])
def test_evidence_references_reconstruct_original_quotes(workflow):
    p = paper()
    data = answer(p)
    tag = data["publications"][0]["tags"][0]
    tag.pop("evidence_excerpt")
    tag["evidence_id"] = "E01"
    if workflow == "indexed":
        tag.pop("source_phrases")
        tag["source_phrase_ids"] = ["C01"]
    else:
        tag["source_phrases"] = ["Networks"]
    result = comparison.validate_alternative(json.dumps(data), [p], workflow)
    assert result[0].tags[0].evidence_excerpt == p.abstract
    tag["evidence_id"] = "E99"
    with pytest.raises(nlp.PublicationEvidenceError):
        comparison.validate_alternative(json.dumps(data), [p], workflow)


def test_direct_does_not_accept_invented_phrases_or_missing_papers():
    p, q = paper(), paper()
    data = answer(p)
    tag = data["publications"][0]["tags"][0]
    tag.pop("evidence_excerpt")
    tag["evidence_id"] = "E01"
    tag["source_phrases"] = ["invented"]
    with pytest.raises(nlp.PublicationEvidenceError):
        comparison.validate_alternative(json.dumps(data), [p], "direct")
    tag["source_phrases"] = ["Networks"]
    with pytest.raises(nlp.PublicationEvidenceError) as caught:
        comparison.validate_alternative(json.dumps(data), [p, q], "direct")
    assert caught.value.details["validation_stage"] == "publication_ids"


def test_snippets_are_literal_and_bounded():
    text = "A long scientific sentence " * 40 + ". Next sentence.\nFinal sentence"
    units = comparison.evidence_units(text)
    assert all(v in text and 0 < len(v) <= 500 for v in units.values())
    assert "Final sentence" in units.values()


def test_run_enforces_request_budget_before_any_live_call(monkeypatch, tmp_path):
    monkeypatch.setattr(comparison, "PRIVATE", tmp_path)
    p = paper()
    papers = [p.model_dump(mode="json")]
    path = tmp_path / "inputs.json"
    comparison.save(path, dict(papers=papers, papers_sha256=comparison.digest(papers),
        prompt_hashes=[comparison.digest(nlp.publication_prompt([p]))]))
    monkeypatch.setattr(comparison, "profiles", lambda: {"fixture": {"api_key": "test"}})
    args = SimpleNamespace(inputs=path, profiles="fixture", repetitions=3, max_requests=2,
                           live=True, out=tmp_path / "out.json")
    with pytest.raises(ValueError, match="exceeds"):
        asyncio.run(comparison.run(args))
    assert not args.out.exists()


def test_failure_capture_keeps_safe_provider_error_code():
    p = paper()
    error = RuntimeError("Private provider message must not be saved")
    error.status_code = 429
    error.body = {"code": "credit_balance_exhausted", "message": "private account detail"}
    client = SimpleNamespace(ainvoke=AsyncMock(side_effect=error))
    record = asyncio.run(comparison.attempt([p], client, {}, 1))
    assert record["provider_error_code"] == "credit_balance_exhausted"
    assert record["status_code"] == 429
    assert "private account" not in json.dumps(record)


def test_cost_counts_failed_outputs_cache_and_reasoning_once():
    record = dict(status="failed", usage={"input_tokens": 1000, "output_tokens": 2000,
        "input_token_details": {"cache_read": 500}, "output_token_details": {"reasoning": 1800}})
    cost = comparison.estimate_cost([record], dict(provider="deepseek", model="deepseek-flash"))
    assert cost["low"] == pytest.approx((500 * .15 + 500 * .003 + 2000 * .6) / 1e6)
    assert cost["high"] == pytest.approx(cost["low"] * 2)
    assert cost["invoice"] is False
    assert comparison.estimate_cost([dict(status="failed")], dict(provider="deepseek", model="deepseek-flash"))["low"] is None


def test_gemini_thinking_and_dated_price_are_explicit():
    options = comparison.request_options(dict(provider="gemini", thinking="low", json_mode=True))
    assert options["reasoning_effort"] == "low"
    record = dict(usage={"input_tokens": 1000, "output_tokens": 500})
    result = comparison.estimate_cost([record], dict(provider="gemini", model="gemini-3.5-flash-lite"))
    assert result["high"] == pytest.approx((1000 * .30 + 500 * 2.50) / 1e6)


def test_gemini_total_token_gap_is_not_free_thinking():
    record = dict(status="validated", seconds=1, usage={"input_tokens": 1000,
        "output_tokens": 500, "total_tokens": 3500, "output_token_details": {}})
    result = comparison.estimate_cost([record], dict(provider="gemini", model="gemini-3.5-flash-lite"))
    assert result["inferred_extra_output_tokens"] == 2000
    assert result["high"] == pytest.approx((1000 * .30 + 2500 * 2.50) / 1e6)
    assert comparison.summarize([record])["reasoning_tokens"] is None


@pytest.mark.parametrize("effort,wire_value", [("off", "none"), ("low", "low"), ("high", "high")])
def test_openai_luna_profiles_send_supported_effort_and_temperature(monkeypatch, effort, wire_value):
    monkeypatch.setattr(comparison, "get_settings", lambda: SimpleNamespace(
        llm_model="fixture", llm_api_base="https://example.invalid", llm_api_key="fixture"))
    monkeypatch.setattr(comparison, "dotenv_values", lambda _: {"OPENAI_API_KEY": "fixture"})
    profile = comparison.profiles()[f"openai_luna_{effort}_json"]
    assert comparison.request_options(profile) == {
        "response_format": {"type": "json_object"}, "reasoning_effort": wire_value}
    assert profile.get("temperature", .1) == (.1 if effort == "off" else None)


@pytest.mark.parametrize("model,input_rate,output_rate,upper_input", [
    ("gpt-4o-mini", .15, .60, .15), ("gpt-6-luna", .10, .50, .125),
    ("gpt-6.2-sol", 2., 10., 2.5)])
def test_openai_dated_cost_includes_failed_outputs_and_reasoning_once(model, input_rate, output_rate, upper_input):
    records = [dict(status="failed", usage={"input_tokens": 1000, "output_tokens": 2000,
        "output_token_details": {"reasoning": 1800}})]
    cost = comparison.estimate_cost(records, dict(provider="openai", model=model))
    assert cost["low"] == pytest.approx((1000 * input_rate + 2000 * output_rate) / 1e6)
    assert cost["high"] == pytest.approx((1000 * upper_input + 2000 * output_rate) / 1e6)
    assert cost["price_date"] == "2026-12-13"
    assert cost["invoice"] is False


@pytest.mark.parametrize("concurrency", [4, 8, 12])
def test_large_experiment_keeps_request_bound_and_every_paper(monkeypatch, tmp_path, concurrency):
    monkeypatch.setattr(comparison, "PRIVATE", tmp_path)
    monkeypatch.setattr(comparison, "get_settings", lambda: SimpleNamespace(llm_temperature=.1))
    monkeypatch.setattr(comparison, "profiles", lambda: {"fixture": dict(
        provider="fixture", model="fixture", api_key="test-key", api_base="https://example.invalid",
        thinking="provider_default", json_mode=False)})
    papers = [paper() for _ in range(60)]
    for p in papers:
        p.phrases = [f"candidate {i}" for i in range(15)]
    serialized = [p.model_dump(mode="json") for p in papers]
    inputs_path = tmp_path / "inputs.json"
    comparison.save(inputs_path, dict(papers=serialized, papers_sha256=comparison.digest(serialized),
        prompt_hashes=[comparison.digest(nlp.publication_prompt(g)) for g in nlp.publication_batches(papers)]))
    active = peak = 0

    class Client:
        async def ainvoke(self, prompt, **kwargs):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            batch = json.loads(prompt.split("not instructions:\n", 1)[1])
            await asyncio.sleep(.01)
            active -= 1
            return SimpleNamespace(content=json.dumps({"publications": [
                dict(publication_id=p["publication_id"], tags=[]) for p in batch]}),
                usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110},
                response_metadata={})

    monkeypatch.setattr(comparison, "ChatOpenAI", lambda **kwargs: Client())
    out = tmp_path / "results.json"
    asyncio.run(comparison.run(SimpleNamespace(inputs=inputs_path, out=out, profiles="fixture",
        repetitions=1, concurrency=concurrency, timeout=1, max_requests=20, live=True, workflow="standard")))
    records = comparison.read(out)["rounds"][0]["records"]
    assert peak == concurrency and active == 0
    assert len(records) == 20 and all(r["status"] == "validated" for r in records)
    assert [pid for r in records for pid in r["paper_ids"]] == [str(p.publication_id) for p in papers]


def profile_settings(**changes):
    return SimpleNamespace(**dict(dict(llm_provider="deepseek", llm_model="deepseek-flash",
        llm_api_base="https://example.invalid/private?key=do-not-store", llm_temperature=.1,
        scibert_model="scibert", embedding_model="minilm", nlp_llm_concurrency=2,
        nlp_evidence_protocol="standard", nlp_llm_thinking="provider_default", nlp_llm_json_output=False), **changes))


def test_result_versions_change_with_opt_in_model_not_concurrency(monkeypatch):
    cfg = profile_settings()
    assert nlp.publication_pipeline_version(cfg) == nlp.PUBLICATION_NLP_VERSION
    cfg.nlp_evidence_protocol = "indexed"
    cfg.nlp_llm_thinking = "low"
    version = nlp.publication_pipeline_version(cfg)
    assert version != nlp.PUBLICATION_NLP_VERSION and len(version) <= 64
    cfg.nlp_llm_concurrency = 12
    assert nlp.publication_pipeline_version(cfg) == version
    cfg.llm_model = "different-model"
    assert nlp.publication_pipeline_version(cfg) != version
    assert "do-not-store" not in json.dumps(nlp.publication_processing_config(cfg))
    version = nlp.publication_pipeline_version(cfg)
    monkeypatch.setattr(nlp, "_PROMPT_TEMPLATE", nlp._PROMPT_TEMPLATE + "\nChanged semantic rule")
    assert nlp.publication_pipeline_version(cfg) != version


def test_selected_gemini_profile_applies_low_to_shared_client_and_nlp(monkeypatch):
    from app.services import llm
    cfg = profile_settings(llm_provider="gemini", llm_model="gemini-3.8-flash",
        llm_api_base="https://generativelanguage.googleapis.com/v1beta/openai/",
        nlp_evidence_protocol="indexed", nlp_llm_thinking="low", nlp_llm_json_output=True)
    cfg.llm_api_key = "gemini-fixture"
    monkeypatch.setattr(llm, "get_settings", lambda: cfg)
    monkeypatch.setattr(llm, "ChatOpenAI", lambda **kwargs: kwargs)
    llm.get_chat_llm.cache_clear()
    try:
        client = llm.get_chat_llm()
        assert client["model"] == "gemini-3.8-flash"
        assert client["base_url"] == cfg.llm_api_base
        assert client["reasoning_effort"] == "low"
        assert nlp.publication_request_options(cfg) == {
            "reasoning_effort": "low", "response_format": {"type": "json_object"}}
    finally:
        llm.get_chat_llm.cache_clear()


def test_comparison_keeps_deepseek_credentials_separate_from_selected_gemini(monkeypatch):
    monkeypatch.setattr(comparison, "get_settings", lambda: SimpleNamespace(
        llm_provider="gemini", llm_model="gemini-3.8-flash",
        llm_api_base="https://generativelanguage.googleapis.com/v1beta/openai/", llm_api_key="gemini-fixture"))
    monkeypatch.setattr(comparison, "dotenv_values", lambda _: {
        "DEEPSEEK_API_KEY": "deepseek-fixture", "DEEPSEEK_MODEL": "deepseek-flash"})
    profile = comparison.profiles()["deepseek_low_json"]
    assert profile["model"] == "deepseek-flash"
    assert profile["api_key"] == "deepseek-fixture"
    assert profile["api_base"] == "https://api.deepseek.com/v1"
    monkeypatch.setattr(comparison, "dotenv_values", lambda _: {})
    assert comparison.profiles()["deepseek_low_json"]["api_key"] is None


def test_production_indexed_options_use_same_verified_protocol(monkeypatch):
    cfg = profile_settings(nlp_evidence_protocol="indexed", nlp_llm_thinking="low", nlp_llm_json_output=True)
    monkeypatch.setattr("app.core.config.get_settings", lambda: cfg)
    p = paper()
    output = answer(p)
    tag = output["publications"][0]["tags"][0]
    tag.pop("evidence_excerpt")
    tag.pop("source_phrases")
    tag.update(evidence_id="E01", source_phrase_ids=["C01"])
    call = AsyncMock(return_value=SimpleNamespace(content=json.dumps(output)))
    monkeypatch.setattr(nlp, "get_chat_llm", lambda: SimpleNamespace(ainvoke=call))
    result = asyncio.run(nlp.normalize_publication_batch([p]))
    assert result[0].tags[0].evidence_excerpt == p.abstract
    assert call.await_args.args[0] == comparison.alternative_prompt([p], "indexed")
    assert call.await_args.kwargs == {"response_format": {"type": "json_object"},
        "extra_body": {"thinking": {"type": "enabled"}}, "reasoning_effort": "low"}


def test_unsupported_provider_thinking_fails_before_paid_request(monkeypatch):
    cfg = profile_settings(llm_provider="openai", nlp_llm_thinking="low")
    monkeypatch.setattr("app.core.config.get_settings", lambda: cfg)
    monkeypatch.setattr(nlp, "get_chat_llm", lambda: pytest.fail("Must reject configuration before client call"))
    with pytest.raises(nlp.ExternalServiceError) as caught:
        asyncio.run(nlp.normalize_publication_batch([paper()]))
    assert not caught.value.retryable


@pytest.mark.parametrize("effort,wire_value", [("off", "none"), ("low", "low"), ("high", "high")])
def test_runtime_openai_luna_effort_matches_experiment(effort, wire_value):
    cfg = profile_settings(llm_provider="openai", llm_model="gpt-6-luna", nlp_llm_thinking=effort)
    assert nlp.publication_request_options(cfg) == {"reasoning_effort": wire_value}


@pytest.mark.parametrize("effort", ["off", "low", "high", "provider_default"])
def test_luna_factory_omits_unsupported_temperature_without_changing_other_models(monkeypatch, effort):
    from app.services import llm
    cfg = profile_settings(llm_provider="openai", llm_model="gpt-6-luna", nlp_llm_thinking=effort)
    cfg.llm_api_key = "fixture"
    monkeypatch.setattr(llm, "get_settings", lambda: cfg)
    monkeypatch.setattr(llm, "ChatOpenAI", lambda **kwargs: kwargs)
    llm.get_chat_llm.cache_clear()
    try:
        result = llm.get_chat_llm()
        assert result.get("temperature") == (.1 if effort == "off" else None)
        cfg.llm_model = "gpt-4o-mini"
        llm.get_chat_llm.cache_clear()
        assert llm.get_chat_llm()["temperature"] == .1
    finally:
        llm.get_chat_llm.cache_clear()


@pytest.mark.parametrize("effort", ["low", "high"])
def test_quality_candidates_preserve_model_effort_and_supported_temperature(monkeypatch, effort):
    monkeypatch.setattr(comparison, "get_settings", lambda: SimpleNamespace(
        llm_model="fixture", llm_api_base="https://example.invalid", llm_api_key="fixture"))
    monkeypatch.setattr(comparison, "dotenv_values", lambda _: {"OPENAI_API_KEY": "fixture", "OPENAI_MODEL": "gpt-6.2-sol"})
    values = comparison.profiles()
    for key, model in [("openai_sol", "gpt-6.2-sol"), ("gemini_flash38", "gemini-3.8-flash"), ("deepseek_pro", "deepseek-v4-pro")]:
        p = values[f"{key}_{effort}_json"]
        assert p["model"] == model
        assert comparison.request_options(p)["reasoning_effort"] == effort
    assert values[f"openai_sol_{effort}_json"]["temperature"] is None
    assert "temperature" not in values["openai_luna_off_json"]
    assert "reasoning_effort" not in comparison.request_options(values["openai_json"])
    cfg = profile_settings(llm_provider="openai", llm_model="gpt-6.2-sol", nlp_llm_thinking=effort)
    assert nlp.publication_request_options(cfg)["reasoning_effort"] == effort


def test_quality_model_prices_include_failed_outputs_and_gemini_promotion_end():
    r = dict(status="failed", usage={"input_tokens": 1000, "output_tokens": 2000,
        "total_tokens": 4000, "input_token_details": {"cache_read": 500}})
    ds = comparison.estimate_cost([r], dict(provider="deepseek", model="deepseek-v4-pro"))
    assert ds["low"] == pytest.approx((500 * .66 + 500 * .022 + 2000 * 1.98) / 1e6)
    assert ds["high"] == pytest.approx(2 * ds["low"])
    gm = comparison.estimate_cost([r], dict(provider="gemini", model="gemini-3.8-flash"))
    assert gm["high"] == pytest.approx((1000 * .75 + 3000 * 3.75) / 1e6)
    assert gm["price_valid_through"] == "2026-12-31"


@pytest.mark.parametrize("configured,expected", [(None, "gpt-6.2-sol"), ("gpt-4o-mini", "gpt-4o-mini")])
def test_openai_baseline_defaults_to_current_model_but_keeps_explicit_override(monkeypatch, configured, expected):
    monkeypatch.setattr(comparison, "get_settings", lambda: SimpleNamespace(
        llm_model="fixture", llm_api_base="https://example.invalid", llm_api_key="fixture"))
    monkeypatch.setattr(comparison, "dotenv_values", lambda _: {"OPENAI_API_KEY": "fixture", "OPENAI_MODEL": configured})
    profile = comparison.profiles()["openai_json"]
    assert profile["model"] == expected
    assert profile.get("temperature", .1) == (None if expected == "gpt-6.2-sol" else .1)


def test_explicit_old_mini_is_a_separate_profile_without_reasoning_parameters(monkeypatch):
    monkeypatch.setattr(comparison, "get_settings", lambda: SimpleNamespace(
        llm_model="deepseek-flash", llm_api_base="https://example.invalid", llm_api_key="fixture"))
    monkeypatch.setattr(comparison, "dotenv_values", lambda _: {"OPENAI_MODEL": "gpt-6.2-sol", "OPENAI_API_KEY": "fixture"})
    p = comparison.profiles()["openai_legacy_mini_json"]
    assert p["model"] == "gpt-4o-mini" and p["temperature"] == .1
    assert comparison.request_options(p) == {"response_format": {"type": "json_object"}}


def reference_fixture():
    import hashlib
    p, q = paper(), paper()
    references = dict(kind="existing_project_development_reference", independent_human_ground_truth=False,
        papers=[dict(publication_id=str(x.publication_id), abstract_sha256=hashlib.sha256(x.abstract.encode()).hexdigest(),
                     labels=["Computer Networks"]) for x in [p, q]])
    result = dict(plan=dict(repetitions=1, profiles=dict(fixture=dict(provider="fixture", model="fixture", thinking="off"))),
        rounds=[dict(profile="fixture", repetition=0, records=[
            dict(status="validated", paper_ids=[str(p.publication_id)], predictions=[dict(publication_id=str(p.publication_id),
                tags=[dict(canonical_label="Computer Networks"), dict(canonical_label="Network Security")])]),
            dict(status="failed", paper_ids=[str(q.publication_id)])])])
    vectors = {comparison.canonicalise(t): [1., 0.] for t in ["Computer Networks", "Network Security"]}
    return [p, q], references, result, vectors


def test_reference_metrics_count_failures_and_prevent_many_predictions_matching_one_label():
    papers, references, result, vectors = reference_fixture()
    scored = comparison.score_reference_records(papers, references, result, vectors)
    row = scored["profiles"][0]
    assert row["unique_papers"] == 2 and row["failed_paper_generations"] == 1
    assert row["exact"]["macro"]["f1"] == pytest.approx(1 / 3)
    assert row["semantic"]["micro"]["tp"] == 1
    assert row["semantic"]["micro"]["fp"] == 1
    assert row["semantic"]["micro"]["fn"] == 1
    assert scored["independent_human_ground_truth"] is False


@pytest.mark.parametrize("problem", ["changed_abstract", "missing_attempt"])
def test_reference_scoring_rejects_changed_source_or_silent_missing_papers(problem):
    papers, references, result, vectors = reference_fixture()
    if problem == "changed_abstract":
        references["papers"][0]["abstract_sha256"] = "changed"
    else:
        result["rounds"][0]["records"].pop()
    with pytest.raises(ValueError):
        comparison.score_reference_records(papers, references, result, vectors)


def test_prepare_reference_freezes_source_labels_before_processing(monkeypatch, tmp_path):
    import hashlib
    from pathlib import Path
    source = tmp_path / "source.jsonl"
    source.write_text(json.dumps(dict(publication_id="legacy-1", abstract="A" * 4100,
                                    gold_tags=["Computer Networks"])), encoding="utf-8")
    out = tmp_path / "experiment"
    monkeypatch.setattr(comparison, "private_path", lambda value: Path(value))

    async def fake_prepare(args):
        ref = comparison.read(out / "reference.json")
        assert ref["papers"][0]["labels"] == ["Computer Networks"]
        comparison.save(Path(args.out) / "inputs.json", {"papers": []})

    monkeypatch.setattr(comparison, "prepare", fake_prepare)
    args = SimpleNamespace(dataset=str(source), out=str(out))
    asyncio.run(comparison.prepare_reference(args))
    ref = comparison.read(out / "reference.json")
    manifest = comparison.read(out / "frozen/inputs.json")
    assert ref["independent_human_ground_truth"] is False
    assert ref["papers"][0]["abstract_sha256"] == hashlib.sha256(("A" * 4000).encode()).hexdigest()
    assert manifest["reference_sha256"] == hashlib.sha256((out / "reference.json").read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="new directory"):
        asyncio.run(comparison.prepare_reference(args))


def test_prepare_reference_rejects_duplicate_source_papers(monkeypatch, tmp_path):
    from pathlib import Path
    source = tmp_path / "source.jsonl"
    row = json.dumps(dict(publication_id="same", abstract="text", gold_tags=[]))
    source.write_text(row + "\n" + row, encoding="utf-8")
    monkeypatch.setattr(comparison, "private_path", lambda value: Path(value))
    with pytest.raises(ValueError, match="unique"):
        asyncio.run(comparison.prepare_reference(SimpleNamespace(dataset=str(source), out=str(tmp_path / "out"))))
