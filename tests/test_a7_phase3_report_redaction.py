"""A7 Phase 3 tests: Markdown remediation redaction, JSON/Markdown consistency, and public DTO contract."""

from __future__ import annotations

import json
from pathlib import Path

from docuready.domain.enums import MatchGrade, Raw, Readiness, Status
from docuready.domain.models import (
    AuditResult,
    EvidenceProvenance,
    Finding,
    FindingStatus,
    Severity,
)
from docuready.report.exporter import (
    export_audit_report_json,
    generate_readiness_summary_markdown,
)
from docuready.report.redact import redact_audit_result_dict


def _build_sample_audit_result(*, pack_status: str | None = None) -> AuditResult:
    finding = Finding(
        rule_id="RULE-DEMO-01",
        rule_name="Cross-Document Verification",
        status=FindingStatus.FAIL,
        severity=Severity.CRITICAL,
        penalty=25,
        field="APPLICANT_IDENTITY",
        documents_involved=["AADHAAR", "BANK_PASSBOOK", "INCOME_CERT"],
        message=(
            "Mismatch for 'Smruti Nayak' with Aadhaar 2345 6789 0123, "
            "phone +91 98765 43210, Account No: 9876543210123, income ₹ 2,50,000."
        ),
        evidence=[
            EvidenceProvenance(
                document_type="AADHAAR",
                file_name="aadhaar.pdf",
                page_number=1,
                bounding_box=[10.0, 20.0, 100.0, 40.0],
                raw_snippet="Name: Smruti Nayak UID 2345 6789 0123",
                extracted_field="AADHAAR_NO",
                extraction_method="NATIVE_VECTOR",
                ocr_confidence=0.98,
                ocr_lang="eng",
            )
        ],
        remediation=(
            "Update 'Smruti Nayak' details for Aadhaar 2345 6789 0123, "
            "phone +91 98765 43210, Account No: 9876543210123, income ₹ 2,50,000 "
            "in AADHAAR and BANK_PASSBOOK before submission."
        ),
        statutory_reference="Scheme Guidelines Clause 4.2",
        match_grade=MatchGrade.CONFLICT,
    )
    finding.set_resolution(
        raw=Raw.VIOLATED,
        status=Status.FAIL,
        reason_code="DEFECT_CONFIRMED",
        match_grade=MatchGrade.CONFLICT,
    )
    return AuditResult(
        packet_id="PKT_REDACT_01",
        scheme_name="generic.demo",
        readiness_score=75,
        overall_status=Readiness.NOT_READY,
        findings=[finding],
        summary_counts={"FAIL": 1},
        execution_time_ms=12.5,
        timestamp="2026-11-29T00:00:00",
        as_of="2026-11-29",
        pack_status=pack_status,
    )


def test_markdown_and_json_redact_remediation_consistently_by_default(tmp_path: Path):
    result = _build_sample_audit_result()

    # Markdown (default redact=True)
    md = generate_readiness_summary_markdown(result)
    assert "Privacy Notice: This report has been redacted" in md
    assert "[REDACTED EVIDENCE SNIPPET]" in md
    assert "Name: Smruti Nayak" not in md
    assert "2345 6789 0123" not in md
    assert "98765 43210" not in md
    assert "9876543210123" not in md
    assert "2,50,000" not in md
    assert "Smruti Nayak" not in md
    # Masked forms and technical identifiers preserved
    assert "XXXX-XXXX-0123" in md
    assert "••••••••10" in md
    assert "••••••••" in md
    assert "₹[REDACTED]" in md
    assert "'[REDACTED]'" in md
    assert "RULE-DEMO-01" in md
    assert "DEFECT_CONFIRMED" in md

    # JSON (default redact=True)
    json_path = tmp_path / "report.json"
    export_audit_report_json(result, str(json_path))
    data = json.loads(json_path.read_text(encoding="utf-8"))
    f_json = data["findings"][0]
    assert "Smruti Nayak" not in f_json["remediation"]
    assert "2345 6789 0123" not in f_json["remediation"]
    assert "98765 43210" not in f_json["remediation"]
    assert "9876543210123" not in f_json["remediation"]
    assert "2,50,000" not in f_json["remediation"]
    assert "XXXX-XXXX-0123" in f_json["remediation"]
    assert f_json["evidence"][0]["raw_snippet"] == "[REDACTED EVIDENCE SNIPPET]"
    assert f_json["rule_id"] == "RULE-DEMO-01"


def test_explicit_unredacted_opt_out_and_idempotency_and_immutability(tmp_path: Path):
    result = _build_sample_audit_result(pack_status="demo_snapshot")
    orig_msg = result.findings[0].message
    orig_rem = result.findings[0].remediation
    orig_snip = result.findings[0].evidence[0].raw_snippet

    # Explicit redact=False preserves raw text
    md_raw = generate_readiness_summary_markdown(result, redact=False)
    assert "Smruti Nayak" in md_raw
    assert "2345 6789 0123" in md_raw
    assert "Name: Smruti Nayak UID 2345 6789 0123" in md_raw

    # Public dict + redaction does not mutate AuditResult or input dict
    pub = result.to_public_dict(canonical=True)
    pub_snapshot = json.loads(json.dumps(pub))
    redacted_once = redact_audit_result_dict(pub)
    redacted_twice = redact_audit_result_dict(redacted_once)

    assert pub == pub_snapshot
    assert redacted_twice == redacted_once
    assert result.findings[0].message == orig_msg
    assert result.findings[0].remediation == orig_rem
    assert result.findings[0].evidence[0].raw_snippet == orig_snip

    # Public DTO contract checks
    assert "execution_time_ms" not in pub
    assert "timestamp" not in pub
    assert pub["readiness"] == "NOT_READY"
    assert pub["overall_status"] == "NOT_READY"
    assert "demo_snapshot_disclaimer" in pub
    assert "pack_status" not in pub
    assert "legacy_overall_status_snapshot" not in pub


def test_redact_audit_result_masks_slot_and_evidence_filenames(tmp_path: Path):
    from docuready.domain.enums import SlotState
    from docuready.domain.models import SlotStatusSummary

    result = _build_sample_audit_result()
    result.findings[0].evidence[0].file_name = "Smruti_Nayak_234567890123_aadhaar.pdf"
    result.slot_statuses = [
        SlotStatusSummary(
            slot_id="aadhaar_card",
            display_name="Aadhaar Card",
            scheme_id="generic.demo",
            required=True,
            state=SlotState.DUPLICATE,
            satisfied=False,
            assigned_document="Smruti_Nayak_aadhaar_front.pdf",
            detected_type="AADHAAR",
            duplicate_documents=[
                "Smruti_Nayak_aadhaar_front.pdf",
                "Ramesh_Nayak_aadhaar_9876543210.pdf",
            ],
            reason_code="DUPLICATE",
            reason="Multiple uploads found for Aadhaar Card.",
            needs_review=True,
            action_required=True,
        )
    ]

    json_path = tmp_path / "slot_redacted.json"
    export_audit_report_json(result, str(json_path), redact=True)
    raw_json = json_path.read_text(encoding="utf-8")
    for sensitive in (
        "Smruti_Nayak",
        "Ramesh_Nayak",
        "234567890123",
        "9876543210",
        "aadhaar_front",
    ):
        assert sensitive not in raw_json

    data = json.loads(raw_json)
    assert data["findings"][0]["evidence"][0]["file_name"] == "[REDACTED DOCUMENT]"
    slot = data["slot_statuses"][0]
    assert slot["assigned_document"] == "[REDACTED DOCUMENT]"
    assert slot["duplicate_documents"] == ["[REDACTED DOCUMENT 1]", "[REDACTED DOCUMENT 2]"]
    assert slot["state"] == "DUPLICATE"
