"""Regression tests for PR #105 CodeRabbit review remediation (Threads #1-#19)."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pymupdf
import pytest

from docuready.domain.enums import MatchGrade
from docuready.domain.models import DocumentType
from docuready.ingest.extractor import DocumentExtractor
from docuready.interfaces.cli import main as cli_main
from docuready.normalize.normalizer import compare_names, normalize_name
from docuready.pipeline import AuditCancelledError, AuditPipeline
from docuready.workflow import ApplicantWorkflowManager, list_available_schemes


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _make_jpeg(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), "Applicant Name: Priya Nair\nAnnual Income: 95000", fontsize=12)
    pix = page.get_pixmap()
    pix.save(str(path), output="jpeg")
    doc.close()
    return path


def test_workflow_rejects_case_insensitive_duplicate_upload(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo")

    first = _make_pdf(tmp_path / "Income_Cert.pdf", "Applicant Name: Priya Nair")
    _, res1 = mgr.add_documents(session.app_id, [str(first)])
    assert res1.accepted == ["Income_Cert.pdf"]

    second_dir = tmp_path / "alt"
    second_dir.mkdir()
    second = _make_pdf(second_dir / "income_cert.PDF", "Applicant Name: Priya Nair")

    _, res2 = mgr.add_documents(session.app_id, [str(second)])
    assert res2.accepted == []
    assert len(res2.rejected) == 1
    assert "replace_document" in res2.rejected[0].reason


def test_workflow_partial_batch_failure_invalidates_stale_audit(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo")

    app_form = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 100000",
    )
    income_cert = _make_pdf(
        tmp_path / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 100000\nIssue Date: 01/01/2026",
    )
    mgr.add_documents(session.app_id, [str(app_form), str(income_cert)])
    mgr.validate_documents(session.app_id)
    executed = mgr.execute_scheme(session.app_id)
    assert executed.audit_result is not None

    marksheet = _make_pdf(tmp_path / "marksheet.pdf", "Candidate Name: Priya Nair")
    bad_ext = tmp_path / "notes.txt"
    bad_ext.write_text("not a pdf", encoding="utf-8")

    updated, upload_res = mgr.add_documents(session.app_id, [str(marksheet), str(bad_ext)])
    assert upload_res.accepted == ["marksheet.pdf"]
    assert len(upload_res.rejected) == 1
    assert "Unsupported file format" in upload_res.rejected[0].reason
    assert "marksheet.pdf" in updated.staged_documents
    assert updated.audit_result is None
    assert updated.slot_statuses == []
    assert updated.audit_stale is False


def test_pipeline_supports_jpeg_initial_and_replacement(tmp_path: Path) -> None:
    pkt = tmp_path / "pkt_jpeg"
    pkt.mkdir()
    _make_pdf(
        pkt / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    _make_jpeg(pkt / "income_cert.jpeg")

    pipeline = AuditPipeline()
    audit_res, docs = pipeline.load_and_audit_packet(pkt, as_of=date(2026, 11, 13))
    assert any(dt == DocumentType.INCOME_CERT for dt in docs)

    replacement_jpeg = _make_jpeg(tmp_path / "income_cert_v2.jpeg")
    reaudit_res, docs2 = pipeline.replace_document_and_reaudit(
        current_docs=docs,
        replacement_file_path=str(replacement_jpeg),
        doc_type=DocumentType.INCOME_CERT,
        packet_id=audit_res.packet_id,
        as_of=date(2026, 11, 13),
    )
    assert reaudit_res.packet_id == audit_res.packet_id
    assert any(dt == DocumentType.INCOME_CERT for dt in docs2)


def test_replace_document_and_reaudit_preserves_duplicate_slots(tmp_path: Path) -> None:
    pkt = tmp_path / "pkt_dup"
    pkt.mkdir()
    _make_pdf(
        pkt / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    _make_pdf(
        pkt / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )
    new_app = _make_pdf(
        tmp_path / "application_form_v2.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )

    pipeline = AuditPipeline(pack_dir="packs/odisha.subhadra", as_of=date(2024, 10, 1))
    first_res, docs = pipeline.load_and_audit_packet(pkt, as_of=date(2024, 10, 1))
    reaudit_res, _ = pipeline.replace_document_and_reaudit(
        current_docs=docs,
        replacement_file_path=str(new_app),
        doc_type=DocumentType.APPLICATION_FORM,
        packet_id=first_res.packet_id,
        as_of=date(2024, 10, 1),
        duplicate_slots={DocumentType.INCOME_CERT: ["income_cert.pdf", "income_cert_extra.pdf"]},
    )
    dup_slot = next((s for s in reaudit_res.slot_statuses if s.slot_id == "income_certificate"), None)
    assert dup_slot is not None
    assert dup_slot.state.value == "DUPLICATE"
    assert dup_slot.duplicate_documents == ["income_cert.pdf", "income_cert_extra.pdf"]


def test_cleanup_owned_workspace_respects_ownership(tmp_path: Path) -> None:
    owned_mgr = ApplicantWorkflowManager()
    owned_root = owned_mgr.base_workspace
    assert owned_root.is_dir()
    owned_mgr.cleanup_owned_workspace()
    assert not owned_root.exists()

    caller_dir = tmp_path / "caller_ws"
    caller_mgr = ApplicantWorkflowManager(base_workspace=caller_dir)
    assert caller_dir.is_dir()
    caller_mgr.cleanup_owned_workspace()
    assert caller_dir.is_dir()


def test_select_scheme_clears_slot_bindings_and_propagates_as_of(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo")

    app_form = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    income_cert = _make_pdf(
        tmp_path / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )
    mgr.add_documents(session.app_id, [str(app_form), str(income_cert)])
    mgr._sessions[session.app_id].state.documents[0].requested_slot_id = "application_form"
    mgr._sessions[session.app_id].state.documents[0].assigned_slot_id = "application_form"
    mgr._sessions[session.app_id].state.documents[0].slot_assignment_status = "MATCHED"

    switched = mgr.select_scheme(session.app_id, "odisha.subhadra")
    assert all(d.requested_slot_id is None for d in switched.documents)
    assert all(d.assigned_slot_id is None for d in switched.documents)
    assert all(d.slot_assignment_status is None for d in switched.documents)

    mgr.select_scheme(session.app_id, "generic.demo")
    mgr.validate_documents(session.app_id, as_of="2026-11-13")
    executed = mgr.execute_scheme(session.app_id, as_of="2026-11-13")
    assert executed.audit_result is not None


def test_list_available_schemes_skips_incomplete_pack(tmp_path: Path) -> None:
    packs_root = tmp_path / "packs"
    packs_root.mkdir()
    shutil.copytree(Path("packs/generic.demo"), packs_root / "generic.demo")
    broken = packs_root / "broken.incomplete"
    broken.mkdir()
    (broken / "pack.yaml").write_text("schema_version: '1.0'\nid: broken.incomplete\n", encoding="utf-8")

    schemes = list_available_schemes(packs_root=packs_root)
    assert [s.scheme_id for s in schemes] == ["generic.demo"]


def test_cli_pack_preserves_source_citations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    pkt = tmp_path / "pkt"
    pkt.mkdir()
    _make_pdf(
        pkt / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    monkeypatch.setattr(
        "sys.argv",
        ["docuready", "audit", str(pkt), "--pack", "packs/odisha.subhadra", "--json"],
    )
    with pytest.raises(SystemExit) as exc_info:
        cli_main()
    assert exc_info.value.code in (0, 1, 2)
    payload = json.loads(capsys.readouterr().out)
    assert any(f.get("statutory_reference") for f in payload.get("findings", []))


def test_indic_parent_label_does_not_shadow_bare_name_label() -> None:
    extractor = DocumentExtractor()

    class _MockPage:
        def __init__(self, text: str) -> None:
            self._text = text

        def get_text(self, *_args, **_kwargs) -> str:
            return self._text

        def search_for(self, *_args, **_kwargs):
            return []

    hi_fields = extractor._parse_fields_vector(
        [_MockPage("पिता का नाम: रमेश शर्मा\nनाम: सुरेश शर्मा\nवार्षिक आय: 80000")],
        DocumentType.INCOME_CERT,
        "income_hindi.pdf",
    )
    or_fields = extractor._parse_fields_vector(
        [_MockPage("ପିତାଙ୍କ ନାମ: ରମେଶ ଦାସ\nନାମ: ସୁରେଶ ଦାସ")],
        DocumentType.INCOME_CERT,
        "income_odia.pdf",
    )
    assert hi_fields["applicant_name"].normalized_value == "सुरेश शर्मा"
    assert or_fields["applicant_name"].normalized_value == "ସୁରେଶ ଦାସ"


def test_indic_script_separation_and_zwnj_normalization() -> None:
    assert normalize_name("রাম\u200cচন্দ্র") == "রামচন্দ্র"
    assert normalize_name("ରାମ\u200dଚନ୍ଦ୍ର") == "ରାମଚନ୍ଦ୍ର"
    match_res = compare_names("রাম", "રામ")
    assert match_res["grade"] == MatchGrade.AMBIGUOUS


def test_workflow_cooperative_cancellation_preserves_session_and_history(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")

    app_form = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    income_cert = _make_pdf(
        tmp_path / "income_cert.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026",
    )
    mgr.add_documents(session.app_id, [str(app_form), str(income_cert)])

    new_income = _make_pdf(
        tmp_path / "income_cert_v2.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 02/01/2026",
    )
    mgr.replace_document(
        session.app_id,
        str(new_income),
        slot_id="income_certificate",
        reaudit=False,
    )

    with pytest.raises(AuditCancelledError):
        mgr.execute_scheme(session.app_id, cancel_check=lambda: True)

    preserved = mgr.get_session(session.app_id)
    assert preserved.app_id == session.app_id
    assert len(preserved.staged_documents) == 2
    assert len(preserved.replacement_history) == 1
    assert preserved.stage.value == "READY_FOR_VALIDATION"

    completed = mgr.execute_scheme(session.app_id)
    assert completed.audit_result is not None

