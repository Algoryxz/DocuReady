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
    assert any(
        m.kind == "PAGE_TEXT"
        and m.is_duplicate
        and m.doc_uid_a != m.doc_uid_b
        and m.page_a == 1
        and m.page_b == 1
        for m in same_type_report.matches
    )

    # Gate 2C: Stable duplicate finding IDs even when an unrelated pair is removed and positions shift
    pair1_a = _make_pdf(tmp_path / "pair1_a.pdf", "Pair One Content Alpha 999999999")
    pair1_b = _make_pdf(tmp_path / "pair1_b.pdf", "Pair One Content Alpha 999999999")
    pair1_b.write_bytes(pair1_a.read_bytes())
    d1a = ExtractedDocument(doc_type=DocumentType.MARKSHEET, file_path=str(pair1_a))
    d1b = ExtractedDocument(doc_type=DocumentType.BANK_PASSBOOK, file_path=str(pair1_b))

    p3 = _make_pdf(tmp_path / "other_a.pdf", "Residence Certificate Distinct Content Here 12345")
    p4 = _make_pdf(tmp_path / "other_b.pdf", "Residence Certificate Distinct Content Here 12345")
    p4.write_bytes(p3.read_bytes())
    dc = ExtractedDocument(doc_type=DocumentType.RESIDENCE_CERT, file_path=str(p3))
    dd = ExtractedDocument(doc_type=DocumentType.CASTE_CERT, file_path=str(p4))

    rep_both = analyze_packet_duplicates([d1a, d1b, dc, dd], enable_visual=False)
    findings_both = build_duplicate_findings(rep_both)
    second_pair_ids_before = {f.rule_id for f in findings_both if "CASTE_CERT" in f.documents_involved}
    assert second_pair_ids_before

    # Remove pair1_a so pair1's match disappears AND dc/dd shift from positions 2,3 to 1,2
    rep_after = analyze_packet_duplicates([d1b, dc, dd], enable_visual=False)
    findings_after = build_duplicate_findings(rep_after)
    assert {f.rule_id for f in findings_after} == second_pair_ids_before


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
    # Gate 4: Two identical income_cert files + one residence_cert; replacement lives outside packet_dir
    pkt_dir = tmp_path / "packet_in"
    pkt_dir.mkdir()
    repl_dir = tmp_path / "replacements"
    repl_dir.mkdir()

    inc1 = _make_pdf(pkt_dir / "income_cert.pdf", "Income Certificate\nIncome: 80000")
    inc2 = _make_pdf(pkt_dir / "income_cert_copy.pdf", "Income Certificate\nIncome: 80000")
    inc2.write_bytes(inc1.read_bytes())
    res1 = _make_pdf(pkt_dir / "residence_cert.pdf", "Residence Certificate Old")
    res2 = _make_pdf(repl_dir / "residence_cert_v2.pdf", "Residence Certificate New")

    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    audit1, docs1 = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="pkt-g4")
    income_dup_ids_1 = {
        f.rule_id for f in audit1.findings if f.rule_id.startswith("RULE-DUP-") and "INCOME_CERT" in f.documents_involved
    }
    assert income_dup_ids_1
    run_id_1 = pipeline.last_evidence_bundle["run_id"]

    audit2, _ = pipeline.replace_document_and_reaudit(docs1, str(res2), DocumentType.RESIDENCE_CERT, packet_id="pkt-g4")
    income_dup_ids_2 = {
        f.rule_id for f in audit2.findings if f.rule_id.startswith("RULE-DUP-") and "INCOME_CERT" in f.documents_involved
    }
    assert income_dup_ids_1 == income_dup_ids_2
    assert pipeline.last_evidence_bundle is not None
    assert pipeline.last_evidence_bundle["run_id"] != run_id_1

    # Gate 5A & 5B: Evidence-stage failure does not mutate primary audit findings, and stale evidence is cleared
    monkeypatch.setattr("docuready.pipeline.build_evidence_graph", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("graph fail")))
    audit3, _ = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="pkt-g5")
    assert audit3.packet_id == "pkt-g5"
    assert not any(f.rule_id.startswith("RULE-DUP-") for f in audit3.findings)
    assert pipeline.last_duplicate_report is None
    assert pipeline.last_evidence_graph is None
    assert pipeline.last_evidence_bundle is None


def test_legacy_mode_skips_evidence_overhead_and_preserves_packet_id(tmp_path: Path) -> None:
    pkt_dir = tmp_path / "legacy_pkt_dir"
    pkt_dir.mkdir()
    _make_pdf(pkt_dir / "income_cert.pdf", "Income Certificate\nIncome: 80000")
    pipeline = AuditPipeline(use_legacy_validator=True, as_of=date(2026, 11, 16))
    res, _ = pipeline.load_and_audit_packet(str(pkt_dir))
    assert res.packet_id == "legacy_pkt_dir"
    assert not any(f.rule_id.startswith("RULE-DUP-") for f in res.findings)
    assert pipeline.last_duplicate_report is None
    assert pipeline.last_evidence_graph is None
    assert pipeline.last_evidence_bundle is None
    assert pipeline._last_ingested_docs == {}


def test_second_pass_hardening_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Graph sanitizes arbitrary run_id and drops DUPLICATES edges to absent document nodes
    pkt_dir = tmp_path / "pkt"
    pkt_dir.mkdir()
    p1 = _make_pdf(pkt_dir / "income_cert.pdf", "Income Certificate\nIncome: 80000")
    p2 = _make_pdf(pkt_dir / "income_cert_2.pdf", "Income Certificate\nIncome: 80000")
    p2.write_bytes(p1.read_bytes())

    d1 = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(p1))
    d2 = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path=str(p2))
    dup_rep = analyze_packet_duplicates([d1, d2], enable_visual=False)
    pipeline = AuditPipeline(as_of=date(2026, 11, 16))
    res, _ = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="pkt-12345678")
    graph_missing = build_evidence_graph(
        res,
        {DocumentType.INCOME_CERT: d1},
        duplicate_report=dup_rep,
        run_id="Ramesh_Kumar_Private_Run",
        ingested_docs=[d1],  # d2 omitted intentionally
    )
    serialized = json.dumps(graph_missing.to_dict())
    assert "Ramesh_Kumar" not in serialized
    assert not any(e.edge_type == EdgeType.DUPLICATES for e in graph_missing.edges)

    # 2. Reconcile caller-added slot + promote already-ingested extra upload on replacement
    res_init, docs_init = pipeline.load_and_audit_packet(str(pkt_dir), packet_id="pkt-reconcile")
    extra_caste = _make_pdf(tmp_path / "caste_extra.pdf", "Caste Certificate\nApplicant: Test")
    docs_init[DocumentType.CASTE_CERT] = ExtractedDocument(
        doc_type=DocumentType.CASTE_CERT,
        file_path=str(extra_caste),
        raw_text="Caste Certificate\nApplicant: Different Person\nCaste: General\nCertificate No: 999999",
    )
    # Replace INCOME_CERT using p2 (which was already ingested as extra upload in pkt_dir)
    res_rep, docs_rep = pipeline.replace_document_and_reaudit(docs_init, str(p2), DocumentType.INCOME_CERT, packet_id="pkt-reconcile")
    assert not any(f.rule_id.startswith("RULE-DUP-") for f in res_rep.findings)
    assert any(d.doc_type == DocumentType.CASTE_CERT for d in docs_rep._ingested_docs)

    # 3. Bare basename (Streamlit sanitized path) must not resolve an unrelated file in CWD
    monkeypatch.chdir(pkt_dir)
    stale_doc = ExtractedDocument(doc_type=DocumentType.INCOME_CERT, file_path="income_cert.pdf", raw_text="Stale income text")
    other_doc = ExtractedDocument(doc_type=DocumentType.CASTE_CERT, file_path=str(extra_caste), raw_text="Different caste text")
    bare_rep = analyze_packet_duplicates([stale_doc, other_doc], enable_visual=False)
    assert "income_cert.pdf" not in bare_rep.binary_tokens
    assert "caste_extra.pdf" in bare_rep.binary_tokens

    # 4. AuditHistoryStore rejects missing parent or missing slot and isolates doc mutations
    store = AuditHistoryStore()
    with pytest.raises(ValueError, match="no initial audit run"):
        store.record_replacement_run("missing-pkt", DocumentType.INCOME_CERT, "a.pdf", "b.pdf", "r", res, docs_rep, {"findings": []}, "2026-11-16")
    doc_map = {DocumentType.INCOME_CERT: d1}
    store.record_initial_run("pkt-iso", res, doc_map, {"findings": []}, "2026-11-16")
    d1.raw_text = "MUTATED_BY_CALLER"
    assert store.get_latest_docs("pkt-iso")[DocumentType.INCOME_CERT].raw_text != "MUTATED_BY_CALLER"
    with pytest.raises(ValueError, match="missing from new_docs"):
        store.record_replacement_run("pkt-iso", DocumentType.RESIDENCE_CERT, "a.pdf", "b.pdf", "r", res, doc_map, {"findings": []}, "2026-11-16")

    # 5. Cache clear resets retained state
    pipeline.clear_packet_cache()
    assert pipeline._last_ingested_docs == {}
    assert pipeline.last_evidence_bundle is None
