"""P1 backend correctness & data-integrity regression tests for PR #105."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest

from docuready.domain.models import DocumentType
from docuready.ingest.extractor import DocumentExtractor
from docuready.pipeline import AuditCancelledError, AuditPipeline
from docuready.workflow import (
    ApplicantWorkflowManager,
    WorkflowStage,
    cleanup_orphaned_owned_workspaces,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# Priority A: Pipeline duplicate-slot transactionality & source binding
# ---------------------------------------------------------------------------


def test_pipeline_duplicate_slots_transactional_and_isolated(tmp_path: Path) -> None:
    pkt_a = tmp_path / "pkt_a"
    pkt_b = tmp_path / "pkt_b"
    pkt_a.mkdir()
    pkt_b.mkdir()

    _make_pdf(
        pkt_a / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    _make_pdf(
        pkt_a / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )
    _make_pdf(
        pkt_a / "income_cert_extra.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )

    _make_pdf(
        pkt_b / "application_form.pdf",
        "Applicant Full Name: Asha Devi\nDate of Birth (DOB): 02/02/2000\nDeclared Annual Family Income: 80000",
    )
    _make_pdf(
        pkt_b / "income_cert.pdf",
        "Applicant Name: Asha Devi\nAnnual Family Income: 80000\nIssue Date: 01/01/2026",
    )

    new_app_a = _make_pdf(
        tmp_path / "application_form_v2.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )

    pipeline = AuditPipeline(pack_dir=str(REPO_ROOT / "packs" / "odisha.subhadra"), as_of=date(2024, 10, 1))

    # 1. Successful audit A with duplicate income_certificate slot
    res_a, docs_a = pipeline.load_and_audit_packet(pkt_a, packet_id="PKT_A", as_of=date(2024, 10, 1))
    dup_a = next(s for s in res_a.slot_statuses if s.slot_id == "income_certificate")
    assert dup_a.state.value == "DUPLICATE"
    assert len(dup_a.duplicate_documents) == 2

    # 2. Successful audit B without duplicates
    res_b, docs_b = pipeline.load_and_audit_packet(pkt_b, packet_id="PKT_B", as_of=date(2024, 10, 1))
    slot_b = next(s for s in res_b.slot_statuses if s.slot_id == "income_certificate")
    assert slot_b.state.value != "DUPLICATE"
    assert slot_b.duplicate_documents == []

    # 3. Cancelled subsequent audit of PKT_A must not overwrite PKT_A's duplicate metadata
    cancelled = False
    orig_validate = pipeline.engine.validate_packet

    def _cancel_after_validate(*args, **kwargs):
        nonlocal cancelled
        out = orig_validate(*args, **kwargs)
        cancelled = True
        return out

    with patch.object(pipeline.engine, "validate_packet", side_effect=_cancel_after_validate):
        with pytest.raises(AuditCancelledError):
            pipeline.load_and_audit_packet(
                pkt_b, packet_id="PKT_A", as_of=date(2024, 10, 1), cancel_check=lambda: cancelled
            )
    assert DocumentType.INCOME_CERT in pipeline._last_duplicate_slots["PKT_A"]

    # 4. Re-audit of A with a fresh output packet_id AFTER B was processed must preserve A's duplicates
    reaudit_a, _ = pipeline.replace_document_and_reaudit(
        current_docs=docs_a,
        replacement_file_path=str(new_app_a),
        doc_type=DocumentType.APPLICATION_FORM,
        packet_id="REMEDIATED_A",
        as_of=date(2024, 10, 1),
    )
    dup_rem = next(s for s in reaudit_a.slot_statuses if s.slot_id == "income_certificate")
    assert dup_rem.state.value == "DUPLICATE"
    assert len(dup_rem.duplicate_documents) == 2

    # 5. Reusing A's output ID must not override B's empty duplicate map.
    reaudit_b, _ = pipeline.replace_document_and_reaudit(
        current_docs=docs_b,
        replacement_file_path=str(new_app_a),
        doc_type=DocumentType.APPLICATION_FORM,
        packet_id="PKT_A",
        as_of=date(2024, 10, 1),
    )
    slot_rem_b = next(s for s in reaudit_b.slot_statuses if s.slot_id == "income_certificate")
    assert slot_rem_b.state.value != "DUPLICATE"
    assert slot_rem_b.duplicate_documents == []

    # 6. A later audit at the same paths must not change the source audit's metadata.
    (pkt_a / "income_cert_extra.pdf").unlink()
    pipeline.load_and_audit_packet(pkt_a, packet_id="PKT_A")
    older_a, _ = pipeline.replace_document_and_reaudit(
        docs_a, str(new_app_a), DocumentType.APPLICATION_FORM,
    )
    older_slot = next(s for s in older_a.slot_statuses if s.slot_id == "income_certificate")
    assert older_slot.state.value == "DUPLICATE"

    cleared_a, _ = pipeline.replace_document_and_reaudit(
        docs_a, str(new_app_a), DocumentType.APPLICATION_FORM, duplicate_slots={},
    )
    cleared_slot = next(s for s in cleared_a.slot_statuses if s.slot_id == "income_certificate")
    assert cleared_slot.state.value != "DUPLICATE"
    assert cleared_slot.duplicate_documents == []


# ---------------------------------------------------------------------------
# Priority B1: Case-insensitive replacement filename collision
# ---------------------------------------------------------------------------


def test_workflow_replace_case_insensitive_collision_preserves_other_active_file(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")

    marksheet = _make_pdf(tmp_path / "marksheet.pdf", "Applicant Name: Priya Nair\nRoll No: 12345")
    income = _make_pdf(
        tmp_path / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )
    income_hash_before = _sha256(income)

    added, _ = mgr.add_documents(session.app_id, [str(marksheet), str(income)])
    marksheet_doc = next(d for d in added.documents if d.file_name == "marksheet.pdf")
    income_doc = next(d for d in added.documents if d.file_name == "income_cert.pdf")

    # Replacement for marksheet uses differently cased INCOME_CERT.pdf with distinct content
    replacement = _make_pdf(tmp_path / "INCOME_CERT.pdf", "Applicant Name: Priya Nair\nRoll No: 99999")
    updated = mgr.replace_document(
        session.app_id,
        str(replacement),
        target_doc_id=marksheet_doc.doc_id,
        reaudit=False,
    )

    ws_dir = mgr._sessions[session.app_id].workspace_dir
    active_income_path = ws_dir / income_doc.stored_name
    assert active_income_path.is_file()
    assert _sha256(active_income_path) == income_hash_before

    new_doc = next(d for d in updated.documents if d.replaces_doc_id == marksheet_doc.doc_id)
    assert new_doc.stored_name != income_doc.stored_name
    assert new_doc.stored_name.lower() != income_doc.stored_name.lower()
    assert (ws_dir / new_doc.stored_name).is_file()
    assert len(updated.replacement_history) == 1


# ---------------------------------------------------------------------------
# Priority B2: Transactional date-changing validation
# ---------------------------------------------------------------------------


def test_workflow_date_changing_validation_transactional(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")
    app_form = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    mgr.add_documents(session.app_id, [str(app_form)])
    executed = mgr.execute_scheme(session.app_id, as_of="2026-11-13")
    assert executed.audit_result is not None
    assert len(executed.slot_statuses) > 0

    # 1. Failed date-changing validation preserves prior accepted audit and slot statuses
    with patch.object(mgr, "_run_pipeline", side_effect=RuntimeError("transient failure")):
        with pytest.raises(RuntimeError, match="transient failure"):
            mgr.validate_documents(session.app_id, as_of="2026-11-14")
    after_fail = mgr.get_session(session.app_id)
    assert after_fail.as_of == "2026-11-13"
    assert after_fail.audit_result is not None
    assert len(after_fail.slot_statuses) == len(executed.slot_statuses)
    assert after_fail.stage == WorkflowStage.RECOVERABLE_ERROR
    assert after_fail.last_error == "transient failure"

    # 2. Cancelled date-changing validation preserves prior accepted state
    with pytest.raises(AuditCancelledError):
        mgr.validate_documents(session.app_id, as_of="2026-11-15", cancel_check=lambda: True)
    after_cancel = mgr.get_session(session.app_id)
    assert after_cancel.as_of == "2026-11-13"
    assert after_cancel.audit_result is not None
    assert len(after_cancel.slot_statuses) == len(executed.slot_statuses)

    # 3. Successful date-changing validation commits new date and invalidates incompatible audit
    after_ok = mgr.validate_documents(session.app_id, as_of="2026-11-14")
    assert after_ok.as_of == "2026-11-14"
    assert after_ok.audit_result is None
    assert after_ok.audit_stale is True
    assert after_ok.last_error is None

    # 4. Unchanged date validation succeeds without error
    after_same = mgr.validate_documents(session.app_id, as_of="2026-11-14")
    assert after_same.as_of == "2026-11-14"
    assert after_same.last_error is None


# ---------------------------------------------------------------------------
# Priority C1 & C2: Sidecar cancellation request_id & RPC method validation
# ---------------------------------------------------------------------------


def test_sidecar_cancel_rejects_invalid_request_id_and_preserves_other_ops() -> None:
    import sidecar.docuready_sidecar as sc

    with sc._ACTIVE_LOCK:
        sc._OPERATIONS_BY_REQ_ID.clear()
        sc._OPS_BY_TARGET.clear()

    ev1 = sc._register_operation("req-1", "app-111111111111")
    ev2 = sc._register_operation("req-2", "app-111111111111")
    try:
        for bad_req_id in (None, "", "   ", 123, ["req-1"]):
            res = sc._handle({
                "protocol": 1,
                "id": "c-bad",
                "method": "cancel_audit",
                "params": {"target_id": "app-111111111111", "request_id": bad_req_id},
            })
            assert res["ok"] is False
            assert res["error"]["code"] == "INVALID_REQUEST"
            assert not ev1.is_set()
            assert not ev2.is_set()

        res_unmatched = sc._handle({
            "protocol": 1,
            "id": "c-unmatched",
            "method": "cancel_audit",
            "params": {"target_id": "app-111111111111", "request_id": " req-1 "},
        })
        assert res_unmatched["ok"] is False
        assert res_unmatched["error"]["code"] == "NO_ACTIVE_AUDIT"
        assert not ev1.is_set()
        assert not ev2.is_set()

        # Valid request_id cancels ONLY req-1
        res_ok = sc._handle({
            "protocol": 1,
            "id": "c-one",
            "method": "cancel_audit",
            "params": {"target_id": "app-111111111111", "request_id": "req-1"},
        })
        assert res_ok["ok"] is True
        assert ev1.is_set()
        assert not ev2.is_set()
    finally:
        sc._unregister_operation("req-1")
        sc._unregister_operation("req-2")


def test_sidecar_non_string_method_rejected_and_reader_stays_alive() -> None:
    from tests.test_pr105_final_hardening import _BoundedSidecarClient

    cmd = [sys.executable, str(REPO_ROOT / "sidecar" / "docuready_sidecar.py"), "--stdio"]
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    with _BoundedSidecarClient(cmd, env=env) as client:
        client.send({"protocol": 1, "id": "bad-arr", "method": ["health"], "params": {}})
        client.send({"protocol": 1, "id": "h-after", "method": "health", "params": {}})
        frames = client.read_until_ids({"bad-arr", "h-after"}, timeout=10.0)
        assert frames["bad-arr"]["ok"] is False
        assert frames["bad-arr"]["error"]["code"] == "INVALID_REQUEST"
        assert frames["h-after"]["ok"] is True

        client.send({"protocol": 1, "id": "sd-after", "method": "shutdown", "params": {}})
        sd = client.read_until_ids({"sd-after"}, timeout=5.0)["sd-after"]
        assert sd["ok"] is True
        assert client.wait_exit(timeout=5.0) == 0


# ---------------------------------------------------------------------------
# Priority D: Indic & English applicant-name extraction (CO-APPLICANT fix)
# ---------------------------------------------------------------------------


def test_extractor_excludes_co_applicant_and_preserves_indic_and_table_labels() -> None:
    extractor = DocumentExtractor()

    class _MockPage:
        def __init__(self, text: str) -> None:
            self._text = text

        def get_text(self, *_args, **_kwargs) -> str:
            return self._text

        def search_for(self, *_args, **_kwargs):
            return []

    cases = [
        ("CO-APPLICANT: Suresh Sharma\nनाम: रमेश नायक", "रमेश नायक"),
        ("APPLICANT: Priya Nair", "PRIYA NAIR"),
        ("| APPLICANT: Priya Nair |", "PRIYA NAIR"),
        ("| नाम: सुरेश शर्मा |", "सुरेश शर्मा"),
        ("आवेदक का नाम: मोहन दास", "मोहन दास"),
        ("ଆବେଦନକାରୀଙ୍କ ନାମ: ସୀତା ଦେବୀ", "ସୀତା ଦେବୀ"),
        ("नाम:\nसुरेश शर्मा", "सुरेश शर्मा"),
        ("पिता का नाम: रमेश शर्मा\nनाम: सुरेश शर्मा", "सुरेश शर्मा"),
    ]
    for raw_text, expected in cases:
        fields = extractor._parse_fields_vector([_MockPage(raw_text)], DocumentType.INCOME_CERT, "doc.pdf")
        assert fields["applicant_name"].normalized_value == expected, f"Failed for {raw_text!r}"


# ---------------------------------------------------------------------------
# Priority E & F: Owned workspace cleanup & orphan recovery
# ---------------------------------------------------------------------------


def test_workflow_cleanup_owned_workspace_and_orphan_recovery(tmp_path: Path) -> None:
    # 1. Caller-provided workspace must never be deleted
    caller_dir = tmp_path / "caller_ws"
    caller_mgr = ApplicantWorkflowManager(base_workspace=caller_dir)
    assert caller_mgr.cleanup_owned_workspace() is False
    assert caller_dir.is_dir()

    # 2. Owned workspace cleanup succeeds and is idempotent
    owned_mgr = ApplicantWorkflowManager(base_workspace=None)
    owned_dir = owned_mgr.base_workspace
    assert owned_dir.is_dir()
    assert (owned_dir / ".docuready-sidecar-owner.json").is_file()
    assert owned_mgr.cleanup_owned_workspace() is True
    assert not owned_dir.exists()
    assert owned_mgr.cleanup_owned_workspace() is True

    # 3. Cleanup failure is NOT suppressed
    fail_mgr = ApplicantWorkflowManager(base_workspace=None)
    fail_mgr.start_application("generic.demo")
    try:
        with patch.object(shutil, "rmtree", side_effect=PermissionError("locked")):
            with pytest.raises(PermissionError, match="locked"):
                fail_mgr.cleanup_owned_workspace()
    finally:
        if fail_mgr.base_workspace.exists():
            shutil.rmtree(fail_mgr.base_workspace)

    # 4. Orphan recovery removes only dead-PID managed docuready-wf-* dirs
    temp_root = tmp_path / "orphan_root"
    temp_root.mkdir()
    dead_ws = temp_root / "docuready-wf-dead"
    dead_ws.mkdir()
    (dead_ws / ".docuready-sidecar-owner.json").write_text(
        json.dumps({"pid": 99999999, "managed": True}), encoding="utf-8"
    )
    (dead_ws / "secret.pdf").write_bytes(b"%PDF-1.4")

    live_ws = temp_root / "docuready-wf-live"
    live_ws.mkdir()
    (live_ws / ".docuready-sidecar-owner.json").write_text(
        json.dumps({"pid": os.getpid(), "managed": True}), encoding="utf-8"
    )

    unmarked_ws = temp_root / "docuready-wf-unmarked"
    unmarked_ws.mkdir()

    removed = cleanup_orphaned_owned_workspaces(temp_root=temp_root)
    assert removed == 1
    assert not dead_ws.exists()
    assert live_ws.is_dir()
    assert unmarked_ws.is_dir()
