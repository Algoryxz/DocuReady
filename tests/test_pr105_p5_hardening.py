from pathlib import Path
import shutil
import pytest

from docuready.workflow import ApplicantWorkflowManager, WorkflowStage


def test_clear_sessions_quarantines_partially_deleted_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")
    session = mgr.start_application("generic.demo", as_of="2026-11-16")
    app_id = session.app_id

    src_pdf = tmp_path / "income_cert.pdf"
    src_pdf.write_bytes(b"%PDF-1.4\n%test\n")
    mgr.add_documents(app_id, [str(src_pdf)])

    rec = mgr._sessions[app_id]
    staged_file = rec.workspace_dir / "income_cert.pdf"
    assert staged_file.is_file()

    real_rmtree = shutil.rmtree
    should_fail = {"flag": True}

    def flaky_rmtree(path: Path, *args, **kwargs):
        if should_fail["flag"] and Path(path) == rec.workspace_dir:
            # Delete one staged file before raising PermissionError to simulate partial disposal
            staged_file.unlink(missing_ok=True)
            raise PermissionError("simulated lock on remaining file")
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", flaky_rmtree)

    with pytest.raises(RuntimeError, match="Incomplete session disposal"):
        mgr.clear_sessions()

    # Session must be quarantined so get_session cannot serve a half-deleted workspace
    with pytest.raises(KeyError, match="not found"):
        mgr.get_session(app_id)

    # Retrying after lock clears must finish removing the quarantined workspace
    should_fail["flag"] = False
    cleared = mgr.clear_sessions()
    assert cleared == 1
    assert not rec.workspace_dir.exists()


def test_replace_document_restore_failure_marks_recoverable_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "wf")
    session = mgr.start_application("generic.demo", as_of="2026-11-16")
    app_id = session.app_id

    orig_pdf = tmp_path / "income_cert.pdf"
    orig_pdf.write_bytes(b"%PDF-1.4\n%orig\n")
    mgr.add_documents(app_id, [str(orig_pdf)])
    target_doc_id = mgr.get_session(app_id).documents[0].doc_id

    new_pdf = tmp_path / "income_cert_v2.pdf"
    new_pdf.write_bytes(b"%PDF-1.4\n%new\n")

    real_move = shutil.move
    call_count = {"n": 0}

    def failing_move(src: str, dst: str, *args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            # First move: archive original -> succeeds
            return real_move(src, dst, *args, **kwargs)
        # Second move (install new) AND third move (restore original) -> fail
        raise OSError("simulated disk failure during move")

    monkeypatch.setattr(shutil, "move", failing_move)

    with pytest.raises(RuntimeError, match="session requires repair or reset"):
        mgr.replace_document(app_id, str(new_pdf), target_doc_id=target_doc_id)

    broken = mgr.get_session(app_id)
    assert broken.stage == WorkflowStage.RECOVERABLE_ERROR
    assert broken.audit_result is None
    assert broken.audit_stale is True
    assert broken.last_error is not None and "requires reset" in broken.last_error
    # Displaced original must NOT remain ACTIVE or staged; archived file is preserved
    assert broken.documents[0].state != "ACTIVE"
    assert broken.documents[0].archived_path is not None
    assert (mgr._sessions[app_id].workspace_dir / broken.documents[0].archived_path).is_file()
    assert broken.staged_documents == []

    # Normal audits and replacement are blocked until reset
    with pytest.raises(RuntimeError, match="requires reset"):
        mgr.validate_documents(app_id)
    with pytest.raises(RuntimeError, match="requires reset"):
        mgr.execute_scheme(app_id)
    with pytest.raises(RuntimeError, match="requires reset"):
        mgr.replace_document(app_id, str(new_pdf), target_doc_id=target_doc_id)

    # Reset disposes the damaged workspace cleanly
    assert mgr.clear_sessions() == 1
