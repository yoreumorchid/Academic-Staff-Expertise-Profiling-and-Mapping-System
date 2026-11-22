"""Research-output integrity: failed predictions must not become review forms."""
import json

import pytest

from evaluation.scripts.build_staff_review_packets import build


def write_run(tmp_path, status):
    run = tmp_path / "run"
    (run / "P01").mkdir(parents=True)
    person = {"id": "P01", "name": "Synthetic Reviewer", "department": "Test",
              "orcid": "0000-0002-1825-0097", "source": "https://example.org"}
    (run / "participants.json").write_text(json.dumps([person]), encoding="utf-8")
    (run / "run.json").write_text(json.dumps({"llm_model": "test-model"}), encoding="utf-8")
    result = {"status": status, "retrieved_at_utc": "2026-11-14T00:00:00+00:00",
              "tags": [{"canonical_label": "A < B", "source_phrases": ["candidate"]},
                       {"canonical_label": "Unanchored", "source_phrases": []}],
              "selected": [{"title": "Synthetic paper", "doi": "10.0000/test", "year": 2026,
                            "abstract": "A synthetic abstract."}],
              "papers": [{"paper_index": 1, "keywords": [["candidate", 0.8]]}]}
    (run / "P01" / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return run


def test_partial_run_does_not_produce_sendable_prediction_form(tmp_path):
    run = write_run(tmp_path, "partial")
    out = tmp_path / "packet"
    build(run, out)
    assert (out / "P01" / "REVIEW_NOT_READY.txt").exists()
    assert not (out / "P01" / "B_generated_tag_review.txt").exists()


def test_full_set_preserved_answers_blank_and_originals_not_overwritten(tmp_path):
    run = write_run(tmp_path, "succeeded")
    out = tmp_path / "packet"
    build(run, out)
    a = (out / "P01" / "A_independent_expertise.txt").read_text(encoding="utf-8")
    b = (out / "P01" / "B_generated_tag_review.txt").read_text(encoding="utf-8")
    page = (out / "P01" / "B_generated_tag_review.html").read_text(encoding="utf-8")
    assert "Unanchored" not in a
    assert "Unanchored" in b and "A < B" in b
    assert b.count("Accuracy:\nAction:\n") == 2
    assert "A &lt; B" in page and 'href="#paper1"' in page
    assert "No exact phrase link" in page
    with pytest.raises(FileExistsError):
        build(run, out)
