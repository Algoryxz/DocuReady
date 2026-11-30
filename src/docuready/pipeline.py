"""
End-to-End Audit & Document Ingestion Pipeline for DocuReady MVP
Connects file ingestion, field extraction, validation, and document replacement.
"""

from __future__ import annotations
import os
import time
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from docuready.domain.models import (
    DocumentType, ExtractedDocument, AuditResult, FindingStatus
)
from docuready.ingest.extractor import DocumentExtractor, detect_document_type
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


class AuditPipeline:
    def __init__(
        self,
        scheme_config: Optional[SchemeConfig] = None,
        audit_date: Optional[date] = None,
        as_of: Optional[date] = None,
    ):
        if as_of is not None and audit_date is not None and as_of != audit_date:
            raise ValueError(
                f"Conflicting as_of ({as_of}) and audit_date ({audit_date}) provided"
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
        self.validator = DocuReadyValidator(
            scheme_config=scheme_config,
            as_of=self.as_of,
        )
        self.last_duplicate_report: Optional[DuplicateReport] = None
        self.last_evidence_graph: Optional[EvidenceGraph] = None

    def load_and_audit_packet(
        self,
        packet_dir: str,
        packet_id: Optional[str] = None,
        as_of: Optional[date] = None,
        audit_date: Optional[date] = None,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        check_mode: str = "welfare_scheme",
        explicit_document_type: Optional[DocumentType] = None,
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
        pid = packet_id or os.path.basename(packet_dir)
        logger.info("Starting audit for packet_id=%s in directory=%s", pid, os.path.basename(packet_dir))

        # Expected filenames or auto-detect
        type_mapping = {
            "income_cert.pdf": DocumentType.INCOME_CERT,
            "caste_cert.pdf": DocumentType.CASTE_CERT,
            "residence_cert.pdf": DocumentType.RESIDENCE_CERT,
            "marksheet.pdf": DocumentType.MARKSHEET,
            "bank_passbook.pdf": DocumentType.BANK_PASSBOOK,
            "application_form.pdf": DocumentType.APPLICATION_FORM,
            "aadhaar.pdf": DocumentType.AADHAAR
        }

        extracted_docs: Dict[DocumentType, ExtractedDocument] = {}
        all_ingested_docs: List[ExtractedDocument] = []

        def _emit(payload: Dict[str, Any]) -> None:
            if progress_callback is not None:
                try:
                    progress_callback(payload)
                except Exception:
                    pass

        if os.path.exists(packet_dir):
            doc_files = sorted(
                f for f in os.listdir(packet_dir)
                if f.lower().endswith((".pdf", ".png", ".jpg", ".jpeg"))
            )
            doc_total = len(doc_files)
            for idx, file_name in enumerate(doc_files, start=1):
                file_path = os.path.join(packet_dir, file_name)
                expected_type = explicit_document_type or type_mapping.get(file_name.lower())
                _emit({
                    "stage": "document_started",
                    "file_name": file_name,
                    "document_type": expected_type.value if expected_type else None,
                    "doc_index": idx,
                    "doc_total": doc_total,
                })
                extracted = self.extractor.extract_document(file_path, expected_type=expected_type)
                target_slot = expected_type or extracted.doc_type
                extracted_docs[target_slot] = extracted
                all_ingested_docs.append(extracted)

                # Privacy-safe highlight metadata only (no raw values or snippets)
                highlights = []
                for f in extracted.fields.values():
                    prov = f.provenance
                    highlights.append({
                        "field": f.field_name,
                        "page": prov.page_number if prov else None,
                        "bounding_box": list(prov.bounding_box) if prov and prov.bounding_box else None,
                        "evidence_state": (
                            f.evidence_state.value
                            if hasattr(f.evidence_state, "value")
                            else str(f.evidence_state)
                        ),
                    })
                _emit({
                    "stage": "document_extracted",
                    "file_name": file_name,
                    "document_type": (
                        extracted.doc_type.value
                        if hasattr(extracted.doc_type, "value")
                        else str(extracted.doc_type)
                    ),
                    "page_count": extracted.page_count,
                    "extraction_method": extracted.extraction_method,
                    "doc_index": idx,
                    "doc_total": doc_total,
                    "highlights": highlights,
                })

        # Run validation
        _emit({
            "stage": "validation",
            "doc_total": len(extracted_docs),
        })
        logger.info("Extracted %d documents for packet %s", len(extracted_docs), pid)
        generation_ts = datetime.now().isoformat()
        audit_result = self.validator.validate_packet(
            pid, extracted_docs, as_of=effective_as_of, timestamp=generation_ts
        )
        if check_mode == "single_document":
            # Single Document Check: remove unrelated missing-slot and multi-doc mismatch findings
            uploaded_slots = {
                (d.doc_type.value if hasattr(d.doc_type, "value") else str(d.doc_type))
                for d in all_ingested_docs
            }
            filtered = []
            for f in audit_result.findings:
                if f.rule_id == "RULE-DOC-01":
                    continue
                if len(f.documents_involved) >= 2:
                    continue
                if f.documents_involved and not (set(f.documents_involved) & uploaded_slots):
                    continue
                filtered.append(f)
            audit_result.findings = filtered
            if not audit_result.findings and all_ingested_docs:
                from docuready.domain.models import EvidenceProvenance, Finding, Severity
                from docuready.domain.enums import Raw, ReasonCode, Status
                first_doc = all_ingested_docs[0]
                dt_val = first_doc.doc_type.value if hasattr(first_doc.doc_type, "value") else str(first_doc.doc_type)
                advisory = Finding(
                    rule_id="RULE-SINGLE-01",
                    rule_name="Single Document Integrity & OCR Check",
                    status=FindingStatus.PASS if first_doc.status == "VALID" else FindingStatus.REVIEW,
                    severity=Severity.INFO if first_doc.status == "VALID" else Severity.REVIEW,
                    penalty=0,
                    field="SINGLE_DOCUMENT_CHECK",
                    documents_involved=[dt_val],
                    message=(
                        f"File integrity and OCR extraction completed ({first_doc.extraction_method}, {first_doc.page_count} page(s))."
                        if first_doc.status == "VALID"
                        else f"Document requires human review (status={first_doc.status})."
                    ),
                    evidence=[EvidenceProvenance(document_type=dt_val, file_name=os.path.basename(first_doc.file_path), page_number=1 if first_doc.page_count >= 1 else None, extracted_field="document_status", extraction_method=first_doc.extraction_method, ocr_confidence=first_doc.mean_ocr_confidence)],
                    remediation="No action required." if first_doc.status == "VALID" else "Inspect the uploaded document for legibility.",
                    statutory_reference="DocuReady Single-Document Advisory Check",
                )
                advisory.set_resolution(
                    Raw.SATISFIED if first_doc.status == "VALID" else Raw.INDETERMINATE,
                    Status.PASS if first_doc.status == "VALID" else Status.REVIEW,
                    ReasonCode.CONFIRMED_OK.value if first_doc.status == "VALID" else ReasonCode.EVIDENCE_UNCERTAIN.value,
                )
                audit_result.findings.append(advisory)
            audit_result.readiness_score = max(0, 100 - sum(f.penalty for f in audit_result.findings))
            audit_result.derive_readiness_from_findings()
        elif check_mode == "grouped_documents":
            # Grouped Document Check: do not invent mandatory scheme slots
            audit_result.findings = [f for f in audit_result.findings if f.rule_id != "RULE-DOC-01"]
            audit_result.readiness_score = max(0, 100 - sum(f.penalty for f in audit_result.findings))
            audit_result.derive_readiness_from_findings()

        # B4: Privacy-first duplicate detection across all ingested files
        dup_report = analyze_packet_duplicates(all_ingested_docs or list(extracted_docs.values()))
        dup_findings = build_duplicate_findings(dup_report)
        if dup_findings:
            audit_result.findings.extend(dup_findings)
            audit_result.derive_readiness_from_findings()
        self.last_duplicate_report = dup_report
        # B6: Build deterministic evidence relationship graph
        self.last_evidence_graph = build_evidence_graph(
            audit_result, extracted_docs, duplicate_report=dup_report, run_id=f"{pid}:run"
        )
        t1 = time.perf_counter()
        audit_result.execution_time_ms = round((t1 - t0) * 1000.0, 3)
        logger.info(
            "Audit completed for packet %s: status=%s score=%s",
            pid,
            audit_result.overall_status,
            audit_result.readiness_score,
        )

        return audit_result, extracted_docs

    def replace_document_and_reaudit(
        self,
        current_docs: Dict[DocumentType, ExtractedDocument],
        replacement_file_path: str,
        doc_type: DocumentType,
        packet_id: str = "REPLACED_PACKET",
        as_of: Optional[date] = None,
        audit_date: Optional[date] = None,
    ) -> Tuple_Audit:
        """
        Replaces a specific document in current_docs with replacement_file_path and reruns the audit.
        """
        if as_of is not None and audit_date is not None and as_of != audit_date:
            raise ValueError(
                f"Conflicting as_of ({as_of}) and audit_date ({audit_date}) provided"
            )
        effective_as_of = as_of or audit_date or self.as_of
        t0 = time.perf_counter()
        new_docs = dict(current_docs)
        new_doc = self.extractor.extract_document(replacement_file_path, expected_type=doc_type)
        new_docs[doc_type] = new_doc

        generation_ts = datetime.now().isoformat()
        audit_result = self.validator.validate_packet(
            packet_id, new_docs, as_of=effective_as_of, timestamp=generation_ts
        )
        dup_report = analyze_packet_duplicates(list(new_docs.values()))
        dup_findings = build_duplicate_findings(dup_report)
        if dup_findings:
            audit_result.findings.extend(dup_findings)
            audit_result.derive_readiness_from_findings()
        self.last_duplicate_report = dup_report
        self.last_evidence_graph = build_evidence_graph(
            audit_result, new_docs, duplicate_report=dup_report, run_id=f"{packet_id}:run"
        )
        t1 = time.perf_counter()
        audit_result.execution_time_ms = round((t1 - t0) * 1000.0, 3)

        return audit_result, new_docs


Tuple_Audit = tuple[AuditResult, Dict[DocumentType, ExtractedDocument]]
