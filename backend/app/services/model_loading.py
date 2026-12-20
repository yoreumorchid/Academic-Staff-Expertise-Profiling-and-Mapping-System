"""Resolve cached model directories without remote checks or conversion threads."""
from pathlib import Path


def model_source(model_name: str, *, local_only: bool) -> str:
    if not local_only or Path(model_name).is_dir():
        return model_name
    from huggingface_hub import snapshot_download

    # A concrete directory also prevents Transformers' optional background
    # safetensors conversion probe, which can ignore local_files_only for IDs.
    return snapshot_download(repo_id=model_name, local_files_only=True)
