"""Regression & integration tests for Work Package A6: Complete Applicant Workflow."""

from __future__ import annotations

import shutil
from pathlib import Path
import pytest

from docuready.domain.enums import SlotState, Status
from docuready.workflow import (
    ApplicantWorkflowManager,
    WorkflowStage,
    get_scheme_metadata,
    list_available_schemes,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PKT_CLEAN = _REPO_ROOT / "synthetic_data" / "pkt_01_clean"
_PKT_MISSING = _REPO_ROOT / "synthetic_data" / "pkt_05_missing_certificate"
_PKT_DOB_CONFLICT = _REPO_ROOT / "synthetic_data" / "pkt_03_dob_conflict"


def test_list_and_get_schemes_from_real_packs_and_fail_closed_on_unknown():
    schemes = list_available_schemes()
    ids = [s.scheme_id for s in schemes]
    assert "generic.demo" in ids
    assert "odisha.subhadra" in ids

    subhadra = get_scheme_metadata("odisha.subhadra")
    rc = [s for s in subhadra.slots if s.slot_id == "ration_card"][0]
    assert rc.required is False

    with pytest.raises(ValueError, match="Unsupported"):
        get_scheme_metadata("nonexistent.scheme")


def test_applicant_workflow_happy_path_and_scheme_switching(tmp_path: Path):
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")
    assert session.app_id.startswith("app-")
    assert session.stage == WorkflowStage.SCHEME_SELECTED
    assert len(session.scheme_metadata.slots) == 6

    files = [str(p) for p in sorted(_PKT_CLEAN.glob("*.pdf"))]
    session, upload_res = mgr.add_documents(session.app_id, files)
    assert len(upload_res.accepted) == 6
    assert upload_res.rejected == []
    assert session.stage == WorkflowStage.READY_FOR_VALIDATION

    validated = mgr.validate_documents(session.app_id)
    assert validated.stage == WorkflowStage.VALIDATED
    assert all(s.state == SlotState.VALID for s in validated.slot_statuses)

    executed = mgr.execute_scheme(session.app_id)
    assert executed.stage == WorkflowStage.REVIEW_REQUIRED
    assert executed.audit_result is not None
    assert executed.audit_result["scheme_name"] == "generic.demo"
    assert len(executed.audit_result["findings"]) > 0

    # Switching scheme clears stale audit & slot results
    switched = mgr.select_scheme(session.app_id, "odisha.subhadra")
    assert switched.scheme_id == "odisha.subhadra"
    assert switched.audit_result is None
    assert switched.slot_statuses == []
    assert switched.stage == WorkflowStage.READY_FOR_VALIDATION


def test_upload_rejection_and_recoverable_error_preserve_existing_session(tmp_path: Path):
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")

    bad_txt = tmp_path / "notes.txt"
    bad_txt.write_text("not a pdf", encoding="utf-8")
    empty_pdf = tmp_path / "empty.pdf"
    empty_pdf.write_bytes(b"")

    s1, up1 = mgr.add_documents(session.app_id, [str(bad_txt), str(empty_pdf), str(tmp_path / "missing.pdf")])
    assert up1.accepted == []
    assert len(up1.rejected) == 3
    assert s1.stage == WorkflowStage.RECOVERABLE_ERROR

    # Recover by uploading a valid document
    s2, up2 = mgr.add_documents(session.app_id, [str(_PKT_CLEAN / "income_cert.pdf")])
    assert up2.accepted == ["income_cert.pdf"]
    assert s2.stage == WorkflowStage.READY_FOR_VALIDATION


def test_missing_mismatch_duplicate_and_cross_app_isolation(tmp_path: Path):
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")
    app_a = mgr.start_application("generic.demo", as_of="2026-11-13")
    app_b = mgr.start_application("odisha.subhadra", as_of="2024-10-01")

    # App A: missing caste_cert + duplicate income_cert
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", tmp_path / "income_cert.pdf")
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", tmp_path / "income_cert_dup.pdf")
    mgr.add_documents(app_a.app_id, [str(tmp_path / "income_cert.pdf"), str(tmp_path / "income_cert_dup.pdf")])
    res_a = mgr.execute_scheme(app_a.app_id)
    by_id_a = {s.slot_id: s for s in res_a.slot_statuses}
    assert by_id_a["income_certificate"].state == SlotState.DUPLICATE
    assert by_id_a["caste_certificate"].state == SlotState.MISSING

    # App B remains isolated with 0 staged documents and fails closed on execute
    assert mgr.get_session(app_b.app_id).staged_documents == []
    with pytest.raises(ValueError, match="No documents staged"):
        mgr.execute_scheme(app_b.app_id)
    assert mgr.get_session(app_b.app_id).stage == WorkflowStage.RECOVERABLE_ERROR

    # Unknown app_id rejected
    with pytest.raises(KeyError):
        mgr.get_session("app-does-not-exist")


def test_sidecar_a6_workflow_protocol_end_to_end(monkeypatch, tmp_path: Path):
    from sidecar.docuready_sidecar import PROTOCOL_VERSION, _handle

    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(_REPO_ROOT / "synthetic_data"))

    r_list = _handle({"protocol": PROTOCOL_VERSION, "id": "a6-1", "method": "list_schemes", "params": {}})
    assert r_list["ok"] is True
    assert any(s["scheme_id"] == "generic.demo" for s in r_list["result"]["schemes"])

    r_start = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-2",
        "method": "workflow_start",
        "params": {"scheme_id": "generic.demo", "as_of": "2026-11-13"},
    })
    assert r_start["ok"] is True
    app_id = r_start["result"]["session"]["app_id"]

    r_add = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-3",
        "method": "workflow_add_documents",
        "params": {
            "app_id": app_id,
            "file_paths": [str(p) for p in sorted(_PKT_CLEAN.glob("*.pdf"))],
        },
    })
    assert r_add["ok"] is True
    assert len(r_add["result"]["upload"]["accepted"]) == 6

    r_exec = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-4",
        "method": "workflow_execute",
        "params": {"app_id": app_id},
    })
    assert r_exec["ok"] is True
    sess = r_exec["result"]["session"]
    assert sess["audit_result"]["scheme_name"] == "generic.demo"
    assert sess["stage"] in (WorkflowStage.RESULTS_AVAILABLE.value, WorkflowStage.REVIEW_REQUIRED.value)

    # Validate & get_session & select_scheme over sidecar protocol
    r_val = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-5",
        "method": "workflow_validate",
        "params": {"app_id": app_id},
    })
    assert r_val["ok"] is True
    assert len(r_val["result"]["session"]["slot_statuses"]) == 6

    r_get = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-6",
        "method": "workflow_get_session",
        "params": {"app_id": app_id},
    })
    assert r_get["ok"] is True
    assert r_get["result"]["session"]["app_id"] == app_id

    r_sel = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-7",
        "method": "workflow_select_scheme",
        "params": {"app_id": app_id, "scheme_id": "odisha.subhadra"},
    })
    assert r_sel["ok"] is True
    assert r_sel["result"]["session"]["scheme_id"] == "odisha.subhadra"
    assert r_sel["result"]["session"]["audit_result"] is None

    # Workspace path restriction enforced for workflow_add_documents
    outside_file = tmp_path / "outside.pdf"
    outside_file.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with pytest.raises(ValueError, match="outside the managed workspace"):
        _handle({
            "protocol": PROTOCOL_VERSION,
            "id": "a6-8",
            "method": "workflow_add_documents",
            "params": {"app_id": app_id, "file_paths": [str(outside_file)]},
        })

    # Unknown app_id fails closed
    with pytest.raises(KeyError):
        _handle({
            "protocol": PROTOCOL_VERSION,
            "id": "a6-9",
            "method": "workflow_get_session",
            "params": {"app_id": "app-missing"},
        })

    # Staged file inside managed workspace is accepted while symlink outside is rejected
    managed_root = _REPO_ROOT / "synthetic_data"
    staged_dir = tmp_path / "ws_root"
    staged_dir.mkdir()
    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(staged_dir))
    staged_pdf = staged_dir / "extra_ration_card.pdf"
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", staged_pdf)

    r_staged = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a6-10",
        "method": "workflow_add_documents",
        "params": {"app_id": app_id, "file_paths": [str(staged_pdf)]},
    })
    assert r_staged["ok"] is True
    assert "extra_ration_card.pdf" in r_staged["result"]["upload"]["accepted"]

    # Symlink escape test (when OS allows symlinks)
    outside_target = tmp_path / "secret_outside.pdf"
    outside_target.write_bytes(b"%PDF-1.4\n%%EOF\n")
    link_path = staged_dir / "escape.pdf"
    try:
        link_path.symlink_to(outside_target)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(ValueError, match="outside the managed workspace"):
            _handle({
                "protocol": PROTOCOL_VERSION,
                "id": "a6-11",
                "method": "workflow_add_documents",
                "params": {"app_id": app_id, "file_paths": [str(link_path)]},
            })
