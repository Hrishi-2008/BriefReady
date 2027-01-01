"""Lazy, thread-safe process-level singleton loader for spaCy."""

import threading
from typing import Any

DEFAULT_SPACY_MODEL = "en_core_web_sm"

_LOCK = threading.Lock()
_MODEL_CACHE: dict[str, Any] = {}


class SpacyModelNotFoundError(RuntimeError):
    """Raised when the configured spaCy pipeline package is not installed."""

    def __init__(self, model_name: str, original_error: Exception | None = None) -> None:
        message = (
            f"spaCy model '{model_name}' is not installed or failed to load. "
            "Install dependencies in backend/ with `uv sync --dev`, or install the matching "
            f"wheel from https://github.com/explosion/spacy-models/releases for '{model_name}'."
        )
        super().__init__(message)
        self.model_name = model_name
        self.__cause__ = original_error


def get_spacy_model(model_name: str = DEFAULT_SPACY_MODEL) -> Any:
    """Load and cache one spaCy Language instance per model name in this process."""
    cached = _MODEL_CACHE.get(model_name)
    if cached is not None:
        return cached

    with _LOCK:
        cached = _MODEL_CACHE.get(model_name)
        if cached is not None:
            return cached

        try:
            import spacy
        except ImportError as exc:
            raise SpacyModelNotFoundError(model_name, original_error=exc) from exc

        try:
            nlp = spacy.load(model_name)
        except OSError as exc:
            raise SpacyModelNotFoundError(model_name, original_error=exc) from exc

        _MODEL_CACHE[model_name] = nlp
        return nlp


def get_model_metadata(nlp: Any) -> tuple[str, str]:
    """Extract (model_name, model_version) metadata from a loaded spaCy pipeline."""
    meta = getattr(nlp, "meta", None) or {}
    name = str(meta.get("name", "custom"))
    version = str(meta.get("version", "unknown"))
    return name, version


def clear_spacy_cache() -> None:
    """Clear cached spaCy model instances (intended for isolated unit tests)."""
    with _LOCK:
        _MODEL_CACHE.clear()
