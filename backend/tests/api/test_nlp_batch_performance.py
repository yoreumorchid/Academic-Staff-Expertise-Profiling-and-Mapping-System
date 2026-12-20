"""Optimized abstract batches still report trustworthy per-paper completion."""
import pytest

from test_publication_nlp import ABSTRACT, flow, sessions
from app.core.exceptions import ExternalServiceError


def test_abstract_vectors_are_batched_once_with_original_paper_order(flow):
    for index in range(3):
        assert flow.save(index, ABSTRACT + str(index)).status_code == 200
    job_id = flow.start()
    flow.work(job_id)
    flow.abstract_embedding_batches.assert_awaited_once_with([ABSTRACT + "2", ABSTRACT + "1", ABSTRACT + "0"])
    assert flow.job(job_id)["abstracts_processed"] == 3
    assert all(p["nlp_processed"] and len(p["tags"]) == 1 for p in flow.publications())


@pytest.mark.parametrize("vectors", [[], [[1.0, 0.0]], [[1.0, 0.0], [], [1.0, 0.0]]])
def test_incomplete_abstract_batch_never_reports_success(flow, vectors):
    for index in range(3):
        assert flow.save(index).status_code == 200
    flow.abstract_embedding_batches.side_effect = None
    flow.abstract_embedding_batches.return_value = vectors
    job_id = flow.start()
    with pytest.raises(ExternalServiceError, match="incomplete vectors"):
        flow.work(job_id, retries=2)
    assert flow.job(job_id)["status"] == "failed"
    assert all(not p["nlp_processed"] and not p["tags"] for p in flow.publications())
    flow.normalization.assert_not_awaited()
