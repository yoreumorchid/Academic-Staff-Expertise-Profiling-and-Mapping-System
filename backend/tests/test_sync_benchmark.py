"""Corpus and resource guards for live sync benchmarks, without live providers."""
from uuid import uuid4

import pytest

from evaluation.scripts.benchmark_sync_flow import select_corpus, validate_owned_database, text_hash


def work(doi, words=None):
    return dict(id="https://openalex.org/W1", doi="https://doi.org/" + doi,
                title="Synthetic paper", publication_year=2026,
                abstract_inverted_index=words or {"Scientific": [0], "abstract": [1]})


def test_same_frozen_dois_and_ids_require_live_abstracts():
    pid = str(uuid4())
    sample = [dict(doi="10.test/one", publication_id=pid, abstract="Scientific abstract")]
    selected, ids = select_corpus([work("10.test/one"), work("10.test/two")], sample, 1)
    assert len(selected) == 1
    assert ids == {"10.test/one": pid}
    with pytest.raises(ValueError, match="no longer"):
        select_corpus([work("10.test/two")], sample, 1)
    with pytest.raises(ValueError, match="exactly"):
        select_corpus([work("10.test/one")], sample + sample, 2)


def test_new_corpus_ids_and_text_fingerprints_are_reproducible():
    works = [work("10.test/two"), work("10.test/one")]
    first, ids = select_corpus(works, None, 2)
    second, repeated_ids = select_corpus(list(reversed(works)), None, 2)
    assert first == second and ids == repeated_ids
    assert text_hash("Scientific  abstract\n") == text_hash("Scientific abstract")
    with pytest.raises(ValueError, match="too few"):
        select_corpus(works, None, 3)


@pytest.mark.parametrize("name,original", [("expertise_insight", "expertise_insight"),
    ("postgres", "expertise_insight"), ("nlp_perf_abc", "expertise_insight"),
    ("nlp_perf_" + "a" * 32, "nlp_perf_" + "a" * 32)])
def test_never_delete_an_unowned_or_application_database(name, original):
    with pytest.raises(ValueError, match="Refusing"):
        validate_owned_database(name, original)
    validate_owned_database("nlp_perf_" + uuid4().hex, original)
