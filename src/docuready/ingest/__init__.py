"""Document ingestion and extraction subsystem."""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__ = ["DocumentExtractor", "detect_document_type"]

if TYPE_CHECKING:
    from docuready.ingest.extractor import DocumentExtractor, detect_document_type


def __getattr__(name: str):
    if name in __all__:
        from docuready.ingest import extractor

        return getattr(extractor, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
