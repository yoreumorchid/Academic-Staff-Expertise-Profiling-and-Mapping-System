"""Focused BENCH-01 tests for staff-level internal expertise vectors."""
from __future__ import annotations

import random

import numpy as np
import pytest

from app.services.internal_expertise import (
    ExpertiseEvidence,
    InternalExpertiseDataset,
    StaffClusterResult,
    build_staff_profiles,
    cluster_staff_profiles,
    summarize_internal_expertise,
)


def _evidence(
    user: str,
    tag: str,
    vector: list[float] | None,
    *,
    confidence: float,
    validated: bool,
) -> ExpertiseEvidence:
    return ExpertiseEvidence(
        user_id=user,
        user_label=user,
        tag_label=tag,
        embedding=vector,
        confidence=confidence,
        validated=validated,
    )


def test_staff_vector_uses_full_validated_and_confidence_ai_weights() -> None:
    profiles = build_staff_profiles(
        [
            _evidence("u1", "Validated", [1.0, 0.0], confidence=0.1, validated=True),
            _evidence("u1", "Inferred", [0.0, 1.0], confidence=0.7, validated=False),
        ],
        confidence_threshold=0.7,
    )

    assert len(profiles) == 1
    expected = np.asarray([1.0, 0.7])
    expected /= np.linalg.norm(expected)
    assert np.allclose(profiles[0].vector, expected)
    assert profiles[0].tag_weights == (("Validated", 1.0), ("Inferred", 0.7))


def test_staff_vector_filters_low_confidence_and_invalid_embeddings() -> None:
    profiles = build_staff_profiles(
        [
            _evidence("u1", "Keep", [1.0, 0.0], confidence=0.7, validated=False),
            _evidence("u1", "Below", [0.0, 1.0], confidence=0.69, validated=False),
            _evidence("u1", "Missing", None, confidence=1.0, validated=True),
            _evidence("u1", "Zero", [0.0, 0.0], confidence=1.0, validated=True),
            _evidence("u2", "Legacy dimension", [1.0, 0.0, 0.0], confidence=1.0, validated=True),
        ],
        confidence_threshold=0.7,
    )

    assert [profile.user_id for profile in profiles] == ["u1"]
    assert profiles[0].tag_weights == (("Keep", 0.7),)
    assert np.allclose(profiles[0].vector, [1.0, 0.0])


def test_empty_or_insufficient_staff_data_produces_no_clusters() -> None:
    assert build_staff_profiles([]) == []
    two_profiles = build_staff_profiles(
        [
            _evidence("u1", "Alpha", [1.0, 0.0], confidence=1.0, validated=True),
            _evidence("u2", "Beta", [0.0, 1.0], confidence=1.0, validated=True),
        ]
    )
    result = cluster_staff_profiles(two_profiles)
    assert result.selected_k == 0
    assert result.centroids == ()
    assert result.labels == ()


def test_shared_vocabulary_produces_one_observation_per_staff() -> None:
    profiles = build_staff_profiles(
        [
            _evidence(f"u{index}", "Shared AI", [1.0, 0.0], confidence=1.0, validated=True)
            for index in range(5)
        ]
    )

    assert len(profiles) == 5
    assert {profile.user_id for profile in profiles} == {"u0", "u1", "u2", "u3", "u4"}


def test_input_permutation_preserves_user_vector_and_cluster_alignment() -> None:
    evidence = [
        _evidence(f"a{index}", "Alpha", [1.0, 0.01 * index], confidence=1.0, validated=True)
        for index in range(3)
    ] + [
        _evidence(f"b{index}", "Beta", [0.01 * index, 1.0], confidence=1.0, validated=True)
        for index in range(3)
    ]
    baseline_profiles = build_staff_profiles(evidence)
    baseline = cluster_staff_profiles(baseline_profiles)

    shuffled = list(evidence)
    random.Random(27).shuffle(shuffled)
    repeated_profiles = build_staff_profiles(shuffled)
    repeated = cluster_staff_profiles(repeated_profiles)

    assert baseline_profiles == repeated_profiles
    assert baseline.selected_k == repeated.selected_k == 2
    assert baseline.labels == repeated.labels == ("Alpha", "Beta")
    assert baseline.assignments == repeated.assignments
    assert np.allclose(baseline.centroids, repeated.centroids)


def test_internal_overview_reports_exact_staff_membership() -> None:
    profiles = tuple(build_staff_profiles([
        _evidence("u1", "AI", [1.0, 0.0], confidence=1.0, validated=True),
        _evidence("u2", "Vision", [0.9, 0.1], confidence=0.8, validated=False),
        _evidence("u3", "Security", [0.0, 1.0], confidence=1.0, validated=True),
    ]))
    dataset = InternalExpertiseDataset(
        profiles=profiles,
        clusters=StaffClusterResult(
            centroids=((1.0, 0.0), (0.0, 1.0)),
            labels=("AI / Vision", "Security"),
            assignments=(("u1", 0), ("u2", 0), ("u3", 1)),
            selected_k=2,
            silhouette=0.75,
        ),
        name_by_user={"u1": "Zoe", "u2": "Alice", "u3": "Bo"},
        total_academic_staff=4,
        total_departments=2,
        department_by_user={"u1": "Computing", "u2": "Computing", "u3": "Engineering"},
        area_labels_by_user={
            "u1": ("Artificial Intelligence",),
            "u2": ("Artificial Intelligence",),
            "u3": ("Cybersecurity",),
        },
    )

    overview = summarize_internal_expertise(dataset)

    assert overview["profiles_with_usable_expertise"] == 3
    assert overview["total_departments"] == 2
    assert overview["profiles_without_usable_expertise"] == 1
    assert overview["total_expertise_areas"] == 2
    assert [area["label"] for area in overview["areas"]] == [
        "Artificial Intelligence",
        "Cybersecurity",
    ]
    assert overview["areas"][0]["staff_count"] == 2
    assert overview["areas"][0]["share"] == pytest.approx(2 / 3)
    assert overview["areas"][0]["departments"] == [
        {"name": "Computing", "staff_count": 2, "staff_names": ["Alice", "Zoe"]}
    ]
    assert overview["areas"][1]["departments"][0]["staff_names"] == ["Bo"]

def test_dashboard_keeps_specific_tags_separate_from_shared_parent() -> None:
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.internal_expertise import load_internal_expertise

    user = SimpleNamespace(full_name="Example Staff", department="Computing")
    def link(label, confidence=0.9):
        return SimpleNamespace(user_id="u1", user=user, confidence=confidence,
            validated=False, tag=SimpleNamespace(canonical_label=label,
                parent_label="Software Engineering", embedding=[1.0, 0.0]))
    links = [link("Software Testing"), link("Requirements Engineering"),
             link("Software Testing"), link("Unconfirmed Topic", 0.2)]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(one=lambda: (1, 1)),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: links)),
    ]))
    dataset = asyncio.run(load_internal_expertise(session, include_clusters=False))
    result = summarize_internal_expertise(dataset)
    assert [area["label"] for area in result["areas"]] == ["Requirements Engineering", "Software Testing"]
    assert all(area["staff_count"] == 1 for area in result["areas"])
    assert all(area["departments"][0]["staff_names"] == ["Example Staff"] for area in result["areas"])
