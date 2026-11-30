"""Final hardening regression tests for PR #105 (A2-A7, C1-C8)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest

from docuready.domain.enums import MatchGrade, Status
from docuready.domain.models import DocumentType
from docuready.ingest.extractor import DocumentExtractor
from docuready.normalize.normalizer import compare_names
from docuready.pipeline import AuditCancelledError, AuditPipeline
from docuready.report.redact import redact_audit_result_dict
from docuready.rules.loader import load_pack
from docuready.workflow import ApplicantWorkflowManager, WorkflowStage


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _sidecar_cmd() -> list[str]:
    return [sys.executable, str(Path(__file__).resolve().parents[1] / "sidecar" / "docuready_sidecar.py"), "--stdio"]


# ---------------------------------------------------------------------------
# A2 + A3 + A7 + C1: Sidecar target-bound cancellation, queued cancel, shutdown
# ---------------------------------------------------------------------------


def test_sidecar_cancel_target_binding_and_edge_cases() -> None:
    import sidecar.docuready_sidecar as sc

    with sc._ACTIVE_LOCK:
        sc._OPERATIONS_BY_REQ_ID.clear()
        sc._OPS_BY_TARGET.clear()

    ev_a = sc._register_operation("req-a", "app-aaaaaaaaaaaa")
    try:
        # Mismatched target B must not cancel A
        res_mismatch = sc._handle(
            {"protocol": 1, "id": "c1", "method": "cancel_audit", "params": {"target_id": "app-bbbbbbbbbbbb"}}
        )
        assert res_mismatch["ok"] is False
        assert res_mismatch["error"]["code"] == "NO_ACTIVE_AUDIT"
        assert not ev_a.is_set()

        # Omitted / empty target must fail closed
        res_omitted = sc._handle({"protocol": 1, "id": "c2", "method": "cancel_audit", "params": {}})
        assert res_omitted["ok"] is False
        assert res_omitted["error"]["code"] == "INVALID_REQUEST"
        assert not ev_a.is_set()

        # Matching target cancels A
        res_match = sc._handle(
            {"protocol": 1, "id": "c3", "method": "cancel_audit", "params": {"target_id": "app-aaaaaaaaaaaa"}}
        )
        assert res_match["ok"] is True
        assert res_match["result"]["cancelled"] is True
        assert ev_a.is_set()
    finally:
        sc._unregister_operation("req-a")

    # Cancellation after completion must return NO_ACTIVE_AUDIT
    res_after = sc._handle(
        {"protocol": 1, "id": "c4", "method": "cancel_audit", "params": {"target_id": "app-aaaaaaaaaaaa"}}
    )
    assert res_after["ok"] is False
    assert res_after["error"]["code"] == "NO_ACTIVE_AUDIT"


def test_sidecar_queued_cancellation_and_shutdown_matrix(tmp_path: Path) -> None:
    # 1. Invalid protocol shutdown followed by valid health, then normal idle shutdown
    p = subprocess.Popen(
        _sidecar_cmd(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert p.stdin and p.stdout
    try:
        p.stdin.write(b'{"protocol":99,"id":"bad-sd","method":"shutdown","params":{}}\n')
        p.stdin.flush()
        r_bad = json.loads(p.stdout.readline().decode("utf-8"))
        assert r_bad["ok"] is False
        assert r_bad["error"]["code"] == "INVALID_PROTOCOL_VERSION"

        p.stdin.write(b'{"protocol":1,"id":"h1","method":"health","params":{}}\n')
        p.stdin.flush()
        r_h = json.loads(p.stdout.readline().decode("utf-8"))
        assert r_h["ok"] is True

        p.stdin.write(b'{"protocol":1,"id":"sd1","method":"shutdown","params":{}}\n')
        p.stdin.flush()
        r_sd = json.loads(p.stdout.readline().decode("utf-8"))
        assert r_sd["ok"] is True
        assert r_sd["result"]["status"] == "shutting_down"
        assert p.wait(timeout=5) == 0
    finally:
        if p.poll() is None:
            p.kill()

    # 2. Queued cancellation: start A, immediately queue B & cancel B -> B returns AUDIT_CANCELLED
    pkt_dir = tmp_path / "pkt"
    pkt_dir.mkdir()
    for idx in range(4):
        _make_pdf(
            pkt_dir / f"application_form_{idx}.pdf",
            "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
        )
    sub_env = {
        **os.environ,
        "DOCUREADY_WORKSPACE_ROOT": str(tmp_path),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
    }
    p2 = subprocess.Popen(
        _sidecar_cmd(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=sub_env,
    )
    assert p2.stdin and p2.stdout
    try:
        batch = (
            json.dumps({
                "protocol": 1,
                "id": "a1",
                "method": "audit_packet",
                "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-a", "as_of": "2026-11-16"},
            }).encode("utf-8") + b"\n"
            + json.dumps({
                "protocol": 1,
                "id": "b1",
                "method": "audit_packet",
                "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-b", "as_of": "2026-11-16"},
            }).encode("utf-8") + b"\n"
            + json.dumps({
                "protocol": 1,
                "id": "cb1",
                "method": "cancel_audit",
                "params": {"target_id": "pkt-b", "request_id": "b1"},
            }).encode("utf-8") + b"\n"
        )
        p2.stdin.write(batch)
        p2.stdin.flush()

        responses: dict[str, dict] = {}
        deadline = time.time() + 15
        while len(responses) < 3 and time.time() < deadline:
            raw = p2.stdout.readline()
            if not raw:
                break
            msg = json.loads(raw.decode("utf-8"))
            if "id" in msg:
                responses[msg["id"]] = msg

        assert responses["cb1"]["ok"] is True
        assert responses["b1"]["ok"] is False
        assert responses["b1"]["error"]["code"] == "AUDIT_CANCELLED"
        assert responses["a1"]["ok"] is True

        # Shutdown while idle and check EOF handling
        p2.stdin.write(b'{"protocol":1,"id":"sd2","method":"shutdown","params":{}}\n')
        p2.stdin.flush()
        r_sd2 = json.loads(p2.stdout.readline().decode("utf-8"))
        assert r_sd2["ok"] is True
        assert p2.wait(timeout=5) == 0
    finally:
        if p2.poll() is None:
            p2.kill()


def test_sidecar_shutdown_survives_cleanup_permission_error(capsys: pytest.CaptureFixture[str]) -> None:
    import sidecar.docuready_sidecar as sc

    class _BrokenMgr:
        def cleanup_owned_workspace(self) -> bool:
            raise PermissionError("locked file on Windows")

    prev = getattr(sc, "_WORKFLOW_MANAGER", None)
    sc._WORKFLOW_MANAGER = _BrokenMgr()
    try:
        res = sc._handle({"protocol": 1, "id": "sd-perm", "method": "shutdown", "params": {}})
        assert res["ok"] is True
        assert res["result"]["status"] == "shutting_down"
        assert "locked file on Windows" in capsys.readouterr().err
    finally:
        sc._WORKFLOW_MANAGER = prev


def test_sidecar_eof_while_idle_and_during_active_work(tmp_path: Path) -> None:
    # EOF while idle
    p_idle = subprocess.Popen(
        _sidecar_cmd(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert p_idle.stdin
    p_idle.stdin.write(b'{"protocol":1,"id":"h-eof","method":"health","params":{}}\n')
    p_idle.stdin.close()
    assert p_idle.wait(timeout=10) == 0

    # EOF during active work (audit_packet followed by immediate stdin close)
    pkt_dir = tmp_path / "pkt_eof"
    pkt_dir.mkdir()
    _make_pdf(pkt_dir / "application_form.pdf", "Applicant Full Name: Priya Nair")
    p_act = subprocess.Popen(
        _sidecar_cmd(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={
            **os.environ,
            "DOCUREADY_WORKSPACE_ROOT": str(tmp_path),
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
    )
    assert p_act.stdin
    p_act.stdin.write(
        json.dumps({
            "protocol": 1,
            "id": "eof-act",
            "method": "audit_packet",
            "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-eof", "as_of": "2026-11-16"},
        }).encode("utf-8") + b"\n"
    )
    p_act.stdin.close()
    p_act.communicate(timeout=15)
    assert p_act.returncode == 0


# ---------------------------------------------------------------------------
# A4 + A5 + A6 + C8: Post-validation cancellation, date/error preservation, staleness
# ---------------------------------------------------------------------------


def test_pipeline_cancellation_after_final_validation_commits_nothing(tmp_path: Path) -> None:
    mgr = ApplicantWorkflowManager(base_workspace=tmp_path / "ws")
    session = mgr.start_application("generic.demo", as_of="2026-11-13")
    app_form = _make_pdf(
        tmp_path / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    mgr.add_documents(session.app_id, [str(app_form)])

    cancelled = False
    orig_validate = AuditPipeline.__dict__["load_and_audit_packet"]

    def _cancel_during_validation(self_engine, *args, **kwargs):
        nonlocal cancelled
        res = orig_validate_packet(self_engine, *args, **kwargs)
        cancelled = True
        return res

    from docuready.rules.engine import PackExecutionEngine

    orig_validate_packet = PackExecutionEngine.validate_packet
    with patch.object(PackExecutionEngine, "validate_packet", _cancel_during_validation):
        with pytest.raises(AuditCancelledError):
            mgr.execute_scheme(session.app_id, cancel_check=lambda: cancelled)

    after = mgr.get_session(session.app_id)
    assert after.audit_result is None
    assert after.stage == WorkflowStage.READY_FOR_VALIDATION


def test_workflow_cancellation_preserves_date_error_and_replacement_reaudit(tmp_path: Path) -> None:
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
    executed = mgr.execute_scheme(session.app_id, as_of="2026-11-13")
    assert executed.audit_result is not None

    # Cancel execute with new as_of -> restores 2026-11-13 and prior audit_result
    with pytest.raises(AuditCancelledError):
        mgr.execute_scheme(session.app_id, as_of="2026-11-14", cancel_check=lambda: True)
    after_cancel = mgr.get_session(session.app_id)
    assert after_cancel.as_of == "2026-11-13"
    assert after_cancel.audit_result is not None

    # Put session in RECOVERABLE_ERROR with prior last_error, then cancel retry with new date
    rec = mgr._sessions[session.app_id]
    rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
    rec.state.last_error = "Prior transient failure"
    with pytest.raises(AuditCancelledError):
        mgr.validate_documents(session.app_id, as_of="2026-11-15", cancel_check=lambda: True)
    after_err_cancel = mgr.get_session(session.app_id)
    assert after_err_cancel.stage == WorkflowStage.RECOVERABLE_ERROR
    assert after_err_cancel.last_error == "Prior transient failure"
    assert after_err_cancel.as_of == "2026-11-13"

    # Successful retry clears last_error, and C8: validate_documents with new date marks audit_stale
    mgr.validate_documents(session.app_id, as_of="2026-11-14")
    after_val = mgr.get_session(session.app_id)
    assert after_val.as_of == "2026-11-14"
    assert after_val.last_error is None
    assert after_val.audit_result is None
    assert after_val.audit_stale is True

    # A6: replacement re-audit cancellation preserves replacement + history and leaves audit_stale=True
    new_inc = _make_pdf(
        tmp_path / "income_cert_v2.pdf",
        "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 02/01/2026",
    )
    with pytest.raises(AuditCancelledError):
        mgr.replace_document(
            session.app_id,
            str(new_inc),
            slot_id="income_certificate",
            reaudit=True,
            cancel_check=lambda: True,
        )
    after_rep = mgr.get_session(session.app_id)
    assert after_rep.stage == WorkflowStage.READY_FOR_VALIDATION
    assert after_rep.audit_result is None
    assert after_rep.audit_stale is True
    assert len(after_rep.replacement_history) == 1


# ---------------------------------------------------------------------------
# C2-C7: Pack consistency, Indic extraction, cross-script, duplicates, redaction
# ---------------------------------------------------------------------------


def test_generic_demo_pack_and_bundled_pack_are_identical_and_mrk01_consistent() -> None:
    repo_dir = Path("packs/generic.demo")
    bundled_dir = Path("src/docuready/_bundled_packs/generic.demo")
    repo_files = {p.relative_to(repo_dir).as_posix(): p.read_bytes() for p in repo_dir.rglob("*") if p.is_file()}
    bundled_files = {p.relative_to(bundled_dir).as_posix(): p.read_bytes() for p in bundled_dir.rglob("*") if p.is_file()}
    assert repo_files == bundled_files

    pack, sources = load_pack(repo_dir)
    mrk_rule = next(r for r in pack.rules if r.id == "RULE-MRK-01")
    assert "Section 4.2" in mrk_rule.citation.clause
    src_mrk = next(s for s in sources.sources if s.id == "SRC-MRK-01")
    assert "Section 4.2" in src_mrk.clause


def test_indic_table_and_empty_label_extraction() -> None:
    extractor = DocumentExtractor()

    class _MockPage:
        def __init__(self, text: str) -> None:
            self._text = text

        def get_text(self, *_args, **_kwargs) -> str:
            return self._text

        def search_for(self, *_args, **_kwargs):
            return []

    table_fields = extractor._parse_fields_vector(
        [_MockPage("| पिता का नाम: रमेश शर्मा |\n| नाम: सुरेश शर्मा |")],
        DocumentType.INCOME_CERT,
        "table.pdf",
    )
    assert table_fields["applicant_name"].normalized_value == "सुरेश शर्मा"

    nextline_fields = extractor._parse_fields_vector(
        [_MockPage("नाम:\nसुरेश शर्मा")],
        DocumentType.INCOME_CERT,
        "nextline.pdf",
    )
    assert nextline_fields["applicant_name"].normalized_value == "सुरेश शर्मा"


def test_cross_script_returns_review_not_fail() -> None:
    res = compare_names("रमेश नायक", "Ramesh Nayak")
    assert res["grade"] == MatchGrade.AMBIGUOUS
    assert res["status"] == "REVIEW"
    assert res["type"] == "CROSS_SCRIPT_TRANSLITERATION_REVIEW"


def test_replace_document_and_reaudit_preserves_duplicate_slots_across_new_packet_id(tmp_path: Path) -> None:
    pkt = tmp_path / "pkt_dup2"
    pkt.mkdir()
    _make_pdf(
        pkt / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    _make_pdf(pkt / "income_cert.pdf", "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026")
    _make_pdf(pkt / "income_cert_extra.pdf", "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026")
    new_app = _make_pdf(
        tmp_path / "application_form_v2.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )

    pipeline = AuditPipeline(pack_dir="packs/odisha.subhadra", as_of=date(2024, 10, 1))
    _, docs = pipeline.load_and_audit_packet(pkt, packet_id="ORIG_PKT", as_of=date(2024, 10, 1))
    # Call with default packet_id="REPLACED_PACKET" without explicit duplicate_slots
    reaudit_res, _ = pipeline.replace_document_and_reaudit(
        current_docs=docs,
        replacement_file_path=str(new_app),
        doc_type=DocumentType.APPLICATION_FORM,
        as_of=date(2024, 10, 1),
    )
    dup_slot = next(s for s in reaudit_res.slot_statuses if s.slot_id == "income_certificate")
    assert dup_slot.state.value == "DUPLICATE"
    assert len(dup_slot.duplicate_documents) == 2


def test_redacted_evidence_emits_distinct_opaque_document_refs() -> None:
    payload = {
        "findings": [
            {
                "rule_id": "RULE-INC-01",
                "message": "Check Priya_Income_2025.pdf",
                "remediation": "Review",
                "evidence": [
                    {"document_type": "INCOME_CERT", "file_name": "Priya_Income_2025.pdf", "raw_snippet": "x", "page_number": 1},
                    {"document_type": "INCOME_CERT", "file_name": "Priya_Income_2026.pdf", "raw_snippet": "y", "page_number": 1},
                ],
            }
        ]
    }
    redacted = redact_audit_result_dict(payload)
    ev0, ev1 = redacted["findings"][0]["evidence"]
    assert ev0["file_name"] == "[REDACTED DOCUMENT]"
    assert ev1["file_name"] == "[REDACTED DOCUMENT]"
    assert ev0["document_ref"].startswith("doc-ref-")
    assert ev1["document_ref"].startswith("doc-ref-")
    assert ev0["document_ref"] != ev1["document_ref"]
