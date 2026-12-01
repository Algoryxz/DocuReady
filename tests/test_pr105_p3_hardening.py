"""P3 architecture & data-integrity regression tests for PR #105."""

from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest
from PIL import Image, ImageDraw

from docuready.domain.models import DocumentType
from docuready.pipeline import AuditCancelledError, AuditPipeline
from docuready.workflow import ApplicantWorkflowManager, WorkflowStage

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _make_jpeg(path: Path, text: str) -> Path:
    img = Image.new("RGB", (800, 300), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((30, 60), text, fill="black")
    img.save(str(path), format="JPEG")
    return path


# ---------------------------------------------------------------------------
# Priority B: Transactional batch upload & failure-injection
# ---------------------------------------------------------------------------


def test_workflow_batch_upload_is_atomic_on_copy_hash_and_move_failures(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")

    # Seed an accepted audit first so we can verify it is preserved on failed upload
    seed = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    mgr.add_documents(session.app_id, [str(seed)])
    executed = mgr.execute_scheme(session.app_id, as_of="2026-11-13")
    assert executed.audit_result is not None

    f1 = _make_pdf(tmp_path / "income_cert.pdf", "Applicant Name: Priya Nair\nAnnual Family Income: 95000")
    f2 = _make_pdf(tmp_path / "caste_cert.pdf", "Applicant Name: Priya Nair\nCategory: OBC")
    f3 = _make_pdf(tmp_path / "marksheet.pdf", "Applicant Name: Priya Nair\nRoll No: 12345")

    ws_dir = mgr._sessions[session.app_id].workspace_dir

    # 1. Failure on first copy
    with patch("docuready.workflow.shutil.copy2", side_effect=OSError("disk full on first")):
        with pytest.raises(OSError, match="disk full on first"):
            mgr.add_documents(session.app_id, [str(f1), str(f2)])
    s_after_1 = mgr.get_session(session.app_id)
    assert s_after_1.audit_result is not None
    assert s_after_1.stage == executed.stage
    assert not (ws_dir / "income_cert.pdf").exists()

    # 2. Failure on middle copy (2nd of 3 files) -> 1st file must NOT be committed
    orig_copy2 = shutil.copy2
    copy_calls = 0

    def _fail_second_copy(src, dst, *args, **kwargs):
        nonlocal copy_calls
        copy_calls += 1
        if copy_calls == 2:
            raise OSError("disk full on middle")
        return orig_copy2(src, dst, *args, **kwargs)

    with patch("docuready.workflow.shutil.copy2", side_effect=_fail_second_copy):
        with pytest.raises(OSError, match="disk full on middle"):
            mgr.add_documents(session.app_id, [str(f1), str(f2), str(f3)])
    s_after_2 = mgr.get_session(session.app_id)
    assert s_after_2.audit_result is not None
    assert not (ws_dir / "income_cert.pdf").exists()
    assert not (ws_dir / "caste_cert.pdf").exists()
    assert list((ws_dir / ".staging").glob("*")) == []

    # 3. Failure on hash calculation
    with patch("docuready.workflow._compute_sha256", side_effect=OSError("hash io error")):
        with pytest.raises(OSError, match="hash io error"):
            mgr.add_documents(session.app_id, [str(f1), str(f2)])
    assert mgr.get_session(session.app_id).audit_result is not None
    assert not (ws_dir / "income_cert.pdf").exists()

    # 4. Failure on final atomic replace (2nd os.replace in Phase 2) -> 1st moved file is rolled back
    import os as _os

    orig_replace = _os.replace
    replace_calls = 0

    def _fail_second_replace(src, dst):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 2:
            raise OSError("move failed on final")
        return orig_replace(src, dst)

    with patch("docuready.workflow.os.replace", side_effect=_fail_second_replace):
        with pytest.raises(OSError, match="move failed on final"):
            mgr.add_documents(session.app_id, [str(f1), str(f2)])
    s_after_4 = mgr.get_session(session.app_id)
    assert s_after_4.audit_result is not None
    assert not (ws_dir / "income_cert.pdf").exists()
    assert not (ws_dir / "caste_cert.pdf").exists()

    # 5. Successful batch upload invalidates prior audit_result
    after_ok, upload_res = mgr.add_documents(session.app_id, [str(f1), str(f2)])
    assert sorted(upload_res.accepted) == ["caste_cert.pdf", "income_cert.pdf"]
    assert after_ok.audit_result is None
    assert after_ok.stage == WorkflowStage.READY_FOR_VALIDATION


# ---------------------------------------------------------------------------
# Priority C: Replacement outcomes (rejected, succeeded, failed, cancelled)
# ---------------------------------------------------------------------------


def test_workflow_replacement_four_outcomes(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")
    app_form = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    inc1 = _make_pdf(
        tmp_path / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )
    mgr.add_documents(session.app_id, [str(app_form), str(inc1)])
    executed = mgr.execute_scheme(session.app_id, as_of="2026-11-13")
    assert executed.audit_result is not None

    # 1. Rejected before commit (unsupported extension) -> history & audit untouched
    bad_txt = tmp_path / "notes.txt"
    bad_txt.write_text("not a pdf", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file format"):
        mgr.replace_document(session.app_id, str(bad_txt), slot_id="income_certificate", reaudit=True)
    s1 = mgr.get_session(session.app_id)
    assert len(s1.replacement_history) == 0
    assert s1.audit_result is not None

    # 2. Committed + re-audit succeeded
    inc2 = _make_pdf(
        tmp_path / "income_cert_v2.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 02/01/2026",
    )
    s2 = mgr.replace_document(session.app_id, str(inc2), slot_id="income_certificate", reaudit=True)
    assert len(s2.replacement_history) == 1
    assert s2.replacement_history[-1].reaudited is True
    assert s2.audit_result is not None
    assert s2.audit_stale is False

    # 3. Committed + re-audit failed -> committed history preserved, audit invalidated, explicit error
    inc3 = _make_pdf(
        tmp_path / "income_cert_v3.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 03/01/2026",
    )
    with patch.object(mgr, "_run_pipeline", side_effect=RuntimeError("ocr engine crash")):
        with pytest.raises(RuntimeError, match="ocr engine crash"):
            mgr.replace_document(session.app_id, str(inc3), slot_id="income_certificate", reaudit=True)
    s3 = mgr.get_session(session.app_id)
    assert len(s3.replacement_history) == 2
    assert s3.replacement_history[-1].reaudited is False
    assert s3.audit_result is None
    assert s3.audit_stale is True
    assert s3.stage == WorkflowStage.RECOVERABLE_ERROR
    assert "Replacement committed, but re-audit failed" in (s3.last_error or "")

    # 4. Committed + re-audit cancelled -> committed history preserved, audit invalidated, READY_FOR_VALIDATION
    inc4 = _make_pdf(
        tmp_path / "income_cert_v4.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 04/01/2026",
    )
    with pytest.raises(AuditCancelledError):
        mgr.replace_document(
            session.app_id,
            str(inc4),
            slot_id="income_certificate",
            reaudit=True,
            cancel_check=lambda: True,
        )
    s4 = mgr.get_session(session.app_id)
    assert len(s4.replacement_history) == 3
    assert s4.replacement_history[-1].reaudited is False
    assert s4.audit_result is None
    assert s4.audit_stale is True
    assert s4.stage == WorkflowStage.READY_FOR_VALIDATION


# ---------------------------------------------------------------------------
# Priority E: .jpg and .jpeg end-to-end ingestion
# ---------------------------------------------------------------------------


def test_jpg_and_jpeg_are_ingested_end_to_end(tmp_path: Path) -> None:
    pkt_dir = tmp_path / "jpeg_pkt"
    pkt_dir.mkdir()
    jpg_file = _make_jpeg(pkt_dir / "income_cert.jpg", "Applicant Name: Priya Nair")
    jpeg_file = _make_jpeg(pkt_dir / "caste_cert.jpeg", "Applicant Name: Priya Nair")

    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")
    after_add, upload = mgr.add_documents(session.app_id, [str(jpg_file), str(jpeg_file)])
    assert sorted(upload.accepted) == ["caste_cert.jpeg", "income_cert.jpg"]
    assert upload.rejected == []
    assert sorted(after_add.staged_documents) == ["caste_cert.jpeg", "income_cert.jpg"]

    pipeline = AuditPipeline(pack_dir=str(REPO_ROOT / "packs" / "generic.demo"), allow_draft=True)
    res, docs = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="JPEG_PKT")
    assert DocumentType.INCOME_CERT in docs
    assert DocumentType.CASTE_CERT in docs
    assert Path(docs[DocumentType.INCOME_CERT].file_path).name == "income_cert.jpg"
    assert Path(docs[DocumentType.CASTE_CERT].file_path).name == "caste_cert.jpeg"
    assert res.slot_statuses
