"""Regression tests for Work Package A5: Canonical Document-Slot Contract & Validation."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from docuready.domain.enums import Readiness, ReasonCode, SlotState, Status
from docuready.domain.models import DocumentType, ExtractedDocument, ExtractedField
from docuready.pipeline import AuditPipeline
from docuready.rules.engine import PackExecutionEngine

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PKT_CLEAN = _REPO_ROOT / "synthetic_data" / "pkt_01_clean"
_PKT_MISSING = _REPO_ROOT / "synthetic_data" / "pkt_05_missing_certificate"
_SUBHADRA_PACK = _REPO_ROOT / "packs" / "odisha.subhadra"


def test_generic_demo_slot_statuses_and_determinism():
    p1 = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    p2 = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")

    res1, _ = p1.load_and_audit_packet(str(_PKT_CLEAN), packet_id="A5_DEMO_1")
    res2, _ = p2.load_and_audit_packet(str(_PKT_CLEAN), packet_id="A5_DEMO_2")

    assert len(res1.slot_statuses) == 6
    assert [s.model_dump() for s in res1.slot_statuses] == [s.model_dump() for s in res2.slot_statuses]
    assert all(s.required is True for s in res1.slot_statuses)
    assert all(s.state == SlotState.VALID and s.satisfied is True for s in res1.slot_statuses)

    pub = res1.to_public_dict(canonical=True)
    assert "slot_statuses" in pub
    assert len(pub["slot_statuses"]) == 6


def test_missing_required_slot_detected_and_never_satisfied():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    res, _ = pipeline.load_and_audit_packet(str(_PKT_MISSING), packet_id="A5_MISSING")
    by_id = {s.slot_id: s for s in res.slot_statuses}
    assert by_id["caste_certificate"].required is True
    assert by_id["caste_certificate"].state == SlotState.MISSING
    assert by_id["caste_certificate"].satisfied is False
    assert by_id["caste_certificate"].action_required is True
    assert by_id["caste_certificate"].reason_code == ReasonCode.DOC_ABSENT.value


def test_subhadra_ration_card_remains_optional_and_non_blocking():
    pipeline = AuditPipeline(as_of=date(2024, 10, 1), pack_dir=_SUBHADRA_PACK)
    res, _ = pipeline.load_and_audit_packet(str(_PKT_MISSING), packet_id="A5_SUBHADRA_OPT")
    by_id = {s.slot_id: s for s in res.slot_statuses}

    assert "ration_card" in by_id
    rc = by_id["ration_card"]
    assert rc.required is False
    assert rc.state == SlotState.OPTIONAL_ABSENT
    assert rc.action_required is False
    assert rc.needs_review is False
    assert not any("ration_card" in f.documents_involved for f in res.findings)


def test_mismatched_vs_uncertain_and_unsupported_slots_distinguished(tmp_path: Path):
    # Confirmed mismatch: caste_cert.pdf placed in income_cert.pdf slot
    pkt_mismatch = tmp_path / "pkt_mismatch"
    pkt_mismatch.mkdir()
    shutil.copy(_PKT_CLEAN / "caste_cert.pdf", pkt_mismatch / "income_cert.pdf")
    shutil.copy(_PKT_CLEAN / "application_form.pdf", pkt_mismatch / "application_form.pdf")

    pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    res_mis, _ = pipeline.load_and_audit_packet(str(pkt_mismatch), packet_id="A5_MISMATCH")
    by_id_mis = {s.slot_id: s for s in res_mis.slot_statuses}
    inc_slot = by_id_mis["income_certificate"]
    assert inc_slot.state == SlotState.MISMATCHED
    assert inc_slot.satisfied is False
    assert inc_slot.detected_type == DocumentType.CASTE_CERT.value
    assert inc_slot.reason_code == ReasonCode.WRONG_DOCUMENT_TYPE.value
    assert inc_slot.assigned_document == "income_cert.pdf"

    # Uncertain classification: ambiguous non-empty text
    engine = PackExecutionEngine(_REPO_ROOT / "packs" / "generic.demo", allow_draft=True)
    uncertain_doc = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path="ambiguous.pdf",
        status="VALID",
        raw_text="Some generic unreadable administrative note without clear anchors.",
        fields={},
    )
    res_unc = engine.validate_packet("A5_UNCERTAIN", {DocumentType.INCOME_CERT: uncertain_doc})
    by_id_unc = {s.slot_id: s for s in res_unc.slot_statuses}
    assert by_id_unc["income_certificate"].state == SlotState.UNCERTAIN
    assert by_id_unc["income_certificate"].reason_code == ReasonCode.EVIDENCE_UNCERTAIN.value

    # Unsupported document type in generic.demo (AADHAAR not in generic.demo doc_slots)
    aadhaar_doc = ExtractedDocument(
        doc_type=DocumentType.AADHAAR,
        file_path="aadhaar.pdf",
        status="VALID",
        raw_text="UNIQUE IDENTIFICATION AUTHORITY OF INDIA AADHAAR",
        fields={"applicant_name": ExtractedField(field_name="applicant_name", raw_value="A", confidence=0.95)},
    )
    res_unsup = engine.validate_packet("A5_UNSUP", {DocumentType.AADHAAR: aadhaar_doc})
    by_id_unsup = {s.slot_id: s for s in res_unsup.slot_statuses}
    assert "aadhaar" in by_id_unsup
    assert by_id_unsup["aadhaar"].state == SlotState.UNSUPPORTED
    assert by_id_unsup["aadhaar"].needs_review is True


def test_duplicate_slot_uploads_preserved_and_flagged(tmp_path: Path):
    pkt_dup = tmp_path / "pkt_dup"
    pkt_dup.mkdir()
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", pkt_dup / "income_cert.pdf")
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", pkt_dup / "income_cert_duplicate.pdf")
    shutil.copy(_PKT_CLEAN / "application_form.pdf", pkt_dup / "application_form.pdf")

    pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    res, _ = pipeline.load_and_audit_packet(str(pkt_dup), packet_id="A5_DUP")
    by_id = {s.slot_id: s for s in res.slot_statuses}
    inc = by_id["income_certificate"]

    assert inc.state == SlotState.DUPLICATE
    assert inc.needs_review is True
    assert inc.action_required is True
    assert sorted(inc.duplicate_documents) == ["income_cert.pdf", "income_cert_duplicate.pdf"]
    assert any(f.rule_id == "RULE-SLOT-DUP" and f.resolved_status == Status.REVIEW.value for f in res.findings)


def test_sidecar_exposes_canonical_slot_statuses(monkeypatch):
    from sidecar.docuready_sidecar import PROTOCOL_VERSION, _handle

    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(_PKT_CLEAN.parent))
    resp = _handle(
        {
            "protocol": PROTOCOL_VERSION,
            "id": "a5-sidecar-slots",
            "method": "audit_packet",
            "params": {
                "packet_dir": str(_PKT_CLEAN),
                "packet_id": "SIDECAR_A5",
                "as_of": "2026-11-13",
                "scheme_id": "generic.demo",
            },
        }
    )
    assert resp["ok"] is True
    slots = resp["result"]["audit"].get("slot_statuses")
    assert isinstance(slots, list)
    assert len(slots) == 6
    assert all(s["state"] == "VALID" for s in slots)
