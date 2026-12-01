"""Final hardening regression tests for PR #105 (A2-A7, C1-C8)."""

from __future__ import annotations

import json
import os
import queue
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


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _sidecar_cmd() -> list[str]:
    return [sys.executable, str(REPO_ROOT / "sidecar" / "docuready_sidecar.py"), "--stdio"]


class _BoundedSidecarClient:
    """Cross-platform subprocess JSON-lines client with non-blocking bounded reads and guaranteed reap."""

    def __init__(self, cmd: list[str], env: dict[str, str] | None = None) -> None:
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        assert self.proc.stdin and self.proc.stdout and self.proc.stderr
        self._stdout_q: queue.Queue[bytes | None] = queue.Queue()
        self._stderr_chunks: list[bytes] = []
        self._stderr_cond = threading.Condition()
        self._stdout_thread = threading.Thread(target=self._pump_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._pump_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

    def _pump_stdout(self) -> None:
        assert self.proc.stdout is not None
        try:
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    break
                self._stdout_q.put(line)
        finally:
            self._stdout_q.put(None)

    def _pump_stderr(self) -> None:
        assert self.proc.stderr is not None
        while True:
            chunk = self.proc.stderr.readline()
            if not chunk:
                break
            with self._stderr_cond:
                self._stderr_chunks.append(chunk)
                self._stderr_cond.notify_all()

    def stderr_text(self) -> str:
        with self._stderr_cond:
            return b"".join(self._stderr_chunks).decode("utf-8", errors="replace")

    def wait_for_stderr(self, substring: str, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        with self._stderr_cond:
            while True:
                text = b"".join(self._stderr_chunks).decode("utf-8", errors="replace")
                if substring in text:
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"Timed out waiting for stderr substring {substring!r}; got {text!r}"
                    )
                self._stderr_cond.wait(timeout=remaining)

    def send(self, payload: dict[str, object]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(payload).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def read_frame(self, timeout: float = 10.0) -> dict:
        try:
            raw = self._stdout_q.get(timeout=timeout)
        except queue.Empty as exc:
            alive = self.proc.poll() is None
            raise TimeoutError(
                f"Timed out after {timeout:.2f}s waiting for sidecar stdout "
                f"(alive={alive}, returncode={self.proc.returncode}); stderr={self.stderr_text()!r}"
            ) from exc
        if raw is None:
            raise EOFError(
                f"Sidecar closed stdout before replying (returncode={self.proc.poll()}); "
                f"stderr={self.stderr_text()!r}"
            )
        return json.loads(raw.decode("utf-8"))

    def read_until_ids(self, expected_ids: set[str], timeout: float = 15.0) -> dict[str, dict]:
        responses: dict[str, dict] = {}
        deadline = time.monotonic() + timeout
        while len(responses) < len(expected_ids):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Timed out waiting for response ids {sorted(expected_ids - set(responses))}; "
                    f"received={sorted(responses)}; stderr={self.stderr_text()!r}"
                )
            msg = self.read_frame(timeout=remaining)
            msg_id = msg.get("id")
            if isinstance(msg_id, str) and msg_id in expected_ids:
                responses[msg_id] = msg
        return responses

    def wait_exit(self, timeout: float = 5.0) -> int:
        return self.proc.wait(timeout=timeout)

    def close(self) -> None:
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                try:
                    self.proc.stdin.close()
                except OSError:
                    pass
            if self.proc.poll() is None:
                try:
                    self.proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5.0)
        finally:
            for stream in (self.proc.stdout, self.proc.stderr):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass
            self._stdout_thread.join(timeout=1.0)
            self._stderr_thread.join(timeout=1.0)

    def __enter__(self) -> "_BoundedSidecarClient":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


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
    with _BoundedSidecarClient(_sidecar_cmd()) as client:
        client.send({"protocol": 99, "id": "bad-sd", "method": "shutdown", "params": {}})
        r_bad = client.read_frame(timeout=10)
        assert r_bad["ok"] is False
        assert r_bad["error"]["code"] == "INVALID_PROTOCOL_VERSION"

        client.send({"protocol": 1, "id": "h1", "method": "health", "params": {}})
        r_h = client.read_frame(timeout=10)
        assert r_h["ok"] is True

        client.send({"protocol": 1, "id": "sd1", "method": "shutdown", "params": {}})
        r_sd = client.read_frame(timeout=10)
        assert r_sd["ok"] is True
        assert r_sd["result"]["status"] == "shutting_down"
        assert client.wait_exit(timeout=5) == 0

    # 2. Deterministic queued cancellation:
    #    1) Audit A enters worker and blocks at checkpoint -> 2) Queue B & cancel B ->
    #    3) Receive cancel ack -> 4) Release A -> 5) Prove B never ran, sidecar stays alive & session retrievable.
    pkt_dir = tmp_path / "pkt"
    pkt_dir.mkdir()
    _make_pdf(
        pkt_dir / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    entered_flag = tmp_path / "a_entered.flag"
    release_flag = tmp_path / "a_release.flag"
    b_executed_flag = tmp_path / "b_executed.flag"

    checkpoint_harness = (
        "import pathlib, sys, time\n"
        f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
        f"sys.path.insert(0, {str(REPO_ROOT / 'src')!r})\n"
        "from docuready.pipeline import AuditPipeline\n"
        "import sidecar.docuready_sidecar as sc\n"
        f"entered = pathlib.Path({str(entered_flag)!r})\n"
        f"release = pathlib.Path({str(release_flag)!r})\n"
        f"b_exec = pathlib.Path({str(b_executed_flag)!r})\n"
        "_orig = AuditPipeline.load_and_audit_packet\n"
        "def _wrapped(self, packet_dir, packet_id=None, *args, **kwargs):\n"
        "    if packet_id == 'pkt-a':\n"
        "        entered.write_text('entered', encoding='utf-8')\n"
        "        deadline = time.monotonic() + 10.0\n"
        "        while not release.exists() and time.monotonic() < deadline:\n"
        "            time.sleep(0.01)\n"
        "    elif packet_id == 'pkt-b':\n"
        "        b_exec.write_text('executed', encoding='utf-8')\n"
        "    return _orig(self, packet_dir, packet_id=packet_id, *args, **kwargs)\n"
        "AuditPipeline.load_and_audit_packet = _wrapped\n"
        "sys.argv = ['docuready_sidecar.py', '--stdio']\n"
        "raise SystemExit(sc.main())\n"
    )
    sub_env = {
        **os.environ,
        "DOCUREADY_WORKSPACE_ROOT": str(tmp_path),
        "PYTHONPATH": str(REPO_ROOT / "src"),
    }
    with _BoundedSidecarClient([sys.executable, "-c", checkpoint_harness], env=sub_env) as client:
        # 1. Start Audit A and wait deterministically for worker checkpoint entry
        client.send({
            "protocol": 1,
            "id": "a1",
            "method": "audit_packet",
            "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-a", "as_of": "2026-11-16"},
        })
        wait_deadline = time.monotonic() + 10.0
        while not entered_flag.exists() and time.monotonic() < wait_deadline:
            assert client.proc.poll() is None, f"Sidecar exited early: {client.stderr_text()}"
            time.sleep(0.01)
        assert entered_flag.exists(), f"Audit A never reached worker checkpoint; stderr={client.stderr_text()!r}"

        # 2. Queue Audit B while worker is blocked on A, then cancel B
        client.send({
            "protocol": 1,
            "id": "b1",
            "method": "audit_packet",
            "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-b", "as_of": "2026-11-16"},
        })
        client.send({
            "protocol": 1,
            "id": "cb1",
            "method": "cancel_audit",
            "params": {"target_id": "pkt-b", "request_id": "b1"},
        })

        # 3. Cancellation ack must arrive BEFORE A is released
        ack = client.read_until_ids({"cb1"}, timeout=5.0)
        assert ack["cb1"]["ok"] is True
        assert ack["cb1"]["result"]["cancelled"] is True

        # 4. Release Audit A and verify A completes while B is cancelled without executing
        release_flag.write_text("release", encoding="utf-8")
        outcomes = client.read_until_ids({"a1", "b1"}, timeout=15.0)
        assert outcomes["a1"]["ok"] is True
        assert outcomes["b1"]["ok"] is False
        assert outcomes["b1"]["error"]["code"] == "AUDIT_CANCELLED"
        assert not b_executed_flag.exists(), "Queued Audit B executed despite pre-execution cancellation"

        # 5. Persistent sidecar remains alive and workflow session remains retrievable
        client.send({"protocol": 1, "id": "h-alive", "method": "health", "params": {}})
        assert client.read_until_ids({"h-alive"}, timeout=5.0)["h-alive"]["ok"] is True

        client.send({
            "protocol": 1,
            "id": "ws-start",
            "method": "workflow_start",
            "params": {"scheme_id": "generic.demo"},
        })
        ws_res = client.read_until_ids({"ws-start"}, timeout=5.0)["ws-start"]
        assert ws_res["ok"] is True
        app_id = ws_res["result"]["session"]["app_id"]

        client.send({
            "protocol": 1,
            "id": "ws-get",
            "method": "workflow_get_session",
            "params": {"app_id": app_id},
        })
        ws_get = client.read_until_ids({"ws-get"}, timeout=5.0)["ws-get"]
        assert ws_get["ok"] is True
        assert ws_get["result"]["session"]["app_id"] == app_id

        # 6. Orderly shutdown
        client.send({"protocol": 1, "id": "sd2", "method": "shutdown", "params": {}})
        r_sd2 = client.read_until_ids({"sd2"}, timeout=5.0)["sd2"]
        assert r_sd2["ok"] is True
        assert client.wait_exit(timeout=5) == 0


def test_bounded_sidecar_client_times_out_and_reaps_silent_child() -> None:
    silent_script = (
        "import sys, time\n"
        "sys.stderr.write('silent-child-diag\\n')\n"
        "sys.stderr.flush()\n"
        "time.sleep(30)\n"
    )
    with _BoundedSidecarClient([sys.executable, "-c", silent_script]) as client:
        proc = client.proc
        client.wait_for_stderr("silent-child-diag", timeout=5.0)
        t0 = time.monotonic()
        with pytest.raises(TimeoutError) as exc_info:
            client.read_frame(timeout=0.4)
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0
        assert "silent-child-diag" in str(exc_info.value)
    assert proc.poll() is not None

    # Child that never emits the expected stderr marker also times out cleanly and is reaped
    with _BoundedSidecarClient([sys.executable, "-c", "import time; time.sleep(30)"]) as client2:
        proc2 = client2.proc
        with pytest.raises(TimeoutError):
            client2.wait_for_stderr("never-written", timeout=0.25)
    assert proc2.poll() is not None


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
    # EOF while idle: pass frame via communicate(input=...) so Python 3.11-3.14 never flushes a closed stdin
    p_idle = subprocess.Popen(
        _sidecar_cmd(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        out_idle, err_idle = p_idle.communicate(
            input=b'{"protocol":1,"id":"h-eof","method":"health","params":{}}\n',
            timeout=10,
        )
        assert p_idle.returncode == 0, f"Idle EOF exited {p_idle.returncode}: {err_idle.decode('utf-8', errors='replace')}"
        r_idle = json.loads(out_idle.decode("utf-8").splitlines()[0])
        assert r_idle["ok"] is True
    finally:
        if p_idle.poll() is None:
            p_idle.kill()
            p_idle.wait(timeout=5)

    # EOF during active work (audit_packet followed by immediate stdin EOF via communicate)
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
            "PYTHONPATH": str(REPO_ROOT / "src"),
        },
    )
    try:
        frame = (
            json.dumps({
                "protocol": 1,
                "id": "eof-act",
                "method": "audit_packet",
                "params": {"packet_dir": str(pkt_dir), "packet_id": "pkt-eof", "as_of": "2026-11-16"},
            }).encode("utf-8")
            + b"\n"
        )
        out_act, err_act = p_act.communicate(input=frame, timeout=15)
        assert p_act.returncode == 0, f"Active EOF exited {p_act.returncode}: {err_act.decode('utf-8', errors='replace')}"
        frames = [json.loads(line) for line in out_act.decode("utf-8").splitlines() if line.strip()]
        r_act = next((m for m in frames if m.get("id") == "eof-act"), None)
        assert r_act is not None, f"Missing response for eof-act in stdout frames: {frames!r}"
        assert r_act["ok"] is True
    finally:
        if p_act.poll() is None:
            p_act.kill()
            p_act.wait(timeout=5)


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


def test_generic_demo_pack_and_bundled_pack_are_identical_and_mrk01_consistent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    repo_dir = REPO_ROOT / "packs" / "generic.demo"
    bundled_dir = REPO_ROOT / "src" / "docuready" / "_bundled_packs" / "generic.demo"
    repo_files = {p.relative_to(repo_dir).as_posix(): p.read_bytes() for p in repo_dir.rglob("*") if p.is_file()}
    bundled_files = {p.relative_to(bundled_dir).as_posix(): p.read_bytes() for p in bundled_dir.rglob("*") if p.is_file()}
    assert repo_files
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


@pytest.mark.parametrize(
    ("doc_type", "replacement_name", "expected_duplicates"),
    [
        (DocumentType.APPLICATION_FORM, "application_form_v2.pdf", ["income_cert.pdf", "income_cert_extra.pdf"]),
        (DocumentType.INCOME_CERT, "income_cert_v2.pdf", ["income_cert_v2.pdf", "income_cert_extra.pdf"]),
    ],
)
def test_replace_document_and_reaudit_preserves_duplicate_slots_across_new_packet_id(
    tmp_path: Path, doc_type: DocumentType, replacement_name: str, expected_duplicates: list[str],
) -> None:
    pkt = tmp_path / "pkt_dup2"
    pkt.mkdir()
    _make_pdf(
        pkt / "application_form.pdf",
        "Applicant Full Name: Priya Nair\nDate of Birth (DOB): 01/01/2000\nDeclared Annual Family Income: 95000",
    )
    _make_pdf(pkt / "income_cert.pdf", "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026")
    _make_pdf(pkt / "income_cert_extra.pdf", "Applicant Name: Priya Nair\nAnnual Family Income: 95000\nIssue Date: 01/01/2026")
    source_name = "income_cert.pdf" if doc_type == DocumentType.INCOME_CERT else "application_form.pdf"
    replacement = tmp_path / replacement_name
    replacement.write_bytes((pkt / source_name).read_bytes())

    pipeline = AuditPipeline(pack_dir=str(REPO_ROOT / "packs" / "odisha.subhadra"), as_of=date(2024, 10, 1))
    original, docs = pipeline.load_and_audit_packet(pkt, packet_id="ORIG_PKT", as_of=date(2024, 10, 1))
    # Call with default packet_id="REPLACED_PACKET" without explicit duplicate_slots
    reaudit_res, _ = pipeline.replace_document_and_reaudit(
        current_docs=docs,
        replacement_file_path=str(replacement),
        doc_type=doc_type,
        as_of=date(2024, 10, 1),
    )
    dup_slot = next(s for s in reaudit_res.slot_statuses if s.slot_id == "income_certificate")
    assert dup_slot.state.value == "DUPLICATE"
    assert dup_slot.duplicate_documents == expected_duplicates
    original_slot = next(s for s in original.slot_statuses if s.slot_id == "income_certificate")
    assert dup_slot.reason_code == original_slot.reason_code == "EVIDENCE_UNCERTAIN"
    finding = next(f for f in reaudit_res.findings if f.rule_id == "RULE-SLOT-DUP")
    assert [e.file_name for e in finding.evidence] == expected_duplicates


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
