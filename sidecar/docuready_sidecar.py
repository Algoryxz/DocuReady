"""DocuReady desktop sidecar: versioned JSON Lines protocol over stdio.

Stdout is reserved exclusively for protocol frames. Diagnostics are written to stderr.
The Electron main process is the only intended client.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

if not getattr(sys, "frozen", False):
    _repo_src = str(Path(__file__).resolve().parent.parent / "src")
    if _repo_src not in sys.path:
        sys.path.insert(0, _repo_src)

PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 1_048_576
MAX_PACKET_DOCUMENTS = 20
MAX_FILE_BYTES = 52_428_800  # 50MB
MAX_PAGE_COUNT_PER_DOC = 50

# Ensure stdin/stdout/stderr are UTF-8 across all operating systems and binary hooks
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
if hasattr(sys.stdin, "reconfigure"):
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _write_frame(payload: dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    try:
        sys.stdout.write(data)
    except UnicodeEncodeError:
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write(data.encode("utf-8"))
            sys.stdout.buffer.flush()
            return
        raise
    sys.stdout.flush()


def _workspace_path(raw_path: Any) -> Path:
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("A staged packet directory is required.")

    root_value = os.environ.get("DOCUREADY_WORKSPACE_ROOT")
    if not root_value:
        raise RuntimeError("The desktop workspace root was not configured.")

    root = Path(root_value).resolve(strict=True)
    candidate = Path(raw_path).resolve(strict=True)
    if candidate == root or not candidate.is_dir() or not candidate.is_relative_to(root):
        raise ValueError("The packet directory is outside the managed workspace.")
    return candidate


def _document_summaries(extracted_docs: dict[Any, Any]) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for doc in extracted_docs.values():
        fields: list[dict[str, Any]] = []
        for field in doc.fields.values():
            provenance = field.provenance
            fields.append(
                {
                    "field": field.field_name,
                    "evidence_state": (
                        field.evidence_state.value
                        if hasattr(field.evidence_state, "value")
                        else str(field.evidence_state)
                    ),
                    "page": provenance.page_number if provenance else None,
                    "bounding_box": (
                        list(provenance.bounding_box)
                        if provenance and provenance.bounding_box
                        else None
                    ),
                    "extraction_method": field.extraction_method,
                    "calibrated_confidence": field.calibrated_confidence,
                    "is_uncertain": field.is_uncertain,
                    "uncertainty_reason": field.uncertainty_reason,
                }
            )
        summaries.append(
            {
                "document_type": doc.doc_type.value if hasattr(doc.doc_type, "value") else str(doc.doc_type),
                "status": getattr(doc, "status", "VALID"),
                "status_reason": getattr(doc, "status_reason", None),
                "page_count": doc.page_count,
                "extraction_method": doc.extraction_method,
                "mean_ocr_confidence": getattr(doc, "mean_ocr_confidence", None),
                "fields": fields,
            }
        )
    return summaries


_HISTORY_STORE: Any = None


def _get_history_store() -> Any:
    global _HISTORY_STORE
    if _HISTORY_STORE is None:
        from docuready.evidence.audit_history import AuditHistoryStore
        _HISTORY_STORE = AuditHistoryStore()
    return _HISTORY_STORE


def _get_ocr_availability() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _resolve_scheme_config(scheme_id: Any) -> Any:
    from docuready.domain.models import DocumentType
    from docuready.rules.validator import SchemeConfig

    if scheme_id is None:
        normalized = "odisha_post_matric"
    elif isinstance(scheme_id, str) and scheme_id.strip():
        normalized = scheme_id.strip()
    else:
        raise ValueError("scheme_id must be a non-empty string.")

    registry = {
        "odisha_post_matric": lambda: SchemeConfig(
            name="Odisha Post-Matric Scholarship (SC/ST/OBC)",
            target_state="ODISHA",
            income_ceiling=250000.0,
            mandatory_documents=[
                DocumentType.INCOME_CERT,
                DocumentType.CASTE_CERT,
                DocumentType.RESIDENCE_CERT,
                DocumentType.MARKSHEET,
                DocumentType.BANK_PASSBOOK,
                DocumentType.APPLICATION_FORM,
            ],
        ),
        "general_scholarship": lambda: SchemeConfig(
            name="General Merit-cum-Means Baseline",
            target_state="ODISHA",
            income_ceiling=250000.0,
            mandatory_documents=[
                DocumentType.APPLICATION_FORM,
                DocumentType.INCOME_CERT,
                DocumentType.MARKSHEET,
                DocumentType.BANK_PASSBOOK,
            ],
        ),
        "pm_kisan_advisory": lambda: SchemeConfig(
            name="PM-KISAN Samman Nidhi (Advisory Catalogue Entry)",
            target_state="INDIA",
            income_ceiling=0.0,
            mandatory_documents=[],
        ),
        "odisha_madhu_babu_pension_advisory": lambda: SchemeConfig(
            name="Madhu Babu Pension Yojana (Advisory Catalogue Entry)",
            target_state="ODISHA",
            income_ceiling=0.0,
            mandatory_documents=[],
        ),
    }

    if normalized not in registry:
        raise ValueError(f"Unsupported scheme_id: {normalized}")
    return registry[normalized]()


def _handle(request: dict[str, Any]) -> dict[str, Any]:
    from docuready import __version__ as engine_version
    from docuready.pipeline import AuditPipeline
    from docuready.report.redact import redact_audit_result_dict

    request_id = request.get("id")
    method = request.get("method")
    params = request.get("params", {})

    if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
        raise ValueError("Request id must be a non-empty string of at most 128 characters.")
    if request.get("protocol") != PROTOCOL_VERSION:
        raise ValueError("Unsupported protocol version.")
    if not isinstance(params, dict):
        raise ValueError("Request params must be an object.")

    if method == "health":
        from docuready.ingest.tesseract_discovery import get_ocr_runtime_info
        ocr_info = get_ocr_runtime_info()
        pdf_backend = os.environ.get("DOCUREADY_PDF_BACKEND", "pymupdf").lower()
        return {
            "protocol": PROTOCOL_VERSION,
            "id": request_id,
            "ok": True,
            "result": {
                "sidecar": "docuready-python",
                "protocol": PROTOCOL_VERSION,
                "engine_version": engine_version,
                "python": ".".join(map(str, sys.version_info[:3])),
                "pdf_backend": pdf_backend,
                "ocr_available": ocr_info["available"],
                "ocr_languages": ocr_info.get("languages", ["eng"]),
                "ocr_source": ocr_info.get("source", "none"),
                "is_bundled": ocr_info.get("is_bundled", False),
                "ocr_error": ocr_info.get("error"),
                "tesseract_version": ocr_info.get("version"),
                "tesseract_path": ocr_info.get("binary_path"),
            },
        }

    if method == "shutdown":
        return {
            "protocol": PROTOCOL_VERSION,
            "id": request_id,
            "ok": True,
            "result": {
                "status": "shutting_down",
            },
        }

    if method == "clear_session":
        cleared = _get_history_store().clear_all()
        return {
            "protocol": PROTOCOL_VERSION,
            "id": request_id,
            "ok": True,
            "result": {
                "cleared_packets": cleared,
            },
        }

    if method == "audit_packet":
        packet_dir = _workspace_path(params.get("packet_dir"))
        packet_id = params.get("packet_id", "DESKTOP_PACKET")
        if not isinstance(packet_id, str) or not packet_id or len(packet_id) > 128:
            raise ValueError("Packet id must be a non-empty string of at most 128 characters.")

        as_of_value = params.get("as_of")
        if not isinstance(as_of_value, str) or not as_of_value:
            raise ValueError("An explicit ISO date is required for deterministic audits.")
        effective_date = date.fromisoformat(as_of_value)

        check_mode = params.get("check_mode") or "welfare_scheme"
        if check_mode not in ("single_document", "grouped_documents", "welfare_scheme"):
            raise ValueError(f"Unsupported check_mode: {check_mode}")

        explicit_doc_type = None
        raw_doc_type = params.get("document_type")
        if isinstance(raw_doc_type, str) and raw_doc_type.strip():
            from docuready.domain.models import DocumentType
            try:
                explicit_doc_type = DocumentType(raw_doc_type.strip())
            except ValueError:
                explicit_doc_type = None

        scheme_id_param = params.get("scheme_id")
        if check_mode == "welfare_scheme":
            scheme_config = _resolve_scheme_config(scheme_id_param)
        else:
            scheme_config = _resolve_scheme_config("general_scholarship")

        # Advisory unverified schemes must not fail-reject on missing slots
        effective_pipeline_mode = (
            "grouped_documents"
            if check_mode == "welfare_scheme" and str(scheme_id_param or "").endswith("_advisory")
            else check_mode
        )

        # Enforce packet document limits
        doc_files = [p for p in packet_dir.iterdir() if p.is_file() and not p.name.startswith(".")]
        if len(doc_files) > MAX_PACKET_DOCUMENTS:
            raise ValueError(f"Packet document count ({len(doc_files)}) exceeds maximum limit of {MAX_PACKET_DOCUMENTS}.")

        for doc_file in doc_files:
            file_size = doc_file.stat().st_size
            if file_size > MAX_FILE_BYTES:
                raise ValueError(f"Document '{doc_file.name}' exceeds maximum file size limit of 50MB.")
            if file_size == 0:
                raise ValueError(f"Document '{doc_file.name}' is empty (0 bytes).")

        doc_count = max(1, len(doc_files))
        total_steps = doc_count + 3

        # Stage 1: Intake
        _write_frame(
            {
                "protocol": PROTOCOL_VERSION,
                "event": "progress",
                "job_id": request_id,
                "stage": "intake",
                "completed": 1,
                "total": total_steps,
            }
        )

        pipeline = AuditPipeline(scheme_config=scheme_config, as_of=effective_date)

        def _on_pipeline_progress(ev: dict[str, Any]) -> None:
            st = ev.get("stage", "extraction")
            if st == "document_started":
                idx = int(ev.get("doc_index", 1))
                _write_frame(
                    {
                        "protocol": PROTOCOL_VERSION,
                        "event": "progress",
                        "job_id": request_id,
                        "stage": "extraction",
                        "substage": "document_started",
                        "file_name": ev.get("file_name"),
                        "document_type": ev.get("document_type"),
                        "completed": 1 + idx - 1,
                        "total": total_steps,
                    }
                )
            elif st == "document_extracted":
                idx = int(ev.get("doc_index", 1))
                _write_frame(
                    {
                        "protocol": PROTOCOL_VERSION,
                        "event": "progress",
                        "job_id": request_id,
                        "stage": "extraction",
                        "substage": "document_extracted",
                        "file_name": ev.get("file_name"),
                        "document_type": ev.get("document_type"),
                        "page_count": ev.get("page_count"),
                        "extraction_method": ev.get("extraction_method"),
                        "highlights": ev.get("highlights", []),
                        "completed": 1 + idx,
                        "total": total_steps,
                    }
                )
            elif st == "validation":
                _write_frame(
                    {
                        "protocol": PROTOCOL_VERSION,
                        "event": "progress",
                        "job_id": request_id,
                        "stage": "validation",
                        "completed": doc_count + 2,
                        "total": total_steps,
                    }
                )

        result, extracted_docs = pipeline.load_and_audit_packet(
            str(packet_dir),
            packet_id=packet_id,
            as_of=effective_date,
            progress_callback=_on_pipeline_progress,
            check_mode=effective_pipeline_mode,
            explicit_document_type=explicit_doc_type,
        )

        # Stage 4: Redaction & Canonical Formatting
        public_result = redact_audit_result_dict(result.to_public_dict(canonical=True))
        doc_summaries = _document_summaries(extracted_docs)
        scheme_id_val = params.get("scheme_id") or "odisha_post_matric"
        history_store = _get_history_store()
        run_record = history_store.record_initial_run(
            packet_id=packet_id,
            audit_result=result,
            extracted_docs=extracted_docs,
            public_dict=public_result,
            as_of=effective_date.isoformat(),
            scheme_id=str(scheme_id_val),
        )
        evidence_graph = pipeline.last_evidence_graph.to_dict() if pipeline.last_evidence_graph else None
        duplicates = pipeline.last_duplicate_report.to_summary_dict() if pipeline.last_duplicate_report else None

        _write_frame(
            {
                "protocol": PROTOCOL_VERSION,
                "event": "progress",
                "job_id": request_id,
                "stage": "completed",
                "completed": total_steps,
                "total": total_steps,
            }
        )
        return {
            "protocol": PROTOCOL_VERSION,
            "id": request_id,
            "ok": True,
            "result": {
                "audit": public_result,
                "documents": doc_summaries,
                "evidence_graph": evidence_graph,
                "duplicates": duplicates,
                "current_run": run_record.to_dict(),
                "audit_history": history_store.get_history(packet_id),
            },
        }

    if method == "replace_document":
        from docuready.domain.models import DocumentType

        packet_dir = _workspace_path(params.get("packet_dir"))
        packet_id = params.get("packet_id", "DESKTOP_PACKET")
        slot_raw = params.get("slot")
        file_name = params.get("file_name")
        as_of_value = params.get("as_of")
        reason = str(params.get("reason") or "User uploaded replacement document")

        if not isinstance(slot_raw, str) or not slot_raw:
            raise ValueError("A document slot is required for replacement.")
        if not isinstance(file_name, str) or not file_name:
            raise ValueError("A staged replacement file_name is required.")
        if not isinstance(as_of_value, str) or not as_of_value:
            raise ValueError("An explicit ISO date is required for deterministic re-audits.")

        doc_type = DocumentType(slot_raw)
        effective_date = date.fromisoformat(as_of_value)
        scheme_id_val = params.get("scheme_id") or "odisha_post_matric"
        scheme_config = _resolve_scheme_config(scheme_id_val)
        replacement_path = (packet_dir / file_name).resolve(strict=True)
        if not replacement_path.is_relative_to(packet_dir):
            raise ValueError("Replacement file must reside inside the staged packet directory.")

        pipeline = AuditPipeline(scheme_config=scheme_config, as_of=effective_date)
        history_store = _get_history_store()
        current_docs = history_store.get_latest_docs(packet_id)
        if current_docs is None:
            _, current_docs = pipeline.load_and_audit_packet(
                str(packet_dir), packet_id=packet_id, as_of=effective_date
            )

        old_doc = current_docs.get(doc_type)
        old_file_name = os.path.basename(old_doc.file_path) if old_doc and old_doc.file_path else ""

        result, new_docs = pipeline.replace_document_and_reaudit(
            current_docs=current_docs,
            replacement_file_path=str(replacement_path),
            doc_type=doc_type,
            packet_id=packet_id,
            as_of=effective_date,
        )
        public_result = redact_audit_result_dict(result.to_public_dict(canonical=True))
        doc_summaries = _document_summaries(new_docs)
        rep_bundle = history_store.record_replacement_run(
            packet_id=packet_id,
            slot=doc_type,
            old_file_name=old_file_name,
            new_file_name=file_name,
            reason=reason,
            audit_result=result,
            new_docs=new_docs,
            public_dict=public_result,
            as_of=effective_date.isoformat(),
            scheme_id=str(scheme_id_val),
        )
        evidence_graph = pipeline.last_evidence_graph.to_dict() if pipeline.last_evidence_graph else None
        duplicates = pipeline.last_duplicate_report.to_summary_dict() if pipeline.last_duplicate_report else None

        return {
            "protocol": PROTOCOL_VERSION,
            "id": request_id,
            "ok": True,
            "result": {
                "audit": public_result,
                "documents": doc_summaries,
                "evidence_graph": evidence_graph,
                "duplicates": duplicates,
                "current_run": rep_bundle["run"],
                "comparison": rep_bundle["comparison"],
                "audit_history": rep_bundle["history"],
            },
        }

    raise ValueError("Unsupported sidecar method.")


def main() -> int:
    for raw_line in sys.stdin.buffer:
        request: Any = None
        if len(raw_line) > MAX_REQUEST_BYTES:
            _write_frame(
                {
                    "protocol": PROTOCOL_VERSION,
                    "id": None,
                    "ok": False,
                    "error": {
                        "code": "REQUEST_TOO_LARGE",
                        "message": "Request exceeded the protocol size limit.",
                    },
                }
            )
            continue

        try:
            line_str = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            _write_frame(
                {
                    "protocol": PROTOCOL_VERSION,
                    "id": None,
                    "ok": False,
                    "error": {
                        "code": "INVALID_ENCODING",
                        "message": "Protocol requests must be valid UTF-8.",
                    },
                }
            )
            continue

        try:
            request = json.loads(line_str)
            if not isinstance(request, dict):
                raise ValueError("Request frame must be a JSON object.")
            response = _handle(request)
            _write_frame(response)
            if request.get("method") == "shutdown":
                return 0
        except Exception as exc:  # protocol boundary: never leak raw exception text to renderer
            exc_name = type(exc).__name__
            exc_msg = str(exc)
            print(
                f"sidecar request failed ({exc_name}): {exc_msg}",
                file=sys.stderr,
                flush=True,
            )
            request_id = request.get("id") if isinstance(request, dict) else None

            # Map to structured error code
            code = "REQUEST_FAILED"
            if "protocol version" in exc_msg.lower():
                code = "INVALID_PROTOCOL_VERSION"
            elif "outside the managed workspace" in exc_msg.lower() or "workspace root" in exc_msg.lower():
                code = "WORKSPACE_VIOLATION"
            elif "unsupported sidecar method" in exc_msg.lower():
                code = "UNSUPPORTED_METHOD"
            elif "unsupported scheme_id" in exc_msg.lower() or "scheme_id must be" in exc_msg.lower():
                code = "UNSUPPORTED_SCHEME"
            elif "request frame must be a json object" in exc_msg.lower() or "request id" in exc_msg.lower():
                code = "INVALID_REQUEST"

            _write_frame(
                {
                    "protocol": PROTOCOL_VERSION,
                    "id": request_id,
                    "ok": False,
                    "error": {
                        "code": code,
                        "message": "The requested operation could not be completed.",
                    },
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
