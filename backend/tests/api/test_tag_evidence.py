"""Two-way traceability and review behavior through real HTTP/worker/PostgreSQL.

Reuses the local synthetic fixtures from the adjacent UC-9 request tests.
"""
import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from test_publication_nlp import ABSTRACT, flow, sessions
from app.core.exceptions import ExternalServiceError
from app.core.config import get_settings
from app.db.models import (
    ExpertiseTag, Publication, PublicationAbstract, PublicationTagEvidence,
    UserExpertiseTag, UserRole, UserTagDismissal,
)
from app.services import harvest, llm_normalize, tag_evidence
from app.services.llm_normalize import EvidenceTag, NormalizedTag, PublicationNLPResult


def expertise(flow):
    response = flow.client.get("/api/v1/profile/expertise")
    assert response.status_code == 200, response.text
    return response.json()


def refine(flow, **payload):
    return flow.client.post("/api/v1/profile/expertise/refine", json=payload)


def publication(flow, index=0):
    return next(p for p in flow.publications() if p["id"] == str(flow.ids[index]))


def test_one_tag_retains_all_papers_in_both_views_and_metadata(flow):
    flow.normalization.return_value = [NormalizedTag(canonical_label=f"Forensics {flow.user_id}",
        parent_label="Computer Vision", domain="Artificial Intelligence")]
    for index in range(3):
        assert flow.save(index).status_code == 200
    async def set_publication_metadata():
        async with flow.sessions() as session:
            paper = await session.get(Publication, flow.ids[0])
            paper.venue = "Synthetic Journal"
            paper.openalex_id = "W2884670852"
            await session.commit()
    asyncio.run(set_publication_metadata())
    flow.work(flow.start())
    tags = expertise(flow)
    assert len(tags) == 1 and len(tags[0]["publications"]) == 3
    assert tags[0]["tag"]["parent_label"] == "Computer Vision"
    assert tags[0]["tag"]["domain"] == "Artificial Intelligence"
    for source in tags[0]["publications"]:
        assert source["venue"] == ("Synthetic Journal" if source["id"] == str(flow.ids[0]) else None)
        assert source["openalex_id"] == ("W2884670852" if source["id"] == str(flow.ids[0]) else None)
    for paper in flow.publications():
        assert paper["openalex_id"] == ("W2884670852" if paper["id"] == str(flow.ids[0]) else None)
        assert len(paper["tags"]) == 1
        assert paper["tags"][0]["tag"]["id"] == tags[0]["tag"]["id"]
        assert paper["tags"][0]["is_current"] is True
        assert paper["tags"][0]["in_profile"] is True
    async def metadata():
        async with flow.sessions() as session:
            return (await session.scalars(select(PublicationTagEvidence).where(
                PublicationTagEvidence.publication_id.in_(flow.ids)))).all()
    rows = asyncio.run(metadata())
    assert len(rows) == 3
    for row in rows:
        assert row.abstract_fingerprint == tag_evidence.abstract_fingerprint(ABSTRACT)
        assert row.processing_metadata["pipeline_version"] == llm_normalize.publication_pipeline_version()
        assert row.processing_metadata["llm_model"]
        assert row.source_phrases == ["machine learning"]
        assert row.excerpts[0] in ABSTRACT


def test_real_normalizer_never_attaches_a_batch_tag_to_unrelated_papers(flow, monkeypatch):
    assert flow.save(0).status_code == 200
    second = "Cryptography protects messages and ensures private communication. " * 5
    assert flow.save(1, second).status_code == 200
    flow.extraction.side_effect = lambda abstract, **_: [("cryptography" if abstract == second else "machine learning", 0.9)]
    output = {"publications": [dict(publication_id=str(flow.ids[index]), tags=[dict(
        canonical_label=f"{'ML' if index == 0 else 'Cryptography'} {flow.user_id}",
        source_phrase_ids=["C01"], evidence_id="E01")]) for index in (0, 1)]}
    monkeypatch.setattr(llm_normalize, "get_chat_llm", lambda: SimpleNamespace(
        ainvoke=AsyncMock(return_value=SimpleNamespace(content=json.dumps(output)))))
    monkeypatch.setattr(harvest, "normalize_publication_batch", llm_normalize.normalize_publication_batch)
    flow.work(flow.start())
    for tag in expertise(flow):
        expected = flow.ids[0] if tag["tag"]["canonical_label"].startswith("ML ") else flow.ids[1]
        assert [paper["id"] for paper in tag["publications"]] == [str(expected)]
    assert len(publication(flow, 0)["tags"]) == len(publication(flow, 1)["tags"]) == 1


def test_case_variants_merge_without_losing_phrases_or_excerpts(flow, monkeypatch):
    assert flow.save().status_code == 200
    label = f"Machine Learning {flow.user_id}"
    async def normalize(papers):
        return [PublicationNLPResult(publication_id=papers[0].publication_id, tags=[
            EvidenceTag(canonical_label=label, source_phrases=["machine learning"],
                        evidence_excerpt=ABSTRACT[:50]),
            EvidenceTag(canonical_label=label.upper(), source_phrases=["software testing"],
                        evidence_excerpt=ABSTRACT[20:70]),
        ])]
    monkeypatch.setattr(harvest, "normalize_publication_batch", normalize)
    flow.work(flow.start())
    tags = expertise(flow)
    assert len(tags) == 1
    assert "confidence" not in tags[0]
    assert "confidence" not in tags[0]["publications"][0]
    assert tags[0]["publications"][0]["source_phrases"] == ["machine learning", "software testing"]
    assert len(tags[0]["publications"][0]["excerpts"]) == 2


def test_edit_replaces_only_that_papers_sources_and_retires_unsupported_ai_tag(flow, monkeypatch):
    for index in (0, 1):
        assert flow.save(index).status_code == 200
    old_label = f"Old only {flow.user_id}"
    shared = f"Shared {flow.user_id}"
    async def first(papers):
        return [PublicationNLPResult(publication_id=paper.publication_id, tags=[
            EvidenceTag(canonical_label=label, source_phrases=paper.phrases[:1],
                        evidence_excerpt=paper.abstract[:80])
            for label in ([old_label, shared] if paper.publication_id == flow.ids[0] else [shared])
        ]) for paper in papers]
    monkeypatch.setattr(harvest, "normalize_publication_batch", first)
    flow.work(flow.start())
    unchanged_sources = publication(flow, 1)["tags"]
    assert flow.save(0, ABSTRACT + "corrected").status_code == 200
    assert all(not tag["is_current"] for tag in publication(flow)["tags"])
    flow.embedding.reset_mock()
    flow.normalization.return_value = [NormalizedTag(canonical_label=f"New {flow.user_id}")]
    async def corrected(papers):
        return [PublicationNLPResult(publication_id=paper.publication_id, tags=[EvidenceTag(
            canonical_label=f"New {flow.user_id}", source_phrases=paper.phrases[:1],
            evidence_excerpt=paper.abstract[:80])]) for paper in papers]
    monkeypatch.setattr(harvest, "normalize_publication_batch", corrected)
    flow.work(flow.start())
    flow.embedding.assert_awaited_once_with(ABSTRACT + "corrected")
    remaining = {tag["tag"]["canonical_label"]: tag for tag in expertise(flow)}
    assert old_label not in remaining
    assert [paper["id"] for paper in remaining[shared]["publications"]] == [str(flow.ids[1])]
    assert publication(flow, 1)["tags"] == unchanged_sources
    assert len(publication(flow)["tags"]) == 1 and publication(flow)["tags"][0]["is_current"]


def test_validated_and_custom_tags_survive_loss_of_all_publication_support(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    tag_id = expertise(flow)[0]["tag"]["id"]
    assert refine(flow, validate_tag_ids=[tag_id], add_labels=[f"Custom {flow.user_id}"]).status_code == 200
    assert flow.save(abstract=ABSTRACT + "changed").status_code == 200
    flow.normalization.return_value = []
    flow.work(flow.start())
    retained = expertise(flow)
    assert len(retained) == 2
    assert all(tag["validated"] and not tag["publications"] for tag in retained)
    assert {tag["source"] for tag in retained} == {"ai", "user_added"}


def test_removed_tag_is_not_reintroduced_and_explicit_custom_add_restores_it(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    tag = expertise(flow)[0]
    assert refine(flow, add_labels=[f"Keep {flow.user_id}"], remove_tag_ids=[tag["tag"]["id"]]).status_code == 200
    assert publication(flow)["tags"][0]["in_profile"] is False
    assert flow.save(abstract=ABSTRACT + "changed").status_code == 200
    flow.work(flow.start())
    assert all(item["tag"]["id"] != tag["tag"]["id"] for item in expertise(flow))
    assert publication(flow)["tags"][0]["in_profile"] is False
    restored = refine(flow, add_labels=[tag["tag"]["canonical_label"]])
    assert restored.status_code == 200
    returned = next(item for item in restored.json() if item["tag"]["id"] == tag["tag"]["id"])
    assert returned["source"] == "user_added" and returned["validated"]
    assert returned["publications"][0]["is_current"]
    assert publication(flow)["tags"][0]["in_profile"] is True


def test_rejected_empty_refinement_rolls_back_dismissal_and_preserves_evidence(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    before = expertise(flow)
    assert refine(flow, remove_tag_ids=[before[0]["tag"]["id"]]).status_code == 422
    assert expertise(flow) == before
    async def count_dismissals():
        async with flow.sessions() as session:
            return (await session.scalars(select(UserTagDismissal).where(
                UserTagDismissal.user_id == flow.user_id))).all()
    assert asyncio.run(count_dismissals()) == []


def test_unchanged_and_whitespace_only_edits_preserve_current_evidence(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    before = publication(flow)["tags"]
    assert flow.save(abstract=ABSTRACT.replace(" ", "  ")).status_code == 200
    assert publication(flow)["tags"] == before
    flow.embedding.reset_mock()
    flow.work(flow.start(nlp_only=False))
    flow.embedding.assert_not_awaited()


def test_new_paper_supports_existing_tag_without_reprocessing_completed_papers(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    original = expertise(flow)[0]
    flow.embedding.reset_mock()
    flow.fetch.return_value = [{"doi": f"10.test/{uuid4()}", "title": "New support",
        "publication_year": 2026, "abstract_inverted_index": {"New": [0], "abstract": [1]}}]
    flow.work(flow.start(nlp_only=False))
    flow.embedding.assert_awaited_once_with("New abstract")
    tags = expertise(flow)
    assert len(tags) == 1 and tags[0]["id"] == original["id"]
    assert len(tags[0]["publications"]) == 2


def test_failed_replacement_keeps_previous_evidence_stale_until_success(flow, monkeypatch):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    previous = publication(flow)["tags"][0]
    assert flow.save(abstract=ABSTRACT + "edited").status_code == 200
    replace = tag_evidence.replace_publication_evidence
    async def fail_after_replacement(*args):
        await replace(*args)
        raise RuntimeError("Synthetic evidence commit failure")
    monkeypatch.setattr(harvest, "replace_publication_evidence", fail_after_replacement)
    job_id = flow.start()
    with pytest.raises(RuntimeError, match="evidence commit failure"):
        flow.work(job_id)
    assert flow.job(job_id)["status"] == "failed"
    stale = publication(flow)["tags"][0]
    assert stale == {**previous, "is_current": False}
    monkeypatch.setattr(harvest, "replace_publication_evidence", replace)
    flow.work(flow.start())
    assert publication(flow)["tags"][0]["is_current"] is True


def test_current_evidence_is_never_fabricated_for_legacy_tags(flow):
    async def seed_legacy():
        async with flow.sessions() as session:
            tag = ExpertiseTag(canonical_label=f"Legacy tag {flow.user_id}")
            session.add(tag)
            await session.flush()
            session.add(UserExpertiseTag(user_id=flow.user_id, tag_id=tag.id,
                source="ai", validated=False))
            await session.commit()
    asyncio.run(seed_legacy())
    assert expertise(flow)[0]["publications"] == []
    assert flow.save().status_code == 200
    flow.normalization.return_value = []
    flow.work(flow.start())
    assert expertise(flow)[0]["publications"] == []


def test_evidence_does_not_leak_across_users_sharing_a_canonical_tag(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    own = expertise(flow)[0]
    other_publication = uuid4()
    async def seed_other():
        from uuid import UUID
        async with flow.sessions() as session:
            session.add(Publication(id=other_publication, user_id=flow.other_id,
                doi=f"10.test/{uuid4()}", title="Other user's paper", abstract_missing=False))
            await session.flush()
            session.add(PublicationAbstract(publication_id=other_publication,
                abstract_text=ABSTRACT, source="manual", nlp_processed_at=None))
            session.add(UserExpertiseTag(user_id=flow.other_id, tag_id=UUID(own["tag"]["id"]),
                source="ai", validated=False))
            session.add(PublicationTagEvidence(publication_id=other_publication,
                tag_id=UUID(own["tag"]["id"]), abstract_fingerprint=tag_evidence.abstract_fingerprint(ABSTRACT),
                source_phrases=["other"], excerpts=["Other user's evidence"], processing_metadata={}))
            await session.commit()
    asyncio.run(seed_other())
    assert [p["id"] for p in expertise(flow)[0]["publications"]] == [str(flow.ids[0])]
    assert flow.client.get(f"/api/v1/profile/staff/{flow.other_id}").status_code == 403
    flow.actor.id = flow.other_id
    assert [p["id"] for p in expertise(flow)[0]["publications"]] == [str(other_publication)]
    assert all(p["id"] == str(other_publication) for p in flow.publications())
    flow.actor.id = flow.user_id
    flow.actor.role = UserRole.FACULTY_ADMINISTRATOR
    profile = flow.client.get(f"/api/v1/profile/staff/{flow.other_id}")
    assert profile.status_code == 200, profile.text
    assert [p["id"] for p in profile.json()["expertise"][0]["publications"]] == [str(other_publication)]


def test_no_sources_can_be_modified_by_refinement_while_a_job_is_active(flow):
    assert flow.save().status_code == 200
    flow.work(flow.start())
    tag = expertise(flow)[0]
    before = publication(flow)["tags"]
    pending_job = flow.start()
    assert refine(flow, remove_tag_ids=[tag["tag"]["id"]]).status_code == 409
    assert publication(flow)["tags"] == before
    flow.work(pending_job)


def test_cap_produces_only_real_processed_sources_then_continues(flow, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_publications_per_sync", 2)
    for index in range(3):
        assert flow.save(index).status_code == 200
    first = flow.start()
    flow.work(first)
    assert flow.job(first)["abstracts_pending"] == 1
    assert len(expertise(flow)[0]["publications"]) == 2
    assert publication(flow, 0)["tags"] == []
    flow.work(flow.start())
    assert len(expertise(flow)[0]["publications"]) == 3


def test_old_completed_abstract_needs_one_versioned_catchup_then_skips(flow):
    assert flow.save().status_code == 200
    async def mark_old_completion():
        async with flow.sessions() as session:
            abstract = (await session.scalars(select(PublicationAbstract).where(
                PublicationAbstract.publication_id == flow.ids[0]))).one()
            abstract.nlp_processed_at = datetime.now(timezone.utc)
            abstract.nlp_pipeline_version = None
            await session.commit()
    asyncio.run(mark_old_completion())
    assert publication(flow)["nlp_processed"] is False
    job_id = flow.start()
    flow.work(job_id)
    assert flow.job(job_id)["abstracts_processed"] == 1
    assert publication(flow)["tags"][0]["is_current"] is True
    flow.embedding.reset_mock()
    flow.work(flow.start())
    flow.embedding.assert_not_awaited()
