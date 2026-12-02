"""Focused tests for B4 (ephemeral duplicate detection), B6 (evidence graph), and B7 (audit history) salvage."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import fitz
import pytest

from docuready.domain.enums import Status
from docuready.domain.models import (
    AuditResult,
    DocumentType,
    ExtractedDocument,
    ExtractedField,
)
from docuready.evidence.audit_history import AuditHistoryStore, compare_audit_runs
from docuready.evidence.duplicate_detector import (
    analyze_packet_duplicates,
    build_duplicate_findings,
)
from docuready.evidence.graph import EdgeType, NodeType, build_evidence_graph
from docuready.pipeline import AuditPipeline


def _make_pdf(path: Path, text: str) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    doc.save(str(path))
    doc.close()
    return path


def test_b4_duplicate_detection_ephemeral_and_template_distinction(tmp_path: Path) -> None:
    p1 = _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nApplicant: Priya Test\nIncome: Rs. 80000")
    p2 = _make_pdf(tmp_path / "caste_cert.pdf", "Income Certificate\nApplicant: Priya Test\nIncome: Rs. 80000")
    raw_bytes = p1.read_bytes()
    p2.write_bytes(raw_bytes)

    d1 = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(p1), raw_text="Income Certificate Priya Test 80000")
    d2 = ExtractedDocument(doc_type=DocumentType.CASTE_CERT, file_path=str(p2), raw_text="Income Certificate Priya Test 80000")

    r1 = analyze_packet_duplicates([d1, d2])
    r2 = analyze_packet_duplicates([d1, d2])
    assert any(m.is_duplicate and m.kind == "EXACT_BINARY" for m in r1.matches)
    # Ephemeral per-packet HMAC tokens must not correlate across separate runs
    assert r1.binary_tokens != r2.binary_tokens

    findings = build_duplicate_findings(r1)
    assert len(findings) >= 1
    assert findings[0].resolved_status == Status.REVIEW
    assert findings[0].penalty == 0
    # Privacy: raw file_name must not leak into evidence provenance
    assert findings[0].evidence[0].file_name == ""

    # False-positive boundary: shared template with distinct entity anchors
    t1 = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path=str(tmp_path / "t1.pdf"),
        raw_text="Government of Odisha Revenue Department Standard Certificate Format For Scholarship Verification Only Applicant Alpha",
        fields={
            "applicant_name": ExtractedField(field_name="applicant_name", raw_value="Applicant Alpha", normalized_value="Applicant Alpha"),
            "certificate_no": ExtractedField(field_name="certificate_no", raw_value="CERT-001", normalized_value="CERT-001"),
        },
    )
    t2 = ExtractedDocument(
        doc_type=DocumentType.RESIDENCE_CERT,
        file_path=str(tmp_path / "t2.pdf"),
        raw_text="Government of Odisha Revenue Department Standard Certificate Format For Scholarship Verification Only Applicant Beta",
        fields={
            "applicant_name": ExtractedField(field_name="applicant_name", raw_value="Applicant Beta", normalized_value="Applicant Beta"),
            "certificate_no": ExtractedField(field_name="certificate_no", raw_value="CERT-002", normalized_value="CERT-002"),
        },
    )
    tmpl_report = analyze_packet_duplicates([t1, t2])
    assert any(m.kind == "SHARED_TEMPLATE" and not m.is_duplicate for m in tmpl_report.matches)
    assert build_duplicate_findings(tmpl_report) == []


def test_b6_evidence_graph_determinism_and_no_pii(tmp_path: Path) -> None:
    p1 = _make_pdf(tmp_path / "aadhaar.pdf", "Aadhaar\nName: Canary Secret Person\nAadhaar: 9999 8888 7777")
    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    result, docs = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-b6-test")

    assert pipeline.last_duplicate_report is not None
    assert pipeline.last_evidence_graph is not None

    g1 = build_evidence_graph(result, docs, duplicate_report=pipeline.last_duplicate_report, run_id="run-1")
    g2 = build_evidence_graph(result, docs, duplicate_report=pipeline.last_duplicate_report, run_id="run-1")
    assert g1.to_dict() == g2.to_dict()

    node_types = {n.node_type for n in g1.nodes.values()}
    assert NodeType.AUDIT_RUN in node_types
    assert NodeType.DOCUMENT in node_types
    assert NodeType.FINDING in node_types
    assert any(e.edge_type == EdgeType.DERIVED_FROM for e in g1.edges)

    serialized = json.dumps(g1.to_dict())
    assert "Canary Secret Person" not in serialized
    assert "9999 8888 7777" not in serialized


def test_b7_audit_history_immutable_runs_and_redacted_diff(tmp_path: Path) -> None:
    p1 = _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nName: Canary Person\nIncome: 120000")
    p2 = _make_pdf(tmp_path / "income_cert_v2.pdf", "Income Certificate\nName: Canary Person\nIncome: 95000")

    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    res1, docs1 = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-b7")

    store = AuditHistoryStore()
    run1 = store.record_initial_run(
        "pkt-b7",
        res1,
        docs1,
        res1.to_public_dict(),
        as_of="2026-11-16",
        scheme_id="generic.demo",
    )

    res2, docs2 = pipeline.replace_document_and_reaudit(
        docs1, str(p2), DocumentType.INCOME_CERT, packet_id="pkt-b7"
    )
    rep_outcome = store.record_replacement_run(
        "pkt-b7",
        DocumentType.INCOME_CERT,
        "income_cert.pdf",
        "income_cert_v2.pdf",
        "Replaced Aadhaar 9999 8888 7777 scan",
        res2,
        docs2,
        res2.to_public_dict(),
        as_of="2026-11-16",
        scheme_id="generic.demo",
    )

    history = store.get_history("pkt-b7")
    assert len(history) == 2
    assert history[0]["run_id"] == run1.run_id
    assert history[0]["status"] == "SUPERSEDED"
    assert history[1]["status"] == "ACTIVE"
    assert rep_outcome["comparison"]["score_delta"] == res2.readiness_score - res1.readiness_score
    assert "9999 8888 7777" not in json.dumps(history)
    store.clear_packet("pkt-b7")
    assert store.get_history("pkt-b7") == []


def test_legacy_mode_preserves_backwards_compatibility(tmp_path: Path) -> None:
    p1 = _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nIncome: 80000")
    pipeline = AuditPipeline(use_legacy_validator=True, as_of=date(2026, 11, 16))
    res, _ = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-legacy")
    assert not any(f.rule_id.startswith("RULE-DUP-") for f in res.findings)
    assert pipeline.last_evidence_graph is not None
