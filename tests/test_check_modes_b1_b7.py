"""Focused backend and sidecar tests for Single Document, Grouped, and Welfare Scheme check modes."""

from __future__ import annotations

from pathlib import Path
import fitz
import pytest

from docuready.domain.enums import Status
from docuready.domain.models import DocumentType
from docuready.pipeline import AuditPipeline
from sidecar.docuready_sidecar import _handle


def _make_pdf(path: Path, text: str) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()
    return path


def test_single_document_mode_skips_unrelated_slots_and_cross_doc_mismatches(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(tmp_path))
    pkt_dir = tmp_path / "pkt-single"
    pkt_dir.mkdir()
    _make_pdf(
        pkt_dir / "income_cert.pdf",
        "Income Certificate\nApplicant Name: Ramesh Nayak\nAnnual Family Income: Rs. 1,80,000\nIssue Date: 10/10/2025",
    )

    resp = _handle({
        "protocol": 1,
        "id": "req-single",
        "method": "audit_packet",
        "params": {
            "packet_dir": str(pkt_dir),
            "packet_id": "pkt-single",
            "as_of": "2026-11-16",
            "check_mode": "single_document",
            "document_type": "INCOME_CERT",
        },
    })
    assert resp["ok"] is True
    findings = resp["result"]["audit"]["findings"]
    assert not any(f["rule_id"] == "RULE-DOC-01" for f in findings)
    assert not any(len(f["documents_involved"]) >= 2 for f in findings)


def test_grouped_documents_mode_runs_cross_doc_without_invented_mandatory_slots(tmp_path: Path, monkeypatch):
    import shutil
    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(tmp_path))
    pkt_dir = tmp_path / "pkt-grouped"
    pkt_dir.mkdir()
    src_pkt = Path("synthetic_data/pkt_04_income_conflict")
    shutil.copy2(src_pkt / "income_cert.pdf", pkt_dir / "income_cert.pdf")
    shutil.copy2(src_pkt / "application_form.pdf", pkt_dir / "application_form.pdf")

    resp = _handle({
        "protocol": 1,
        "id": "req-grouped",
        "method": "audit_packet",
        "params": {
            "packet_dir": str(pkt_dir),
            "packet_id": "pkt-grouped",
            "as_of": "2026-11-16",
            "check_mode": "grouped_documents",
        },
    })
    assert resp["ok"] is True
    findings = resp["result"]["audit"]["findings"]
    assert not any(f["rule_id"] == "RULE-DOC-01" for f in findings)
    assert any(len(f["documents_involved"]) >= 2 for f in findings)


def test_welfare_scheme_mode_fails_closed_on_unknown_scheme_and_keeps_advisory_non_blocking(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(tmp_path))
    pkt_dir = tmp_path / "pkt-scheme"
    pkt_dir.mkdir()
    _make_pdf(pkt_dir / "aadhaar.pdf", "Aadhaar Card\nName: Ramesh Nayak\nDOB: 14/05/2003")

    with pytest.raises(ValueError, match="Unsupported scheme_id"):
        _handle({
            "protocol": 1,
            "id": "req-bad-scheme",
            "method": "audit_packet",
            "params": {
                "packet_dir": str(pkt_dir),
                "packet_id": "pkt-scheme",
                "as_of": "2026-11-16",
                "check_mode": "welfare_scheme",
                "scheme_id": "nonexistent_scheme",
            },
        })

    # Advisory unverified scheme must not fail on missing slots
    resp_adv = _handle({
        "protocol": 1,
        "id": "req-adv-scheme",
        "method": "audit_packet",
        "params": {
            "packet_dir": str(pkt_dir),
            "packet_id": "pkt-scheme",
            "as_of": "2026-11-16",
            "check_mode": "welfare_scheme",
            "scheme_id": "pm_kisan_advisory",
        },
    })
    assert resp_adv["ok"] is True
    assert not any(f["rule_id"] == "RULE-DOC-01" for f in resp_adv["result"]["audit"]["findings"])
