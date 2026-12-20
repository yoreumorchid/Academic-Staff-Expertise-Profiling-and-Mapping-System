"""Matching uses semantic alignment without LLM self-scores."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.mapping import MappingService
from app.services.export import ExportService


def test_matching_uses_the_best_tag_cosine_without_self_score_weighting():
    first, second = uuid4(), uuid4()
    links = [
        (first, SimpleNamespace(embedding=[1.0, 0.0])),
        (first, SimpleNamespace(embedding=[0.0, 1.0])),
        (second, SimpleNamespace(embedding=[1.0, 1.0])),
    ]
    scores = MappingService._cosine_against_users([1.0, 0.0], links)
    assert scores[first] == pytest.approx(1.0)
    assert scores[second] == pytest.approx(2 ** -0.5)


def test_spreading_keeps_shared_tag_neighbours_after_removing_self_scores():
    first, second = uuid4(), uuid4()
    shared = SimpleNamespace(id=uuid4(), embedding=[0.0, 1.0])
    relevant = SimpleNamespace(id=uuid4(), embedding=[1.0, 0.0])
    scores = MappingService._spreading_activation(
        [1.0, 0.0], [(first, shared), (second, shared), (second, relevant)])
    assert scores[first] > 0
    assert scores.get(second, 0) == 0


def test_default_cv_tags_keep_confirmation_preference_and_alphabetical_order():
    def link(label, confirmed):
        return SimpleNamespace(validated=confirmed, tag=SimpleNamespace(canonical_label=label))
    user = SimpleNamespace(expertise_links=[link("Zebra", True), link("Alpha", True), link("Beta", False)])
    assert [item.tag.canonical_label for item in ExportService._default_tags(user)] == ["Alpha", "Zebra"]
