"""
DocuReady — Local-first, deterministic document readiness and cross-verification linter.
"""

from typing import TYPE_CHECKING

__version__ = "0.1.0"
__all__ = ["AuditPipeline", "__version__"]

if TYPE_CHECKING:
    from docuready.pipeline import AuditPipeline


def __getattr__(name: str):
    if name == "AuditPipeline":
        from docuready.pipeline import AuditPipeline

        return AuditPipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
