"""
End-to-End Audit & Document Ingestion Pipeline for DocuReady MVP
Connects file ingestion, field extraction, validation, and document replacement.
"""

from __future__ import annotations
from collections import OrderedDict
import copy
import hashlib
import os
import sys
import time
import uuid
import warnings
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
from docuready.domain.models import (
    DocumentType, ExtractedDocument, AuditResult, FindingStatus
)
from docuready.ingest.extractor import DocumentExtractor, detect_document_type, get_slot_ocr_langs
from docuready.rules.engine import PackExecutionEngine
from docuready.rules.loader import PackLoadError
from docuready.rules.validator import DocuReadyValidator, SchemeConfig
from docuready.report.redact import get_safe_logger
from docuready.evidence.duplicate_detector import (
    DuplicateReport,
    analyze_packet_duplicates,
    build_duplicate_findings,
)
from docuready.evidence.graph import EvidenceGraph, build_evidence_graph

Tuple_Audit = Tuple[AuditResult, Dict[DocumentType, ExtractedDocument]]
logger = get_safe_logger("docuready.pipeline")


class AuditCancelledError(Exception):
    """Raised when an in-flight audit is cooperatively cancelled."""


class _AuditedDocuments(dict[DocumentType, ExtractedDocument]):
    """Document map with the duplicate metadata and full ingested list from its audit."""

    def __init__(
        self,
        docs: Dict[DocumentType, ExtractedDocument],
        duplicate_slots: Dict[DocumentType, List[str]],
        ingested_docs: Optional[List[ExtractedDocument]] = None,
    ) -> None:
        super().__init__(docs)
        self._duplicate_slots = {k: list(v) for k, v in duplicate_slots.items()}
        self._ingested_docs = list(ingested_docs) if ingested_docs is not None else list(docs.values())


def _resolve_default_pack_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass_pack = Path(sys._MEIPASS) / "packs" / "generic.demo"
        if meipass_pack.is_dir():
            return meipass_pack
    repo_pack = Path(__file__).resolve().parents[2] / "packs" / "generic.demo"
    if repo_pack.is_dir():
        return repo_pack
    bundled_pack = Path(__file__).resolve().parent / "_bundled_packs" / "generic.demo"
    if bundled_pack.is_dir():
        return bundled_pack
    return repo_pack


_DEFAULT_PACK_DIR = _resolve_default_pack_dir()
_MAX_CACHED_PACKETS = 16


class AuditPipeline:
    def __init__(
        self,
        scheme_config: Optional[SchemeConfig] = None,
        audit_date: Optional[date] = None,
        as_of: Optional[date] = None,
        pack: Optional[Any] = None,
        pack_dir: Optional[Union[Path, str]] = None,
        allow_draft: bool = False,
        use_legacy_validator: bool = False,
        scheme_id: Optional[str] = None,
    ):
        has_scheme_id = isinstance(scheme_id, str) and bool(scheme_id.strip())
        if as_of is not None and audit_date is not None and as_of != audit_date:
            raise ValueError(
                f"Conflicting as_of ({as_of}) and audit_date ({audit_date}) provided"
            )
        if use_legacy_validator and (pack is not None or pack_dir is not None or has_scheme_id):
            raise ValueError(
                "Conflicting execution modes: cannot combine use_legacy_validator=True with pack, pack_dir, or scheme_id"
            )
        if sum(1 for x in (pack is not None, pack_dir is not None, has_scheme_id) if x) > 1:
            raise ValueError(
                "Conflicting pack inputs: provide at most one of pack, pack_dir, or scheme_id"
            )
        if scheme_config is not None and (pack is not None or pack_dir is not None or has_scheme_id):
            raise ValueError(
                "Conflicting execution modes: cannot combine legacy scheme_config with pack, pack_dir, or scheme_id"
            )

        env_as_of = os.environ.get("DOCUREADY_AS_OF")
        if as_of is not None or audit_date is not None:
            effective_as_of = as_of or audit_date
        elif env_as_of:
            effective_as_of = date.fromisoformat(env_as_of)
        else:
            effective_as_of = date.today()

        self.as_of = effective_as_of
        self.audit_date = effective_as_of
        self.extractor = DocumentExtractor()
        self._last_duplicate_slots: OrderedDict[str, Dict[DocumentType, List[str]]] = OrderedDict()
        self._last_ingested_docs: OrderedDict[str, List[ExtractedDocument]] = OrderedDict()
        self.last_duplicate_report: Optional[DuplicateReport] = None
        self.last_evidence_graph: Optional[EvidenceGraph] = None
        self.last_evidence_bundle: Optional[Dict[str, Any]] = None

        if pack is not None or pack_dir is not None or has_scheme_id:
            self.execution_mode = "pack"
            if pack is not None:
                self.engine = PackExecutionEngine(pack, allow_draft=allow_draft)
            elif pack_dir is not None:
                self.engine = PackExecutionEngine(pack_dir, allow_draft=allow_draft)
            else:
                from docuready.rules.loader import load_pack
                from docuready.workflow import resolve_scheme_pack_dir

                sid = str(scheme_id).strip()
                resolved_dir = resolve_scheme_pack_dir(sid)
                manifest, _ = load_pack(resolved_dir)
                if manifest.pack_id != sid:
                    raise PackLoadError(
                        f"Scheme manifest pack_id '{manifest.pack_id}' does not match requested scheme_id '{sid}'."
                    )
                effective_allow_draft = allow_draft or (manifest.pack_id == "generic.demo" and sid == "generic.demo")
                self.engine = PackExecutionEngine(resolved_dir, allow_draft=effective_allow_draft)
            self.pack = self.engine.pack
            self.validator = self.engine
        else:
            if not use_legacy_validator and scheme_config is not None:
                warnings.warn(
                    "Passing scheme_config without use_legacy_validator=True is deprecated; "
                    "select legacy mode explicitly with use_legacy_validator=True.",
                    DeprecationWarning,
                    stacklevel=2,
                )
            self.execution_mode = "legacy"
            self.pack = None
            self.engine = None
            self.validator = DocuReadyValidator(
                scheme_config=scheme_config,
                as_of=self.as_of,
            )

    def load_and_audit_packet(
        self,
        packet_dir: str,
        packet_id: Optional[str] = None,
        as_of: Optional[date] = None,
        audit_date: Optional[date] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple_Audit:
        """
        Ingests all PDF documents in packet_dir, extracts fields with provenance,
        and executes the validation rules.
        """
        if as_of is not None and audit_date is not None and as_of != audit_date:
            raise ValueError(
                f"Conflicting as_of ({as_of}) and audit_date ({audit_date}) provided"
            )
        effective_as_of = as_of or audit_date or self.as_of
        t0 = time.perf_counter()
        self.last_duplicate_report = None
        self.last_evidence_graph = None
        self.last_evidence_bundle = None
        pid = packet_id or f"pkt-{hashlib.sha256(os.path.abspath(packet_dir).encode('utf-8')).hexdigest()[:12]}"
        logger.info("Starting audit for packet_id=%s", pid)

        # Expected canonical filename stems or auto-detect
        stem_mapping = {
            "income_cert": DocumentType.INCOME_CERT,
            "caste_cert": DocumentType.CASTE_CERT,
            "residence_cert": DocumentType.RESIDENCE_CERT,
            "marksheet": DocumentType.MARKSHEET,
            "bank_passbook": DocumentType.BANK_PASSBOOK,
            "application_form": DocumentType.APPLICATION_FORM,
            "aadhaar": DocumentType.AADHAAR,
        }

        extracted_docs: Dict[DocumentType, ExtractedDocument] = {}
        all_ingested_docs: List[ExtractedDocument] = []
        slot_files: Dict[DocumentType, List[str]] = {}

        if os.path.exists(packet_dir):
            for file_name in sorted(os.listdir(packet_dir)):
                if cancel_check is not None and cancel_check():
                    raise AuditCancelledError("Audit was cancelled by user.")
                stem, ext = os.path.splitext(file_name.lower())
                if ext in (".pdf", ".png", ".jpg", ".jpeg"):
                    file_path = os.path.join(packet_dir, file_name)
                    expected_type = stem_mapping.get(stem)
                    slot_langs = get_slot_ocr_langs(self.pack, expected_type)
                    extracted = self.extractor.extract_document(
                        file_path, expected_type=expected_type, ocr_langs=slot_langs
                    )
                    all_ingested_docs.append(extracted)
                    target_slot = expected_type or extracted.doc_type
                    slot_files.setdefault(target_slot, []).append(file_name)
                    if target_slot not in extracted_docs:
                        extracted_docs[target_slot] = extracted

        if cancel_check is not None and cancel_check():
            raise AuditCancelledError("Audit was cancelled by user.")

        # Run validation
        logger.info("Extracted %d documents for packet %s", len(extracted_docs), pid)
        generation_ts = datetime.now().isoformat()
        duplicate_slots = {k: v for k, v in slot_files.items() if len(v) > 1}
        if self.execution_mode == "pack" and self.engine is not None:
            audit_result = self.engine.validate_packet(
                pid,
                extracted_docs,
                as_of=effective_as_of,
                timestamp=generation_ts,
                duplicate_slots=duplicate_slots or None,
            )
        else:
            audit_result = self.validator.validate_packet(
                pid,
                extracted_docs,
                as_of=effective_as_of,
                timestamp=generation_ts,
                duplicate_slots=duplicate_slots or None,
            )

        if cancel_check is not None and cancel_check():
            raise AuditCancelledError("Audit was cancelled by user.")

        run_id = f"{pid}:{uuid.uuid4().hex[:8]}"
        ingested_snapshot = all_ingested_docs or list(extracted_docs.values())
        self._attach_evidence_intelligence(
            audit_result,
            extracted_docs,
            ingested_snapshot,
            run_id=run_id,
            cancel_check=cancel_check,
        )

        audited_docs = self._record_duplicate_slots(pid, extracted_docs, duplicate_slots, ingested_snapshot)

        t1 = time.perf_counter()
        audit_result.execution_time_ms = round((t1 - t0) * 1000.0, 3)
        logger.info(
            "Audit completed for packet %s: status=%s score=%s",
            pid,
            audit_result.overall_status,
            audit_result.readiness_score,
        )

        return audit_result, audited_docs

    def _attach_evidence_intelligence(
        self,
        audit_result: AuditResult,
        extracted_docs: Dict[DocumentType, ExtractedDocument],
        ingested_docs: List[ExtractedDocument],
        run_id: str,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> None:
        """Run B4 ephemeral duplicate detection and B6 evidence graph construction atomically."""
        if self.execution_mode == "legacy":
            return
        try:
            dup_report = analyze_packet_duplicates(ingested_docs, cancel_check=cancel_check)
            dup_findings = build_duplicate_findings(dup_report)
            if dup_findings:
                staged_result = copy.copy(audit_result)
                staged_result.findings = list(audit_result.findings) + list(dup_findings)
                staged_result.derive_readiness_from_findings()
                graph = build_evidence_graph(
                    staged_result,
                    extracted_docs,
                    duplicate_report=dup_report,
                    run_id=run_id,
                    ingested_docs=ingested_docs,
                )
            else:
                staged_result = None
                graph = build_evidence_graph(
                    audit_result,
                    extracted_docs,
                    duplicate_report=dup_report,
                    run_id=run_id,
                    ingested_docs=ingested_docs,
                )
            bundle = {
                "run_id": run_id,
                "packet_id": audit_result.packet_id,
                "duplicate_report": dup_report,
                "evidence_graph": graph,
            }
            if staged_result is not None:
                audit_result.findings = staged_result.findings
                audit_result.overall_status = staged_result.overall_status
            self.last_duplicate_report = dup_report
            self.last_evidence_graph = graph
            self.last_evidence_bundle = bundle
        except AuditCancelledError:
            self.last_duplicate_report = None
            self.last_evidence_graph = None
            self.last_evidence_bundle = None
            raise
        except Exception:
            self.last_duplicate_report = None
            self.last_evidence_graph = None
            self.last_evidence_bundle = None
            logger.warning("Evidence-stage processing failed for run %s; returning primary audit.", run_id)

    def clear_packet_cache(self, packet_id: Optional[str] = None) -> None:
        """Clear retained per-packet document/slot caches (or a single packet_id)."""
        if packet_id is None:
            self._last_duplicate_slots.clear()
            self._last_ingested_docs.clear()
            self.last_duplicate_report = None
            self.last_evidence_graph = None
            self.last_evidence_bundle = None
        else:
            self._last_duplicate_slots.pop(packet_id, None)
            self._last_ingested_docs.pop(packet_id, None)

    def _record_duplicate_slots(
        self,
        pid: str,
        docs: Dict[DocumentType, ExtractedDocument],
        duplicate_slots: Dict[DocumentType, List[str]],
        ingested_docs: Optional[List[ExtractedDocument]] = None,
    ) -> _AuditedDocuments:
        ingested_copy = list(ingested_docs) if ingested_docs is not None else list(docs.values())
        if self.execution_mode != "legacy":
            self._last_duplicate_slots.pop(pid, None)
            self._last_duplicate_slots[pid] = {k: list(v) for k, v in duplicate_slots.items()}
            while len(self._last_duplicate_slots) > _MAX_CACHED_PACKETS:
                self._last_duplicate_slots.popitem(last=False)

            self._last_ingested_docs.pop(pid, None)
            self._last_ingested_docs[pid] = ingested_copy
            while len(self._last_ingested_docs) > _MAX_CACHED_PACKETS:
                self._last_ingested_docs.popitem(last=False)
        return _AuditedDocuments(docs, duplicate_slots, ingested_copy)

    def _resolve_source_duplicate_slots(
        self,
        current_docs: Dict[DocumentType, ExtractedDocument],
        source_packet_id: Optional[str],
    ) -> Dict[DocumentType, List[str]]:
        if isinstance(current_docs, _AuditedDocuments):
            duplicate_slots = current_docs._duplicate_slots
        elif source_packet_id is not None:
            duplicate_slots = self._last_duplicate_slots.get(source_packet_id, {})
        else:
            duplicate_slots = {}
        return {k: list(v) for k, v in duplicate_slots.items()}

    def replace_document_and_reaudit(
        self,
        current_docs: Dict[DocumentType, ExtractedDocument],
        replacement_file_path: str,
        doc_type: DocumentType,
        packet_id: str = "REPLACED_PACKET",
        as_of: Optional[date] = None,
        audit_date: Optional[date] = None,
        duplicate_slots: Optional[Dict[DocumentType, List[str]]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        source_packet_id: Optional[str] = None,
    ) -> Tuple_Audit:
        """
        Replaces a specific document in current_docs with replacement_file_path and reruns the audit.

        Pass the document map returned by the source audit to retain its duplicate
        metadata. For a plain dict, supply duplicate_slots or source_packet_id
        (the latest successful audit for that source ID on this pipeline).
        An explicit duplicate_slots map, including an empty one, takes precedence.
        """
        if as_of is not None and audit_date is not None and as_of != audit_date:
            raise ValueError(
                f"Conflicting as_of ({as_of}) and audit_date ({audit_date}) provided"
            )
        self.last_duplicate_report = None
        self.last_evidence_graph = None
        self.last_evidence_bundle = None
        if cancel_check is not None and cancel_check():
            raise AuditCancelledError("Audit was cancelled by user.")
        effective_as_of = as_of or audit_date or self.as_of
        t0 = time.perf_counter()
        new_docs = dict(current_docs)
        slot_langs = get_slot_ocr_langs(self.pack, doc_type)
        new_doc = self.extractor.extract_document(
            replacement_file_path, expected_type=doc_type, ocr_langs=slot_langs
        )
        new_docs[doc_type] = new_doc

        if cancel_check is not None and cancel_check():
            raise AuditCancelledError("Audit was cancelled by user.")

        effective_duplicates = (
            {k: list(v) for k, v in duplicate_slots.items()}
            if duplicate_slots is not None
            else self._resolve_source_duplicate_slots(current_docs, source_packet_id)
        )
        replaced_doc = current_docs.get(doc_type)
        if replaced_doc is not None:
            replaced_name = os.path.basename(replaced_doc.file_path)
            replacement_name = os.path.basename(replacement_file_path)
            duplicate_files = effective_duplicates.get(doc_type, [])
            if replaced_name in duplicate_files:
                if replacement_name in duplicate_files and replacement_name != replaced_name:
                    duplicate_files.remove(replaced_name)
                else:
                    idx = duplicate_files.index(replaced_name)
                    duplicate_files[idx] = replacement_name
            if len(duplicate_files) <= 1:
                effective_duplicates.pop(doc_type, None)

        generation_ts = datetime.now().isoformat()
        if self.execution_mode == "pack" and self.engine is not None:
            audit_result = self.engine.validate_packet(
                packet_id,
                new_docs,
                as_of=effective_as_of,
                timestamp=generation_ts,
                duplicate_slots=effective_duplicates,
            )
        else:
            audit_result = self.validator.validate_packet(
                packet_id,
                new_docs,
                as_of=effective_as_of,
                timestamp=generation_ts,
                duplicate_slots=effective_duplicates or None,
            )

        if cancel_check is not None and cancel_check():
            raise AuditCancelledError("Audit was cancelled by user.")

        if isinstance(current_docs, _AuditedDocuments):
            retained_ingested = list(current_docs._ingested_docs)
        elif source_packet_id is not None and source_packet_id in self._last_ingested_docs:
            retained_ingested = list(self._last_ingested_docs[source_packet_id])
        else:
            retained_ingested = []

        def _norm_path(p: Optional[str]) -> Optional[str]:
            if not p:
                return None
            if os.path.isabs(p) or os.path.dirname(p):
                return os.path.normcase(os.path.abspath(p))
            return os.path.normcase(p)

        replaced_path = replaced_doc.file_path if replaced_doc is not None else None
        norm_replaced = _norm_path(replaced_path)
        norm_replacement = _norm_path(replacement_file_path)

        updated_ingested: List[ExtractedDocument] = []
        promoted = False
        for item in retained_ingested:
            norm_item = _norm_path(item.file_path)
            if norm_replaced is not None and norm_item == norm_replaced:
                # Always omit the replaced original regardless of ordering
                if not promoted:
                    updated_ingested.append(new_doc)
                    promoted = True
            elif norm_replacement is not None and norm_item == norm_replacement:
                # Replacement file already existed as an extra upload: promote once
                if not promoted:
                    updated_ingested.append(new_doc)
                    promoted = True
            else:
                updated_ingested.append(item)
        if not promoted:
            updated_ingested.append(new_doc)

        # Reconcile any slots in current_docs (e.g. caller-added slots) missing from updated_ingested
        present_ids = {id(d) for d in updated_ingested}
        present_paths = {_norm_path(d.file_path) for d in updated_ingested if _norm_path(d.file_path)}
        present_keys = {(d.doc_type, _norm_path(d.file_path)) for d in updated_ingested}
        for slot_dt, slot_doc in new_docs.items():
            if slot_dt == doc_type:
                continue
            slot_norm_path = _norm_path(slot_doc.file_path)
            slot_key = (slot_doc.doc_type, slot_norm_path)
            if (
                id(slot_doc) not in present_ids
                and slot_key not in present_keys
                and (slot_norm_path is None or slot_norm_path not in present_paths)
            ):
                updated_ingested.append(slot_doc)
                present_ids.add(id(slot_doc))
                if slot_norm_path is not None:
                    present_paths.add(slot_norm_path)
                present_keys.add(slot_key)

        run_id = f"{packet_id}:{uuid.uuid4().hex[:8]}"
        self._attach_evidence_intelligence(
            audit_result,
            new_docs,
            updated_ingested,
            run_id=run_id,
            cancel_check=cancel_check,
        )

        audited_docs = self._record_duplicate_slots(packet_id, new_docs, effective_duplicates, updated_ingested)

        t1 = time.perf_counter()
        audit_result.execution_time_ms = round((t1 - t0) * 1000.0, 3)

        return audit_result, audited_docs


Tuple_Audit = tuple[AuditResult, Dict[DocumentType, ExtractedDocument]]
