"""A8 Contract Verification & Comprehensive End-to-End Acceptance Suite."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
import pytest

from docuready.domain.enums import (
    DocumentLifecycleState,
    MatchGrade,
    Readiness,
    SlotState,
    Status,
)
from docuready.domain.models import Severity, SlotStatusSummary
from docuready.report.exporter import (
    export_audit_report_json,
    generate_readiness_summary_markdown,
)
from docuready.report.redact import redact_audit_result_dict
from docuready.workflow import ApplicantWorkflowManager, WorkflowStage

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PKT_CLEAN = _REPO_ROOT / "synthetic_data" / "pkt_01_clean"
_PKT_DOB_CONFLICT = _REPO_ROOT / "synthetic_data" / "pkt_03_dob_conflict"


def test_a8_python_enums_and_serialized_dto_match_interface_contract():
    assert {s.value for s in Status} == {
        "FAIL",
        "WARN",
        "REVIEW",
        "PASS",
        "MISSING",
        "NOT_APPLICABLE",
    }
    assert {s.value for s in Severity} == {
        "FATAL",
        "CRITICAL",
        "REVIEW",
        "WARNING",
        "INFO",
    }
    assert {m.value for m in MatchGrade} == {
        "EXACT",
        "COMPATIBLE",
        "CONFLICT",
        "AMBIGUOUS",
    }
    assert {s.value for s in SlotState} == {
        "VALID",
        "MISSING",
        "OPTIONAL_ABSENT",
        "MISMATCHED",
        "UNCERTAIN",
        "DUPLICATE",
        "UNSUPPORTED",
    }
    assert {r.value for r in Readiness} == {
        "NOT_READY",
        "NEEDS_CHECKS",
        "NO_ISSUES_FOUND",
    }

    slot = SlotStatusSummary(
        slot_id="ration_card",
        display_name="Ration Card",
        scheme_id="odisha.subhadra",
        required=False,
        state=SlotState.OPTIONAL_ABSENT,
        satisfied=True,
    )
    dumped = slot.model_dump(mode="json")
    for key in (
        "slot_id",
        "display_name",
        "scheme_id",
        "required",
        "state",
        "satisfied",
        "assigned_document",
        "detected_type",
        "duplicate_documents",
        "reason_code",
        "reason",
        "needs_review",
        "action_required",
    ):
        assert key in dumped
    assert dumped["assigned_document"] is None
    assert dumped["detected_type"] is None
    assert dumped["reason_code"] is None
    assert dumped["duplicate_documents"] == []


def test_a8_full_workflow_e2e_lifecycle_isolation_and_export(tmp_path: Path):
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")

    # 1. Start & switch scheme
    s0 = mgr.start_application("odisha.subhadra", as_of="2026-11-13")
    s1 = mgr.select_scheme(s0.app_id, "generic.demo")
    assert s1.scheme_id == "generic.demo"

    # 2. Isolated second session (optional_absent in odisha.subhadra, duplicate + missing in generic.demo)
    iso = mgr.start_application("odisha.subhadra", as_of="2024-10-01")
    dup_a = tmp_path / "income_cert.pdf"
    dup_b = tmp_path / "income_cert_copy.pdf"
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", dup_a)
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", dup_b)
    mgr.add_documents(iso.app_id, [str(dup_a), str(dup_b)])
    iso_exec = mgr.execute_scheme(iso.app_id)
    iso_slots = {s.slot_id: s for s in iso_exec.slot_statuses}
    assert iso_slots["ration_card"].state == SlotState.OPTIONAL_ABSENT
    assert iso_slots["income_certificate"].state == SlotState.DUPLICATE

    mgr.select_scheme(iso.app_id, "generic.demo")
    iso_generic = mgr.execute_scheme(iso.app_id)
    iso_generic_slots = {s.slot_id: s for s in iso_generic.slot_statuses}
    assert iso_generic_slots["income_certificate"].state == SlotState.DUPLICATE
    assert iso_generic_slots["caste_certificate"].state == SlotState.MISSING

    # 3. Primary session: add conflicted packet -> validate -> audit -> replace -> re-audit
    files = [str(p) for p in sorted(_PKT_DOB_CONFLICT.glob("*.pdf"))]
    s2, up = mgr.add_documents(s0.app_id, files)
    assert len(up.accepted) == 6
    s3 = mgr.validate_documents(s0.app_id)
    assert s3.stage == WorkflowStage.VALIDATED
    s4 = mgr.execute_scheme(s0.app_id)
    assert s4.audit_result is not None
    assert s4.audit_result["readiness"] == s4.audit_result["overall_status"]
    assert "documents" not in s4.audit_result

    # Failed replacement (bad extension) preserves prior valid state
    bad_file = tmp_path / "bad.txt"
    bad_file.write_text("bad", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file format"):
        mgr.replace_document(s0.app_id, str(bad_file), slot_id="marksheet", reaudit=True)
    assert mgr.get_session(s0.app_id).audit_result == s4.audit_result

    # Valid replacement resolves DOB mismatch
    s5 = mgr.replace_document(
        s0.app_id,
        str(_PKT_CLEAN / "marksheet.pdf"),
        slot_id="marksheet",
        reaudit=True,
    )
    assert s5.audit_stale is False
    assert len(s5.replacement_history) == 1
    assert sum(1 for d in s5.documents if d.state == DocumentLifecycleState.SUPERSEDED) == 1
    dob_finding = next(f for f in s5.audit_result["findings"] if f["rule_id"] == "RULE-DOB-01")
    assert dob_finding["status"] == "PASS"

    # 4. Verify Pipeline export redaction consistency on same packet
    from docuready.pipeline import AuditPipeline

    pipe = AuditPipeline(pack_dir=_REPO_ROOT / "packs" / "generic.demo", allow_draft=True)
    res, _ = pipe.load_and_audit_packet(str(mgr.base_workspace / s0.app_id), packet_id=s0.app_id)
    pub = redact_audit_result_dict(res.to_public_dict(canonical=True))
    assert pub["readiness"] == pub["overall_status"]
    assert set(pub["summary_counts"].keys()) == {s.value for s in Status}

    json_out = tmp_path / "a8_report.json"
    export_audit_report_json(res, str(json_out), redact=True, canonical=True)
    loaded = json.loads(json_out.read_text(encoding="utf-8"))
    assert loaded["readiness"] == loaded["overall_status"]

    md_out = generate_readiness_summary_markdown(res, redact=True, canonical=True)
    assert "Privacy Notice: This report has been redacted" in md_out
