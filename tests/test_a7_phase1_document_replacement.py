"""Focused tests for A7 Phase 1: Backend Document Replacement & Re-audit Lifecycle."""

from __future__ import annotations

import shutil
from pathlib import Path
import pytest

from docuready.domain.enums import DocumentLifecycleState, SlotState, Status
from docuready.workflow import ApplicantWorkflowManager, WorkflowStage

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PKT_CLEAN = _REPO_ROOT / "synthetic_data" / "pkt_01_clean"
_PKT_DOB_CONFLICT = _REPO_ROOT / "synthetic_data" / "pkt_03_dob_conflict"


def _start_and_execute_dob_conflict(tmp_path: Path):
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")
    files = [str(p) for p in sorted(_PKT_DOB_CONFLICT.glob("*.pdf"))]
    session, upload_res = mgr.add_documents(session.app_id, files)
    assert len(upload_res.accepted) == 6
    executed = mgr.execute_scheme(session.app_id)
    assert executed.audit_result is not None
    return mgr, executed


def test_replace_active_document_preserves_original_and_reaudits(tmp_path: Path):
    mgr, before = _start_and_execute_dob_conflict(tmp_path)
    before_findings = {f["rule_id"]: f["status"] for f in before.audit_result["findings"]}
    assert before_findings.get("RULE-DOB-01") == Status.FAIL.value
    before_score = before.audit_result["readiness_score"]

    marksheet_doc = next(
        d for d in before.documents if d.slot_id == "marksheet" and d.state == DocumentLifecycleState.ACTIVE
    )
    ws_dir = mgr.base_workspace / before.app_id

    after = mgr.replace_document(
        app_id=before.app_id,
        target_doc_id=marksheet_doc.doc_id,
        new_file_path=str(_PKT_CLEAN / "marksheet.pdf"),
        reaudit=True,
    )

    assert len(after.documents) == 7
    old_doc = next(d for d in after.documents if d.doc_id == marksheet_doc.doc_id)
    new_doc = next(
        d
        for d in after.documents
        if d.slot_id == "marksheet" and d.state == DocumentLifecycleState.ACTIVE
    )

    assert old_doc.state == DocumentLifecycleState.SUPERSEDED
    assert old_doc.replaced_by_doc_id == new_doc.doc_id
    assert old_doc.superseded_at is not None
    assert old_doc.archived_path is not None
    assert (ws_dir / old_doc.archived_path).is_file()

    assert new_doc.state == DocumentLifecycleState.ACTIVE
    assert new_doc.version == 2
    assert new_doc.replaces_doc_id == old_doc.doc_id
    assert new_doc.stored_name in after.staged_documents
    assert (ws_dir / new_doc.stored_name).is_file()

    assert len(after.replacement_history) == 1
    ev = after.replacement_history[0]
    assert ev.replaced_doc_id == old_doc.doc_id
    assert ev.replacement_doc_id == new_doc.doc_id
    assert ev.reaudited is True

    assert after.audit_stale is False
    assert after.audit_result is not None
    after_findings = {f["rule_id"]: f["status"] for f in after.audit_result["findings"]}
    assert after_findings.get("RULE-DOB-01") == Status.PASS.value
    assert after.audit_result["readiness_score"] > before_score
    by_slot = {s.slot_id: s for s in after.slot_statuses}
    assert by_slot["marksheet"].state == SlotState.VALID

    # Session retrieval remains coherent
    fetched = mgr.get_session(before.app_id)
    assert fetched.model_dump(mode="json") == after.model_dump(mode="json")


def test_replace_without_reaudit_invalidates_stale_results(tmp_path: Path):
    mgr, before = _start_and_execute_dob_conflict(tmp_path)
    assert before.audit_result is not None

    after = mgr.replace_document(
        app_id=before.app_id,
        slot_id="marksheet",
        new_file_path=str(_PKT_CLEAN / "marksheet.pdf"),
        reaudit=False,
    )

    assert after.audit_result is None
    assert after.slot_statuses == []
    assert after.audit_stale is True
    assert after.stage == WorkflowStage.READY_FOR_VALIDATION
    assert after.replacement_history[-1].reaudited is False

    fetched = mgr.get_session(before.app_id)
    assert fetched.audit_result is None
    assert fetched.audit_stale is True


def test_successive_replacements_chain_a_b_c(tmp_path: Path):
    mgr, s0 = _start_and_execute_dob_conflict(tmp_path)
    doc_a = next(d for d in s0.documents if d.slot_id == "marksheet")

    alt_b = tmp_path / "marksheet_v2.pdf"
    shutil.copy(_PKT_CLEAN / "marksheet.pdf", alt_b)
    s1 = mgr.replace_document(s0.app_id, str(alt_b), target_doc_id=doc_a.doc_id, reaudit=True)
    doc_b = next(d for d in s1.documents if d.slot_id == "marksheet" and d.state == DocumentLifecycleState.ACTIVE)

    alt_c = tmp_path / "marksheet_v3.pdf"
    shutil.copy(_PKT_CLEAN / "marksheet.pdf", alt_c)
    s2 = mgr.replace_document(s1.app_id, str(alt_c), target_doc_id=doc_b.doc_id, reaudit=True)
    doc_c = next(d for d in s2.documents if d.slot_id == "marksheet" and d.state == DocumentLifecycleState.ACTIVE)

    by_id = {d.doc_id: d for d in s2.documents}
    assert by_id[doc_a.doc_id].state == DocumentLifecycleState.SUPERSEDED
    assert by_id[doc_a.doc_id].replaced_by_doc_id == doc_b.doc_id
    assert by_id[doc_b.doc_id].state == DocumentLifecycleState.SUPERSEDED
    assert by_id[doc_b.doc_id].replaces_doc_id == doc_a.doc_id
    assert by_id[doc_b.doc_id].replaced_by_doc_id == doc_c.doc_id
    assert doc_c.state == DocumentLifecycleState.ACTIVE
    assert doc_c.version == 3
    assert doc_c.replaces_doc_id == doc_b.doc_id

    ws_dir = mgr.base_workspace / s2.app_id
    assert (ws_dir / by_id[doc_a.doc_id].archived_path).is_file()
    assert (ws_dir / by_id[doc_b.doc_id].archived_path).is_file()
    assert (ws_dir / doc_c.stored_name).is_file()
    assert len(s2.replacement_history) == 2


def test_failed_replacement_leaves_active_document_unchanged_and_cleans_staging(tmp_path: Path):
    mgr, before = _start_and_execute_dob_conflict(tmp_path)
    active_before = next(d for d in before.documents if d.slot_id == "marksheet")
    ws_dir = mgr.base_workspace / before.app_id

    bad_sig_pdf = tmp_path / "spoofed.pdf"
    bad_sig_pdf.write_text("NOT A REAL PDF", encoding="utf-8")

    with pytest.raises(ValueError, match="file-signature"):
        mgr.replace_document(
            app_id=before.app_id,
            target_doc_id=active_before.doc_id,
            new_file_path=str(bad_sig_pdf),
            reaudit=True,
        )

    bad_ext = tmp_path / "notes.txt"
    bad_ext.write_text("plain text", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file format"):
        mgr.replace_document(
            app_id=before.app_id,
            slot_id="marksheet",
            new_file_path=str(bad_ext),
            reaudit=True,
        )

    after = mgr.get_session(before.app_id)
    active_after = next(d for d in after.documents if d.slot_id == "marksheet")
    assert active_after.doc_id == active_before.doc_id
    assert active_after.state == DocumentLifecycleState.ACTIVE
    assert after.audit_result == before.audit_result
    assert len(after.replacement_history) == 0

    staging_dir = ws_dir / ".staging"
    assert not staging_dir.exists() or list(staging_dir.iterdir()) == []


def test_failed_reaudit_does_not_expose_stale_result(monkeypatch, tmp_path: Path):
    mgr, before = _start_and_execute_dob_conflict(tmp_path)
    assert before.audit_result is not None

    def _boom(rec):
        raise RuntimeError("Simulated re-audit engine failure")

    monkeypatch.setattr(mgr, "_run_pipeline", _boom)

    with pytest.raises(RuntimeError, match="Simulated re-audit"):
        mgr.replace_document(
            app_id=before.app_id,
            slot_id="marksheet",
            new_file_path=str(_PKT_CLEAN / "marksheet.pdf"),
            reaudit=True,
        )

    after = mgr.get_session(before.app_id)
    assert after.audit_result is None
    assert after.slot_statuses == []
    assert after.audit_stale is True
    assert after.stage == WorkflowStage.RECOVERABLE_ERROR
    assert "Simulated re-audit" in (after.last_error or "")


def test_rejects_invalid_doc_slot_and_already_superseded(tmp_path: Path):
    mgr, s0 = _start_and_execute_dob_conflict(tmp_path)
    doc_a = next(d for d in s0.documents if d.slot_id == "marksheet")

    with pytest.raises(ValueError, match="not found"):
        mgr.replace_document(s0.app_id, str(_PKT_CLEAN / "marksheet.pdf"), target_doc_id="doc-nonexistent")

    with pytest.raises(ValueError, match="Unknown slot_id"):
        mgr.replace_document(s0.app_id, str(_PKT_CLEAN / "marksheet.pdf"), slot_id="unknown_slot")

    s1 = mgr.replace_document(s0.app_id, str(_PKT_CLEAN / "marksheet.pdf"), target_doc_id=doc_a.doc_id)
    with pytest.raises(ValueError, match="already superseded"):
        mgr.replace_document(s1.app_id, str(_PKT_CLEAN / "marksheet.pdf"), target_doc_id=doc_a.doc_id)


def test_rejects_workspace_escape_and_symlink_escape_via_manager_and_sidecar(monkeypatch, tmp_path: Path):
    from sidecar.docuready_sidecar import PROTOCOL_VERSION, _handle

    ws_root = tmp_path / "managed_ws"
    ws_root.mkdir()
    outside_file = tmp_path / "outside.pdf"
    shutil.copy(_PKT_CLEAN / "marksheet.pdf", outside_file)

    mgr, s0 = _start_and_execute_dob_conflict(tmp_path)
    with pytest.raises(ValueError, match="outside the managed workspace"):
        mgr.replace_document(
            s0.app_id,
            str(outside_file),
            slot_id="marksheet",
            allowed_source_root=ws_root,
        )

    # Sidecar protocol end-to-end replacement + containment + symlink escape check
    staged_pkt = ws_root / "pkt"
    staged_pkt.mkdir()
    for p in _PKT_DOB_CONFLICT.glob("*.pdf"):
        shutil.copy(p, staged_pkt / p.name)
    clean_marksheet = ws_root / "clean_marksheet.pdf"
    shutil.copy(_PKT_CLEAN / "marksheet.pdf", clean_marksheet)

    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(ws_root))
    r_start = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a7-1",
        "method": "workflow_start",
        "params": {"scheme_id": "generic.demo", "as_of": "2026-11-13"},
    })
    app_id = r_start["result"]["session"]["app_id"]
    _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a7-2",
        "method": "workflow_add_documents",
        "params": {
            "app_id": app_id,
            "file_paths": [str(p) for p in sorted(staged_pkt.glob("*.pdf"))],
        },
    })
    _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a7-3",
        "method": "workflow_execute",
        "params": {"app_id": app_id},
    })

    r_rep = _handle({
        "protocol": PROTOCOL_VERSION,
        "id": "a7-4",
        "method": "workflow_replace_document",
        "params": {
            "app_id": app_id,
            "slot_id": "marksheet",
            "file_path": str(clean_marksheet),
            "reaudit": True,
        },
    })
    assert r_rep["ok"] is True
    rep_sess = r_rep["result"]["session"]
    assert len(rep_sess["replacement_history"]) == 1
    assert rep_sess["audit_stale"] is False

    # Outside path rejected by sidecar
    with pytest.raises(ValueError, match="outside the managed workspace"):
        _handle({
            "protocol": PROTOCOL_VERSION,
            "id": "a7-5",
            "method": "workflow_replace_document",
            "params": {
                "app_id": app_id,
                "slot_id": "marksheet",
                "file_path": str(outside_file),
            },
        })

    # Symlink escape rejected when OS permits symlinks
    link_path = ws_root / "escape_marksheet.pdf"
    try:
        link_path.symlink_to(outside_file)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(ValueError, match="outside the managed workspace"):
            _handle({
                "protocol": PROTOCOL_VERSION,
                "id": "a7-6",
                "method": "workflow_replace_document",
                "params": {
                    "app_id": app_id,
                    "slot_id": "marksheet",
                    "file_path": str(link_path),
                },
            })


def test_collision_safe_replacement_does_not_overwrite_unrelated_active_doc(tmp_path: Path):
    mgr, s0 = _start_and_execute_dob_conflict(tmp_path)
    # Replace marksheet using a file named income_cert.pdf (which collides with active income_cert.pdf)
    colliding = tmp_path / "income_cert.pdf"
    shutil.copy(_PKT_CLEAN / "marksheet.pdf", colliding)

    s1 = mgr.replace_document(
        app_id=s0.app_id,
        slot_id="marksheet",
        new_file_path=str(colliding),
        reaudit=True,
    )
    active_docs = [d for d in s1.documents if d.state == DocumentLifecycleState.ACTIVE]
    stored_names = [d.stored_name for d in active_docs]
    assert len(stored_names) == len(set(stored_names)) == 6
    assert "income_cert.pdf" in stored_names
    replaced = next(d for d in active_docs if d.requested_slot_id == "marksheet")
    assert replaced.stored_name.startswith(f"{replaced.doc_id}_")
    assert replaced.assigned_slot_id == "marksheet"
    assert replaced.slot_assignment_status == "MATCHED"


def test_missing_original_active_file_rejects_without_mutating_session(tmp_path: Path):
    mgr, before = _start_and_execute_dob_conflict(tmp_path)
    ws_dir = mgr.base_workspace / before.app_id
    active_marksheet = next(
        d for d in before.documents if d.slot_id == "marksheet" and d.state == DocumentLifecycleState.ACTIVE
    )
    (ws_dir / active_marksheet.stored_name).unlink()

    with pytest.raises(ValueError, match="missing from the session workspace"):
        mgr.replace_document(
            app_id=before.app_id,
            target_doc_id=active_marksheet.doc_id,
            new_file_path=str(_PKT_CLEAN / "marksheet.pdf"),
            reaudit=True,
        )

    after = mgr.get_session(before.app_id)
    assert after.model_dump(mode="json") == before.model_dump(mode="json")
    superseded_dir = ws_dir / ".superseded"
    assert not superseded_dir.exists() or list(superseded_dir.iterdir()) == []


def test_slot_identity_noncanonical_filename_and_inconsistent_content_reconciliation(tmp_path: Path):
    mgr, s0 = _start_and_execute_dob_conflict(tmp_path)

    # 1. Noncanonical filename with matching content -> engine agrees with intended slot
    noncanonical = tmp_path / "scanned_upload_final.pdf"
    shutil.copy(_PKT_CLEAN / "marksheet.pdf", noncanonical)
    s1 = mgr.replace_document(
        app_id=s0.app_id,
        slot_id="marksheet",
        new_file_path=str(noncanonical),
        reaudit=True,
    )
    active_v2 = next(
        d for d in s1.documents if d.requested_slot_id == "marksheet" and d.state == DocumentLifecycleState.ACTIVE
    )
    assert active_v2.stored_name == "scanned_upload_final.pdf"
    assert active_v2.assigned_slot_id == "marksheet"
    assert active_v2.slot_id == "marksheet"
    assert active_v2.slot_assignment_status == "MATCHED"

    # 2. Replacement whose content is inconsistent with selected slot (income_cert content in marksheet slot)
    wrong_content = tmp_path / "wrong_content_for_marksheet.pdf"
    shutil.copy(_PKT_CLEAN / "income_cert.pdf", wrong_content)
    s2 = mgr.replace_document(
        app_id=s1.app_id,
        slot_id="marksheet",
        new_file_path=str(wrong_content),
        reaudit=True,
    )
    active_v3 = next(
        d for d in s2.documents if d.doc_id != active_v2.doc_id and d.replaces_doc_id == active_v2.doc_id
    )
    assert active_v3.requested_slot_id == "marksheet"
    assert active_v3.assigned_slot_id != "marksheet"
    assert active_v3.slot_id != "marksheet"
    assert active_v3.slot_assignment_status in ("DISAGREES", "UNRESOLVED")
    assert s2.stage == WorkflowStage.REVIEW_REQUIRED
    by_slot = {s.slot_id: s for s in s2.slot_statuses}
    assert by_slot["marksheet"].state == SlotState.MISSING
