"""Focused tests for B4 (ephemeral duplicate detection), B6 (evidence graph), and B7 (audit history) salvage."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import fitz
import pytest

from docuready.domain.enums import Readiness, Status
from docuready.domain.models import (
    AuditResult,
    DocumentType,
    ExtractedDocument,
    ExtractedField,
)
from docuready.evidence.audit_history import AuditHistoryStore, compare_audit_runs
from docuready.evidence.duplicate_detector import (
    analyze_packet_duplicates,
    build_duplicate_findings,
)
from docuready.evidence.graph import EdgeType, NodeType, build_evidence_graph
from docuready.ingest.extractor import MAX_PDF_PAGES
from docuready.pipeline import AuditCancelledError, AuditPipeline


def _make_pdf(path: Path, text: str, pages: int = 1) -> Path:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{text}\nPage {i + 1}", fontsize=12)
    doc.save(str(path))
    doc.close()
    return path


def test_b4_duplicate_detection_ephemeral_and_template_distinction(tmp_path: Path) -> None:
    p1 = _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nApplicant: Priya Test\nIncome: Rs. 80000")
    p2 = _make_pdf(tmp_path / "caste_cert.pdf", "Income Certificate\nApplicant: Priya Test\nIncome: Rs. 80000")
    p2.write_bytes(p1.read_bytes())

    d1 = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(p1), raw_text="Income Certificate Priya Test 80000")
    d2 = ExtractedDocument(doc_type=DocumentType.CASTE_CERT, file_path=str(p2), raw_text="Income Certificate Priya Test 80000")

    r1 = analyze_packet_duplicates([d1, d2])
    r2 = analyze_packet_duplicates([d1, d2])
    assert any(m.is_duplicate and m.kind == "EXACT_BINARY" for m in r1.matches)
    assert r1.binary_tokens != r2.binary_tokens

    findings = build_duplicate_findings(r1)
    assert len(findings) >= 1
    assert findings[0].resolved_status == Status.REVIEW
    assert findings[0].penalty == 0
    assert findings[0].evidence[0].file_name == ""

    t1 = ExtractedDocument(
        doc_type=DocumentType.INCOME_CERT,
        file_path=str(tmp_path / "t1.pdf"),
        raw_text="Government of Odisha Revenue Department Standard Certificate Format For Scholarship Verification Only Applicant Alpha",
        fields={
            "applicant_name": ExtractedField(field_name="applicant_name", raw_value="Applicant Alpha", normalized_value="Applicant Alpha"),
            "certificate_no": ExtractedField(field_name="certificate_no", raw_value="CERT-001", normalized_value="CERT-001"),
        },
    )
    t2 = ExtractedDocument(
        doc_type=DocumentType.RESIDENCE_CERT,
        file_path=str(tmp_path / "t2.pdf"),
        raw_text="Government of Odisha Revenue Department Standard Certificate Format For Scholarship Verification Only Applicant Beta",
        fields={
            "applicant_name": ExtractedField(field_name="applicant_name", raw_value="Applicant Beta", normalized_value="Applicant Beta"),
            "certificate_no": ExtractedField(field_name="certificate_no", raw_value="CERT-002", normalized_value="CERT-002"),
        },
    )
    tmpl_report = analyze_packet_duplicates([t1, t2])
    assert any(m.kind == "SHARED_TEMPLATE" and not m.is_duplicate for m in tmpl_report.matches)
    assert build_duplicate_findings(tmpl_report) == []


def test_b4_page_limit_same_doc_type_and_stable_ids(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Gate 2A: Oversized PDF (> MAX_PDF_PAGES) must skip page rendering/visual comparison
    oversized = _make_pdf(tmp_path / "oversized.pdf", "Large PDF content with enough text for checks", pages=MAX_PDF_PAGES + 1)
    d_big = ExtractedDocument(doc_type=DocumentType.MARKSHEET, file_path=str(oversized), status="UNREADABLE", page_count=MAX_PDF_PAGES + 1)
    big_report = analyze_packet_duplicates([d_big])
    assert big_report.page_tokens == {}

    # Gate 2B: Two distinct income certificates with identical page-1 text but different binary encodings
    inc_a = _make_pdf(tmp_path / "income_a.pdf", "Annual Family Income Certificate 95000 Verified")
    inc_b = _make_pdf(tmp_path / "income_b.pdf", "Annual Family Income Certificate 95000 Verified\n ")
    # Ensure distinct binary bytes while page-1 normalized text matches
    assert inc_a.read_bytes() != inc_b.read_bytes()
    da = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(inc_a), raw_text="Annual Family Income Certificate 95000 Verified")
    db = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(inc_b), raw_text="Annual Family Income Certificate 95000 Verified")
    same_type_report = analyze_packet_duplicates([da, db], enable_visual=False)
    assert any(m.kind == "PAGE_TEXT" and m.is_duplicate and m.doc_uid_a != m.doc_uid_b for m in same_type_report.matches)

    # Gate 2C: Stable duplicate finding IDs across removal of an unrelated pair
    p3 = _make_pdf(tmp_path / "other_a.pdf", "Residence Certificate Distinct Content Here 12345")
    p4 = _make_pdf(tmp_path / "other_b.pdf", "Residence Certificate Distinct Content Here 12345")
    p4.write_bytes(p3.read_bytes())
    dc = ExtractedDocument(doc_type=DocumentType.RESIDENCE_CERT, file_path=str(p3))
    dd = ExtractedDocument(doc_type=DocumentType.CASTE_CERT, file_path=str(p4))

    rep_both = analyze_packet_duplicates([da, db, dc, dd], enable_visual=False)
    findings_both = build_duplicate_findings(rep_both)
    second_pair_id_before = next(f.rule_id for f in findings_both if "CASTE_CERT" in f.documents_involved)

    # Keep the same slot/uid positions by replacing pair 1 with non-duplicate
    da_clean = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(_make_pdf(tmp_path / "clean_a.pdf", "Unique Income A 11111111111111111")))
    db_clean = ExtractedDocument(doc_type=DocumentType.BANK_PASSBOOK, file_path=str(_make_pdf(tmp_path / "clean_b.pdf", "Unique Bank B 22222222222222222")))
    rep_after = analyze_packet_duplicates([da_clean, db_clean, dc, dd], enable_visual=False)
    findings_after = build_duplicate_findings(rep_after)
    assert second_pair_id_before in {f.rule_id for f in findings_after}


def test_b6_evidence_graph_unique_nodes_and_opaque_packet_id(tmp_path: Path) -> None:
    # Gate 3B: Directory named after fictional person must never leak into serialized graph
    person_dir = tmp_path / "Aarav Secret Person"
    person_dir.mkdir()
    p1 = _make_pdf(person_dir / "aadhaar.pdf", "Aadhaar\nName: Aarav Secret Person\nAadhaar: 9999 8888 7777")
    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    result, docs = pipeline.load_and_audit_packet(str(person_dir))

    assert "Aarav" not in result.packet_id
    assert pipeline.last_evidence_graph is not None
    serialized = json.dumps(pipeline.last_evidence_graph.to_dict())
    assert "Aarav" not in serialized
    assert "Secret" not in serialized
    assert "9999 8888 7777" not in serialized

    # Gate 3A: Two uploaded INCOME_CERT docs get separate graph nodes and no self-loop
    d1 = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(p1))
    d2 = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(p1))
    dup_rep = analyze_packet_duplicates([d1, d2], enable_visual=False)
    graph = build_evidence_graph(result, {DocumentType.INCOME_CERT: d1}, duplicate_report=dup_rep, run_id="run-1", ingested_docs=[d1, d2])
    doc_nodes = [n for n in graph.nodes.values() if n.node_type == NodeType.DOCUMENT]
    assert len(doc_nodes) == 2
    dup_edges = [e for e in graph.edges if e.edge_type == EdgeType.DUPLICATES]
    assert len(dup_edges) >= 1
    assert all(e.source_id != e.target_id for e in dup_edges)


def test_b7_audit_history_detachment_composite_diff_and_lineage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p1 = _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nName: Canary Person\nIncome: 120000")
    p2 = _make_pdf(tmp_path / "income_cert_v2.pdf", "Income Certificate\nName: Canary Person\nIncome: 95000")

    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    res1, docs1 = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-b7")
    docs1[DocumentType.AADHAAR] = ExtractedDocument(doc_type=DocumentType.AADHAAR, file_path=str(p1))

    # Gate 1A & 1B & 1C: Multiple findings with identical rule_id + detached snapshots
    caller_public = {
        "summary_counts": {"FAIL": 2, "PASS": 0},
        "findings": [
            {"rule_id": "RULE-SLOT-01", "status": "FAIL", "field": "income", "documents_involved": ["INCOME_CERT"]},
            {"rule_id": "RULE-SLOT-01", "status": "FAIL", "field": "aadhaar", "documents_involved": ["AADHAAR"]},
        ],
    }

    store = AuditHistoryStore()
    run1 = store.record_initial_run("pkt-b7", res1, docs1, caller_public, as_of="2026-11-16", scheme_id="generic.demo")

    # Mutate caller dict & returned history; stored state must remain untouched
    caller_public["findings"][0]["status"] = "PASS"
    hist_copy = store.get_history("pkt-b7")
    hist_copy[0]["document_slots"]["INCOME_CERT"]["doc_id"] = "tampered"
    hist_copy[0]["findings_snapshot"][0]["status"] = "TAMPERED"
    assert store.get_history("pkt-b7")[0]["document_slots"]["INCOME_CERT"]["doc_id"] != "tampered"
    assert store.get_history("pkt-b7")[0]["findings_snapshot"][0]["status"] == "FAIL"

    # Gate 1E: Duplicate initial run must not silently overwrite
    with pytest.raises(ValueError, match="already exists"):
        store.record_initial_run("pkt-b7", res1, docs1, caller_public, as_of="2026-11-16")

    # Gate 1D: Replacement A -> A2 preserves B's doc_id, and A2 -> A3 keeps chain connected
    res2, docs2 = pipeline.replace_document_and_reaudit(docs1, str(p2), DocumentType.INCOME_CERT, packet_id="pkt-b7")
    aadhaar_id_1 = run1.document_slots["AADHAAR"]["doc_id"]
    income_id_1 = run1.document_slots["INCOME_CERT"]["doc_id"]

    pub2 = {
        "summary_counts": {"FAIL": 1, "PASS": 1},
        "findings": [
            {"rule_id": "RULE-SLOT-01", "status": "PASS", "field": "income", "documents_involved": ["INCOME_CERT"]},
            {"rule_id": "RULE-SLOT-01", "status": "FAIL", "field": "aadhaar", "documents_involved": ["AADHAAR"]},
        ],
    }
    rep1 = store.record_replacement_run("pkt-b7", DocumentType.INCOME_CERT, "income_cert.pdf", "income_cert_v2.pdf", "Updated", res2, docs2, pub2, as_of="2026-11-16")
    assert rep1["run"]["document_slots"]["AADHAAR"]["doc_id"] == aadhaar_id_1
    income_id_2 = rep1["run"]["document_slots"]["INCOME_CERT"]["doc_id"]
    assert income_id_2 != income_id_1
    assert rep1["run"]["document_slots"]["INCOME_CERT"]["replaces"] == income_id_1
    # Gate 1C: Only INCOME_CERT transitioned; AADHAAR remained persisting FAIL
    assert len(rep1["comparison"]["resolved_findings"]) == 1
    assert rep1["comparison"]["resolved_findings"][0]["field"] == "income"
    assert len(rep1["comparison"]["persisting_findings"]) == 1
    assert rep1["comparison"]["persisting_findings"][0]["field"] == "aadhaar"

    # Gate 1E: Interrupted replacement leaves parent ACTIVE with no dangling successor
    monkeypatch.setattr("docuready.evidence.audit_history.compare_audit_runs", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError, match="boom"):
        store.record_replacement_run("pkt-b7", DocumentType.INCOME_CERT, "income_cert_v2.pdf", "income_cert_v3.pdf", "Retry", res2, docs2, pub2, as_of="2026-11-16")
    active_runs = [r for r in store.get_history("pkt-b7") if r["status"] == "ACTIVE"]
    assert len(active_runs) == 1
    assert active_runs[0]["superseded_by_run_id"] is None


def test_gate4_and_gate5_replacement_retains_extra_files_and_atomic_publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Gate 4: Two identical income_cert files + one residence_cert; replacing residence_cert retains income duplicate
    inc1 = _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nIncome: 80000")
    inc2 = _make_pdf(tmp_path / "income_cert_copy.pdf", "Income Certificate\nIncome: 80000")
    inc2.write_bytes(inc1.read_bytes())
    res1 = _make_pdf(tmp_path / "residence_cert.pdf", "Residence Certificate Old")
    res2 = _make_pdf(tmp_path / "residence_cert_v2.pdf", "Residence Certificate New")

    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    audit1, docs1 = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-g4")
    assert any(f.rule_id.startswith("RULE-DUP-") for f in audit1.findings)
    run_id_1 = pipeline.last_evidence_bundle["run_id"]

    audit2, _ = pipeline.replace_document_and_reaudit(docs1, str(res2), DocumentType.RESIDENCE_CERT, packet_id="pkt-g4")
    assert any(f.rule_id.startswith("RULE-DUP-") for f in audit2.findings)
    assert pipeline.last_evidence_bundle is not None
    assert pipeline.last_evidence_bundle["run_id"] != run_id_1

    # Gate 5A & 5B: Evidence-stage failure does not block primary audit, and stale evidence is cleared
    monkeypatch.setattr("docuready.pipeline.build_evidence_graph", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("graph fail")))
    audit3, _ = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-g5")
    assert audit3.packet_id == "pkt-g5"
    assert pipeline.last_duplicate_report is None
    assert pipeline.last_evidence_graph is None
    assert pipeline.last_evidence_bundle is None


def test_legacy_mode_skips_evidence_overhead(tmp_path: Path) -> None:
    _make_pdf(tmp_path / "income_cert.pdf", "Income Certificate\nIncome: 80000")
    pipeline = AuditPipeline(use_legacy_validator=True, as_of=date(2026, 11, 16))
    res, _ = pipeline.load_and_audit_packet(str(tmp_path), packet_id="pkt-legacy")
    assert not any(f.rule_id.startswith("RULE-DUP-") for f in res.findings)
    assert pipeline.last_duplicate_report is None
    assert pipeline.last_evidence_graph is None
    assert pipeline.last_evidence_bundle is None
