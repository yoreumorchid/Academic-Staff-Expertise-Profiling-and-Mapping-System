"""Opt-in real regression for cached-model startup stalling on remote HEADs."""
import asyncio
import os

import pytest


@pytest.mark.skipif(os.getenv("RUN_LOCAL_NLP_CACHE_TEST") != "1", reason="Requires downloaded local model weights")
def test_cached_models_run_when_all_http_is_forbidden(monkeypatch):
    import httpx
    import socket
    from app.core.config import get_settings
    from app.services import embeddings, nlp_pipeline

    cfg = get_settings()
    monkeypatch.setattr(cfg, "nlp_models_local_only", True)
    monkeypatch.setattr(embeddings, "_model_instance", None)
    monkeypatch.setattr(nlp_pipeline, "_pipeline_instance", None)

    def forbidden(*args, **kwargs):
        raise AssertionError("Cached NLP loading must not make network connections")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    original_connect = socket.socket.connect

    def local_connect(sock, address):
        # Windows asyncio creates a loopback socket pair for its own event loop.
        if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1", "localhost"}:
            return original_connect(sock, address)
        return forbidden(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    text = "Computer vision methods improve image enhancement and object detection in low light."
    vectors = asyncio.run(embeddings.embed_texts([text]))
    assert len(vectors) == 1 and len(vectors[0]) == 384
    keywords = asyncio.run(nlp_pipeline.extract_keywords(text, top_k=3))
    assert len(keywords) == 3
    assert all(phrase in nlp_pipeline._candidate_phrases(text) for phrase, _ in keywords)
