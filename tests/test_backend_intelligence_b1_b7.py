"""Comprehensive tests for B1-B7 backend intelligence, privacy, and A7 lifecycle."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import fitz
import pytest

from docuready.domain.enums import EvidenceState, MatchGrade, Raw, Status
from docuready.domain.models import (
    AuditResult,
    DocumentType,
    EvidenceProvenance,
    ExtractedDocument,
    ExtractedField,
    Finding,
    FindingStatus,
    Severity,
)
from docuready.evidence.audit_history import AuditHistoryStore
from docuready.evidence.duplicate_detector import (
    analyze_packet_duplicates,
    build_duplicate_findings,
)
from docuready.evidence.graph import EdgeType, NodeType, build_evidence_graph
from docuready.normalize.normalizer import (
    compare_fields_traced,
    get_date_ambiguity_candidates,
    normalize_income,
    normalize_indic_numerals,
)
from docuready.pipeline import AuditPipeline
from docuready.report.redact import redact_text_pii
from docuready.rules.primitives import (
    ExecutionContext,
    eval_age_on,
    eval_numeric_consistency,
    eval_within_validity,
)


def _make_pdf(path: Path, text: str, pages: int = 1) -> Path:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{text}\nPage {i + 1}" if pages > 1 else text)
    doc.save(str(path))
    doc.close()
    return path


def test_b1_compare_fields_traced_all_six_grades():
    assert compare_fields_traced("name", "Ramesh Nayak", "Mr. Ramesh Nayak")["grade"] == MatchGrade.EXACT
    assert compare_fields_traced("amount", "180000", "185000", tolerance=10000.0)["grade"] == MatchGrade.COMPATIBLE
    assert compare_fields_traced("date", "14/05/2003", "20/06/2003")["grade"] == MatchGrade.CONFLICT
    assert compare_fields_traced("date", "03/04/2005", "03/04/2005")["grade"] == MatchGrade.AMBIGUOUS
    assert compare_fields_traced("name", None, "Ramesh Nayak")["grade"] == MatchGrade.MISSING
    assert compare_fields_traced("amount", "USD 5000", "180000")["grade"] == MatchGrade.INCOMPARABLE
    assert compare_fields_traced("unknown_type", "a", "b")["grade"] == MatchGrade.INCOMPARABLE


def test_b2_indic_numerals_crores_iso_dates_and_fx_rejection():
    # Devanagari and Odia numerals
    assert normalize_indic_numerals("१,८०,०००") == "1,80,000"
    assert normalize_indic_numerals("୧୨/୦୫/୨୦୦୩") == "12/05/2003"
    assert normalize_income("₹ १,८०,०००/-") == 180000.0
    assert normalize_income("1.5 Crore") == 15_000_000.0
    assert normalize_income("50 Thousand") == 50_000.0
    assert normalize_income("USD 5000") is None
    assert normalize_income("€ 1200") is None

    # ISO YYYY-MM-DD must NOT be treated as YYYY-DD-MM ambiguous
    cands = get_date_ambiguity_candidates("2024-05-06")
    assert cands == [date(2024, 5, 6)]


def test_b4_duplicate_detection_ephemeral_and_template_distinction(tmp_path: Path):
    p1 = _make_pdf(tmp_path / "income_a.pdf", "Certificate No: OD/2025/1001\nApplicant: Ramesh Nayak\nIncome: Rs. 1,80,000")
    p2 = _make_pdf(tmp_path / "income_b.pdf", "Certificate No: OD/2025/1001\nApplicant: Ramesh Nayak\nIncome: Rs. 1,80,000")
    p3 = _make_pdf(tmp_path / "caste_c.pdf", "Certificate No: OD/2025/9999\nApplicant: Suresh Das\nIncome: Rs. 1,80,000")

    d1 = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path=str(p1),
        raw_text="Certificate No: OD/2025/1001 Applicant: Ramesh Nayak",
        fields={"applicant_name": ExtractedField(field_name="applicant_name", raw_value="Ramesh Nayak", normalized_value="RAMESH NAYAK"),
                "certificate_no": ExtractedField(field_name="certificate_no", raw_value="OD/2025/1001", normalized_value="OD/2025/1001")},
    )
    d2 = ExtractedDocument(
        doc_type=DocumentType.APPLICATION_FORM,
        file_path=str(p2),
        raw_text="Certificate No: OD/2025/1001 Applicant: Ramesh Nayak",
        fields={"applicant_name": ExtractedField(field_name="applicant_name", raw_value="Ramesh Nayak", normalized_value="RAMESH NAYAK"),
                "certificate_no": ExtractedField(field_name="certificate_no", raw_value="OD/2025/1001", normalized_value="OD/2025/1001")},
    )
    d3 = ExtractedDocument(
        doc_type=DocumentType.CASTE_CERT,
        file_path=str(p3),
        raw_text="Certificate No: OD/2025/9999 Applicant: Suresh Das",
        fields={"applicant_name": ExtractedField(field_name="applicant_name", raw_value="Suresh Das", normalized_value="SURESH DAS"),
                "certificate_no": ExtractedField(field_name="certificate_no", raw_value="OD/2025/9999", normalized_value="OD/2025/9999")},
    )

    # Ephemeral key unlinkability: two runs with different keys produce different tokens
    rep_a = analyze_packet_duplicates([d1, d2, d3], hmac_key=b"a" * 32, enable_visual=True)
    rep_b = analyze_packet_duplicates([d1, d2, d3], hmac_key=b"b" * 32, enable_visual=True)
    assert rep_a.duplicate_count >= 1
    assert rep_a.binary_tokens["income_a.pdf"] != rep_b.binary_tokens["income_a.pdf"]

    # Duplicate findings must be REVIEW, never FAIL
    findings = build_duplicate_findings(rep_a)
    assert findings
    assert all(f.resolved_status == Status.REVIEW for f in findings)


def test_b5_temporal_leap_year_future_date_and_numeric_tolerance():
    # Exact 3-year anniversary spanning 2024 leap year must PASS
    doc = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path="income.pdf",
        fields={"issue_date": ExtractedField(field_name="issue_date", raw_value="13/11/2023", evidence_state=EvidenceState.VERIFIED)},
    )
    ctx_anniv = ExecutionContext(as_of=date(2026, 11, 13))
    res_anniv = eval_within_validity({DocumentType.INCOME_CERT: doc}, {"docs": ["INCOME_CERT"], "field": "issue_date"}, {"validity_years": 3}, ctx_anniv)
    assert res_anniv.raw == Raw.SATISFIED

    # Future issue date must VIOLATE
    doc_future = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path="income.pdf",
        fields={"issue_date": ExtractedField(field_name="issue_date", raw_value="20/11/2026", evidence_state=EvidenceState.VERIFIED)},
    )
    res_future = eval_within_validity({DocumentType.INCOME_CERT: doc_future}, {"docs": ["INCOME_CERT"], "field": "issue_date"}, {"validity_years": 3}, ctx_anniv)
    assert res_future.raw == Raw.VIOLATED

    # Future DOB must VIOLATE age_on
    doc_dob = ExtractedDocument(
        doc_type=DocumentType.MARKSHEET,
        file_path="mark.pdf",
        fields={"dob": ExtractedField(field_name="dob", raw_value="01/01/2027", evidence_state=EvidenceState.VERIFIED)},
    )
    res_age = eval_age_on({DocumentType.MARKSHEET: doc_dob}, {"docs": ["MARKSHEET"], "field": "dob"}, {"max_age": 30}, ctx_anniv)
    assert res_age.raw == Raw.VIOLATED

    # Zero-tolerance numeric consistency must NOT silently pass a 0.50 difference
    d_inc = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path="inc.pdf",
        fields={"annual_income": ExtractedField(field_name="annual_income", raw_value="100000", normalized_value=100000.0, evidence_state=EvidenceState.VERIFIED)},
    )
    d_app = ExtractedDocument(
        doc_type=DocumentType.APPLICATION_FORM,
        file_path="app.pdf",
        fields={"annual_income": ExtractedField(field_name="annual_income", raw_value="100000.5", normalized_value=100000.5, evidence_state=EvidenceState.VERIFIED)},
    )
    res_num = eval_numeric_consistency(
        {DocumentType.INCOME_CERT: d_inc, DocumentType.APPLICATION_FORM: d_app},
        {"fields": ["INCOME_CERT.annual_income", "APPLICATION_FORM.annual_income"]},
        {"tolerance": 0.0},
        ctx_anniv,
    )
    assert res_num.raw == Raw.VIOLATED


def test_b6_and_b7_evidence_graph_and_a7_sidecar_lifecycle(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(tmp_path))
    pkt_dir = tmp_path / "pkt-a7"
    pkt_dir.mkdir()
    _make_pdf(pkt_dir / "income_cert.pdf", "Income Certificate\nApplicant Name: Ramesh Nayak\nAnnual Family Income: Rs. 3,00,000\nIssue Date: 10/10/2025")
    _make_pdf(pkt_dir / "application_form.pdf", "Application Form\nApplicant Name: Ramesh Nayak\nAnnual Income: Rs. 1,80,000\nDOB: 14/05/2003")

    from sidecar.docuready_sidecar import _handle

    resp1 = _handle({
        "protocol": 1,
        "id": "req-1",
        "method": "audit_packet",
        "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-a7", "as_of": "2026-11-16", "scheme_id": "odisha_post_matric"},
    })
    assert resp1["ok"] is True
    r1 = resp1["result"]
    assert r1["current_run"]["status"] == "ACTIVE"
    assert r1["evidence_graph"]["node_counts"][NodeType.DOCUMENT.value] >= 2
    assert r1["evidence_graph"]["edge_counts"][EdgeType.DERIVED_FROM.value] >= 1

    # Stage a replacement income_cert with matching income 1,80,000
    _make_pdf(pkt_dir / "income_cert_fixed.pdf", "Income Certificate\nApplicant Name: Ramesh Nayak\nAnnual Family Income: Rs. 1,80,000\nIssue Date: 10/10/2025")
    resp2 = _handle({
        "protocol": 1,
        "id": "req-2",
        "method": "replace_document",
        "params": {
            "packet_dir": str(pkt_dir),
            "packet_id": "pkt-a7",
            "slot": "INCOME_CERT",
            "file_name": "income_cert_fixed.pdf",
            "as_of": "2026-11-16",
            "scheme_id": "odisha_post_matric",
            "reason": "Corrected income certificate",
        },
    })
    assert resp2["ok"] is True
    r2 = resp2["result"]
    assert len(r2["audit_history"]) == 2
    assert r2["audit_history"][0]["status"] == "SUPERSEDED"
    assert r2["audit_history"][0]["superseded_by_run_id"] == r2["current_run"]["run_id"]
    assert r2["current_run"]["status"] == "ACTIVE"
    assert r2["current_run"]["replacement_event"]["slot"] == "INCOME_CERT"
    assert r2["comparison"]["previous_run_id"] == r1["current_run"]["run_id"]
    assert any(t["rule_id"] == "RULE-INC-02" or t["rule_id"] == "RULE-INC-01" for t in r2["comparison"]["resolved_findings"])


def test_security_pan_and_ifsc_redaction():
    sanitized = redact_text_pii("PAN ABCDE1234F and IFSC SBIN0001234 detected")
    assert "ABCDE1234F" not in sanitized
    assert "SBIN0001234" not in sanitized
    assert "[REDACTED PAN]" in sanitized
    assert "[REDACTED IFSC]" in sanitized


def test_security_pii_canaries_and_session_clear_across_sidecar(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(tmp_path))
    pkt_dir = tmp_path / "pkt-canary"
    pkt_dir.mkdir()
    _make_pdf(
        pkt_dir / "income_cert.pdf",
        "Income Certificate\nApplicant Name: Ramesh Nayak\nAadhaar: 2345 6789 0123\n"
        "PAN: ABCDE1234F\nIFSC: SBIN0001234\nPhone: 9876543210\nAnnual Family Income: Rs. 1,80,000\nIssue Date: 10/10/2025",
    )
    _make_pdf(
        pkt_dir / "application_form.pdf",
        "Application Form\nApplicant Name: Ramesh Nayak\nAnnual Income: Rs. 2,20,000\nDOB: 14/05/2003",
    )

    from sidecar.docuready_sidecar import _handle

    resp = _handle({
        "protocol": 1,
        "id": "req-canary",
        "method": "audit_packet",
        "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-canary", "as_of": "2026-11-16", "scheme_id": "odisha_post_matric"},
    })
    assert resp["ok"] is True
    serialized = json.dumps(resp["result"])
    for canary in ("2345 6789 0123", "ABCDE1234F", "SBIN0001234", "9876543210", "1,80,000", "2,20,000"):
        assert canary not in serialized, f"PII canary leaked into sidecar result: {canary}"

    clr = _handle({"protocol": 1, "id": "req-clr", "method": "clear_session", "params": {}})
    assert clr["ok"] is True
    assert clr["result"]["cleared_packets"] >= 1
