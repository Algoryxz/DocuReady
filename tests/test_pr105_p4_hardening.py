"""P4 final correctness regression tests for PR #105 (B3, E1-E3, F1-F2)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest

import sidecar.docuready_sidecar as sc
import docuready.workflow as wf_mod
from docuready.workflow import (
    ApplicantWorkflowManager,
    WorkflowStage,
    cleanup_orphaned_owned_workspaces,
)


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


# ---------------------------------------------------------------------------
# Priority B3: _dispatch_request must not unregister an audit it does not own
# ---------------------------------------------------------------------------


def test_sidecar_cancel_reusing_audit_envelope_id_does_not_unregister_audit() -> None:
    sc._SHUTDOWN_EVENT.clear()
    with sc._ACTIVE_LOCK:
        sc._OPERATIONS_BY_REQ_ID.clear()
        sc._OPS_BY_TARGET.clear()

    ev = sc._register_operation("shared-id-1", "app-aaaaaaaaaaaa")
    try:
        # Dispatch cancel_audit with cancel_event=None reusing the same envelope ID
        with patch.object(sc, "_write_frame"):
            sc._dispatch_request(
                {
                    "protocol": 1,
                    "id": "shared-id-1",
                    "method": "cancel_audit",
                    "params": {"target_id": "app-aaaaaaaaaaaa"},
                },
                cancel_event=None,
            )
        assert ev.is_set()
        with sc._ACTIVE_LOCK:
            assert "shared-id-1" in sc._OPERATIONS_BY_REQ_ID
    finally:
        sc._unregister_operation("shared-id-1", expected_event=ev)


# ---------------------------------------------------------------------------
# Priority E1: clear_sessions retains failed records and retries cleanly
# ---------------------------------------------------------------------------


def test_workflow_clear_sessions_retains_locked_sessions_and_retries(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    s1 = mgr.start_application("generic.demo", as_of="2026-11-13")
    s2 = mgr.start_application("generic.demo", as_of="2026-11-13")

    orig_rmtree = shutil.rmtree
    calls = 0

    def _fail_first_rmtree(path, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise PermissionError("locked applicant pdf")
        return orig_rmtree(path, *args, **kwargs)

    with patch("docuready.workflow.shutil.rmtree", side_effect=_fail_first_rmtree):
        with pytest.raises(RuntimeError, match="Incomplete session disposal"):
            mgr.clear_sessions()

    # Failed session was quarantined (not usable via _sessions), succeeded session was removed
    assert s1.app_id not in mgr._sessions
    assert s1.app_id in mgr._disposal_quarantine
    assert s2.app_id not in mgr._sessions
    assert s2.app_id not in mgr._disposal_quarantine

    # Retry succeeds and clears remaining quarantined session
    assert mgr.clear_sessions() == 1
    assert mgr._sessions == {}
    assert mgr._disposal_quarantine == {}
    # Idempotent when empty
    assert mgr.clear_sessions() == 0


# ---------------------------------------------------------------------------
# Priority E2 & E3: .staging mkdir failure & atomic os.replace rollback
# ---------------------------------------------------------------------------


def test_workflow_add_documents_restores_stage_when_staging_mkdir_fails(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    s = mgr.start_application("generic.demo", as_of="2026-11-13")
    f1 = _make_pdf(tmp_path / "application_form.pdf", "Applicant Full Name: Priya Nair")
    mgr.add_documents(s.app_id, [str(f1)])
    before = mgr.get_session(s.app_id)
    assert before.stage == WorkflowStage.READY_FOR_VALIDATION

    f2 = _make_pdf(tmp_path / "income_cert.pdf", "Applicant Name: Priya Nair")
    orig_mkdir = Path.mkdir

    def _fail_staging_mkdir(self_path: Path, *args, **kwargs):
        if self_path.name == ".staging" or self_path.parent.name == ".staging":
            raise OSError("cannot create .staging")
        return orig_mkdir(self_path, *args, **kwargs)

    with patch.object(Path, "mkdir", _fail_staging_mkdir):
        with pytest.raises(OSError, match="cannot create .staging"):
            mgr.add_documents(s.app_id, [str(f2)])

    after = mgr.get_session(s.app_id)
    assert after.stage == WorkflowStage.READY_FOR_VALIDATION
    assert after.last_error == before.last_error


def test_workflow_add_documents_atomic_replace_cleans_dest_when_os_replace_touches_and_raises(
    tmp_path: Path,
) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    s = mgr.start_application("generic.demo", as_of="2026-11-13")
    ws_dir = mgr._sessions[s.app_id].workspace_dir
    f1 = _make_pdf(tmp_path / "application_form.pdf", "Applicant Full Name: Priya Nair")
    f2 = _make_pdf(tmp_path / "income_cert.pdf", "Applicant Name: Priya Nair")

    orig_replace = os.replace
    calls = 0

    def _touch_and_fail_second(src: str, dst: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            Path(dst).write_bytes(b"partial-orphan")
            raise OSError("rename failed after creating dest")
        orig_replace(src, dst)

    with patch("docuready.workflow.os.replace", side_effect=_touch_and_fail_second):
        with pytest.raises(OSError, match="rename failed"):
            mgr.add_documents(s.app_id, [str(f1), str(f2)])

    assert not (ws_dir / "application_form.pdf").exists()
    assert not (ws_dir / "income_cert.pdf").exists()
    assert mgr.get_session(s.app_id).stage == WorkflowStage.SCHEME_SELECTED


# ---------------------------------------------------------------------------
# Priority F1 & F2: Tri-state PID liveness & nonpositive PID rejection
# ---------------------------------------------------------------------------


def test_orphan_cleanup_tristate_pid_liveness_and_nonpositive_pids(tmp_path: Path) -> None:
    root = tmp_path / "orphans"
    root.mkdir()

    def _make_marked(name: str, pid_val: object) -> Path:
        d = root / f"docuready-wf-{name}"
        d.mkdir()
        (d / ".docuready-sidecar-owner.json").write_text(
            json.dumps({"pid": pid_val, "managed": True}), encoding="utf-8"
        )
        return d

    d_zero = _make_marked("zero", 0)
    d_neg = _make_marked("neg", -42)
    d_bool = _make_marked("bool", True)
    d_str = _make_marked("str", "1234")
    d_unknown = _make_marked("unknown", 77777)
    d_dead = _make_marked("dead", 88888)

    def _fake_liveness(pid: int):
        if pid == 77777:
            return None  # Indeterminate (e.g., AccessDenied)
        if pid == 88888:
            return False  # Confirmed dead
        return True

    with patch.object(wf_mod, "_is_pid_alive", side_effect=_fake_liveness):
        removed = cleanup_orphaned_owned_workspaces(temp_root=root)

    assert removed == 1
    assert not d_dead.exists()
    for preserved in (d_zero, d_neg, d_bool, d_str, d_unknown):
        assert preserved.is_dir()

    # Direct unit test of _is_pid_alive rejecting nonpositive/bool
    assert wf_mod._is_pid_alive(0) is None
    assert wf_mod._is_pid_alive(-1) is None
    assert wf_mod._is_pid_alive(True) is None

    # POSIX PermissionError -> True (not dead); ProcessLookupError -> False (dead)
    with patch.object(sys, "platform", "linux"):
        with patch("docuready.workflow.os.kill", side_effect=PermissionError("EPERM")):
            assert wf_mod._is_pid_alive(12345) is True
        with patch("docuready.workflow.os.kill", side_effect=ProcessLookupError("ESRCH")):
            assert wf_mod._is_pid_alive(12345) is False
        with patch("docuready.workflow.os.kill", side_effect=OSError("EIO")):
            assert wf_mod._is_pid_alive(12345) is None
