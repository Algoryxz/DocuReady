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

    import os
    real_replace = os.replace
    call_count = {"n": 0}

    def failing_replace(src: str, dst: str, *args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            # First replace: archive original -> succeeds
            return real_replace(src, dst, *args, **kwargs)
        # Second replace (install new) AND third replace (restore original) -> fail
        raise OSError("simulated disk failure during replace")

    monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(RuntimeError, match="session requires repair or reset"):
        mgr.replace_document(app_id, str(new_pdf), target_doc_id=target_doc_id)

    broken = mgr.get_session(app_id)
    assert broken.stage == WorkflowStage.RECOVERABLE_ERROR
    assert broken.audit_result is None
    assert broken.slot_statuses == []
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


def test_replace_document_and_reaudit_updates_duplicate_slot_filenames(tmp_path: Path) -> None:
    from datetime import date
    from docuready.domain.models import DocumentType
    from docuready.pipeline import AuditPipeline

    repo_root = Path(__file__).resolve().parents[1]
    pkt_src = repo_root / "synthetic_data" / "pkt_01_clean"
    pkt_dir = tmp_path / "dup_pkt"
    pkt_dir.mkdir()
    for p in pkt_src.glob("*.pdf"):
        shutil.copy2(p, pkt_dir / p.name)
    # Create duplicate income certificate in the same packet
    shutil.copy2(pkt_dir / "income_cert.pdf", pkt_dir / "income_cert_dup.pdf")

    rep_pdf = tmp_path / "income_cert_v2.pdf"
    shutil.copy2(pkt_dir / "income_cert.pdf", rep_pdf)

    pipeline = AuditPipeline(as_of=date(2026, 11, 16), scheme_id="generic.demo")
    audit1, docs1 = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="PKT_DUP")
    inc_slot1 = next(s for s in audit1.slot_statuses if s.slot_id == "income_certificate")
    assert inc_slot1.state == "DUPLICATE"
    assert "income_cert.pdf" in inc_slot1.duplicate_documents
    assert "income_cert_dup.pdf" in inc_slot1.duplicate_documents

    audit2, _docs2 = pipeline.replace_document_and_reaudit(
        docs1,
        str(rep_pdf),
        DocumentType.INCOME_CERT,
        packet_id="PKT_DUP_REPLACED",
        source_packet_id="PKT_DUP",
    )
    inc_slot2 = next(s for s in audit2.slot_statuses if s.slot_id == "income_certificate")
    assert inc_slot2.state == "DUPLICATE"
    assert "income_cert_v2.pdf" in inc_slot2.duplicate_documents
    assert "income_cert_dup.pdf" in inc_slot2.duplicate_documents
    assert "income_cert.pdf" not in inc_slot2.duplicate_documents

    dup_finding = next(f for f in audit2.findings if f.rule_id == "RULE-SLOT-DUP")
    assert "income_cert_v2.pdf" in dup_finding.message
    assert "income_cert_dup.pdf" in dup_finding.message
    assert "income_cert.pdf" not in dup_finding.message


def test_redact_exports_scrub_applicant_filenames_in_duplicate_messages_and_reasons(tmp_path: Path) -> None:
    from datetime import date
    from docuready.pipeline import AuditPipeline
    from docuready.report.exporter import export_audit_report_json, generate_readiness_summary_markdown
    from docuready.report.redact import redact_audit_result_dict

    repo_root = Path(__file__).resolve().parents[1]
    pkt_src = repo_root / "synthetic_data" / "pkt_01_clean"
    pkt_dir = tmp_path / "pii_dup_pkt"
    pkt_dir.mkdir()
    for p in pkt_src.glob("*.pdf"):
        if p.name != "income_cert.pdf":
            shutil.copy2(p, pkt_dir / p.name)
    shutil.copy2(pkt_src / "income_cert.pdf", pkt_dir / "Akriti_Lohani_income_2026.pdf")
    shutil.copy2(pkt_src / "income_cert.pdf", pkt_dir / "Smruti 9876543210.pdf")

    pipeline = AuditPipeline(as_of=date(2026, 11, 16), scheme_id="generic.demo")
    audit, _ = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="PKT_PII_DUP")

    redacted_dict = redact_audit_result_dict(audit.to_public_dict(canonical=True))
    json_path = tmp_path / "redacted.json"
    export_audit_report_json(audit, str(json_path), redact=True, canonical=True)
    json_text = json_path.read_text(encoding="utf-8")
    md_text = generate_readiness_summary_markdown(audit, redact=True, canonical=True)

    for payload in (str(redacted_dict), json_text, md_text):
        assert "Akriti_Lohani_income_2026.pdf" not in payload
        assert "akriti_lohani" not in payload.lower()
        assert "Smruti 9876543210.pdf" not in payload
        assert "smruti" not in payload.lower()


def test_compare_names_mixed_script_tokens_return_review() -> None:
    from docuready.normalize.normalizer import compare_names

    mixed = compare_names("राम DAS", "RAM दास")
    assert mixed["status"] == "REVIEW"
    assert mixed["type"] == "CROSS_SCRIPT_TRANSLITERATION_REVIEW"

    conflict = compare_names("Aarav Sharma", "Rohan Verma")
    assert conflict["status"] == "FAIL"


def test_cleanup_owned_workspace_preserves_owner_marker_on_partial_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=None)
    app_pdf = mgr.base_workspace / "locked_applicant.pdf"
    app_pdf.write_bytes(b"%PDF-1.4\n%locked\n")
    marker = mgr.base_workspace / ".docuready-sidecar-owner.json"
    assert marker.is_file()

    real_unlink = Path.unlink

    def flaky_unlink(self: Path, *args, **kwargs):
        if self == app_pdf:
            raise PermissionError("locked applicant file")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", flaky_unlink)
    with pytest.raises(PermissionError):
        mgr.cleanup_owned_workspace()

    # Marker must still exist so future orphan sweeps can retry
    assert marker.is_file()
    monkeypatch.undo()
    assert mgr.cleanup_owned_workspace() is True
    assert not mgr.base_workspace.exists()
