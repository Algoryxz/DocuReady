"""Focused regression tests for PR #109 closeout scripts."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from docuready.domain.models import DocumentType, ExtractedDocument, ExtractedField
from docuready.pipeline import AuditPipeline
from docuready.report.redact import redact_audit_result_dict
from scripts.generate_real_ocr_provenance import build_real_provenance
from scripts.run_real_ocr_benchmark import evaluate_real_corpus
from scripts.verify_a7_evidence import (
    _REQUIRED_SCREENSHOTS,
    validate_a7_evidence,
    validate_redacted_audit_result,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PKT_CLEAN = _REPO_ROOT / "synthetic_data" / "pkt_01_clean"


def _write_valid_png(path: Path) -> None:
    img = Image.new("RGB", (128, 128), color=(240, 240, 240))
    img.save(path, format="PNG")


def _make_minimal_redacted_result() -> dict:
    return {
        "packet_id": "PKT_A7_TEST",
        "scheme_name": "Legacy Default",
        "readiness_score": 100,
        "overall_status": "NO_ISSUES_FOUND",
        "readiness": "NO_ISSUES_FOUND",
        "findings": [],
        "summary_counts": {
            "FAIL": 0,
            "WARN": 0,
            "REVIEW": 0,
            "PASS": 0,
            "MISSING": 0,
            "NOT_APPLICABLE": 0,
        },
    }


def _populate_valid_a7_dir(a7_dir: Path, payload: dict) -> None:
    a7_dir.mkdir(parents=True, exist_ok=True)
    exports_dir = a7_dir / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    for name in _REQUIRED_SCREENSHOTS:
        _write_valid_png(a7_dir / name)
    (exports_dir / "report_a7.json").write_text(json.dumps(payload), encoding="utf-8")
    (exports_dir / "report_a7.md").write_text("# DocuReady Summary\n\nValid report.\n", encoding="utf-8")


def test_verify_a7_evidence_accepts_valid_pngs_and_empty_or_real_findings(tmp_path: Path) -> None:
    # 1. Valid minimal report with empty findings
    a7_empty = tmp_path / "a7_empty"
    _populate_valid_a7_dir(a7_empty, _make_minimal_redacted_result())
    assert validate_a7_evidence(a7_empty) == []

    # 2. Real redacted AuditPipeline output
    pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    res, _ = pipeline.load_and_audit_packet(str(_PKT_CLEAN), packet_id="PKT_A7_REAL")
    redacted = redact_audit_result_dict(res.to_public_dict())
    a7_real = tmp_path / "a7_real"
    _populate_valid_a7_dir(a7_real, redacted)
    assert validate_a7_evidence(a7_real) == []


def test_verify_a7_evidence_rejects_truncated_and_corrupt_pngs(tmp_path: Path) -> None:
    a7_trunc = tmp_path / "a7_trunc"
    _populate_valid_a7_dir(a7_trunc, _make_minimal_redacted_result())
    # Create a large valid PNG (> 1024 bytes) and truncate it so signature remains
    large_png = a7_trunc / "01_launch.png"
    img = Image.effect_noise((256, 256), 50.0).convert("RGB")
    img.save(large_png, format="PNG")
    raw = large_png.read_bytes()
    assert len(raw) > 2048
    large_png.write_bytes(raw[:1200])

    errors = validate_a7_evidence(a7_trunc)
    assert any("01_launch.png" in err and "Corrupt or undecodable" in err for err in errors)

    # Corrupt non-PNG bytes
    (a7_trunc / "02_initial_audit.png").write_bytes(b"NOT_A_PNG" * 200)
    errors2 = validate_a7_evidence(a7_trunc)
    assert any("02_initial_audit.png" in err for err in errors2)


@pytest.mark.parametrize(
    "bad_payload",
    [
        True,
        "ok",
        [],
        {"error": "export failed"},
        {**_make_minimal_redacted_result(), "documents": []},
        {**_make_minimal_redacted_result(), "readiness": "READY"},
        {k: v for k, v in _make_minimal_redacted_result().items() if k != "summary_counts"},
        {
            **_make_minimal_redacted_result(),
            "findings": [{"rule_id": "R1"}],
        },
        {
            **_make_minimal_redacted_result(),
            "findings": [
                {
                    "rule_id": "R1",
                    "rule_name": "Name",
                    "status": "PASS",
                    "severity": "INFO",
                    "penalty": 0,
                    "field": "F",
                    "documents_involved": ["APPLICATION_FORM"],
                    "message": "ok",
                    "evidence": [
                        {
                            "document_type": "APPLICATION_FORM",
                            "file_name": "app.pdf",
                            "raw_snippet": "UNREDACTED PII",
                            "extracted_field": "applicant_name",
                            "extraction_method": "NATIVE_PDF",
                            "page_number": 1,
                            "bounding_box": [0, 0, 10, 10],
                            "ocr_confidence": None,
                        }
                    ],
                    "remediation": "None",
                    "statutory_reference": "Ref",
                    "reason_code": "PASS:OK",
                }
            ],
        },
    ],
)
def test_validate_redacted_audit_result_rejects_invalid_payloads(bad_payload: object) -> None:
    assert validate_redacted_audit_result(bad_payload)


def test_real_ocr_provenance_and_benchmark_runner(tmp_path: Path) -> None:
    corpus_dir = tmp_path / "real_corpus"
    corpus_dir.mkdir()
    img_path = corpus_dir / "eng_01.png"
    _write_valid_png(img_path)

    gt_path = tmp_path / "ground_truth.json"
    gt_path.write_text(
        json.dumps(
            [
                {
                    "document_id": "REAL_ENG_01",
                    "relative_path": "eng_01.png",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "Annual Income 120000",
                    "expected_fields": {"annual_income": "120000"},
                    "source": "Owner Authorized Scan Batch #1",
                    "license": "Owner Consent / Internal Eval Only",
                }
            ]
        ),
        encoding="utf-8",
    )

    prov = build_real_provenance(corpus_dir, gt_path)
    assert prov["provenance_kind"] == "EXTERNAL_REAL_CORPUS"
    assert prov["synthetic_corpus_used"] is False
    assert prov["document_count"] == 1
    assert prov["records"][0]["source"] == "Owner Authorized Scan Batch #1"
    assert prov["records"][0]["license"] == "Owner Consent / Internal Eval Only"
    assert prov["records"][0]["file_size_bytes"] == img_path.stat().st_size

    fake_extractor = SimpleNamespace(
        extract_document=lambda path, expected_type=None, ocr_langs=None: ExtractedDocument(
            doc_type=expected_type or DocumentType.INCOME_CERT,
            file_path=path,
            raw_text="Annual Income 120000",
            fields={"annual_income": ExtractedField(field_name="annual_income", raw_value="₹1,20,000", normalized_value=120000.0)},
            status="EXTRACTED",
            extraction_method="LOCAL_OCR",
        )
    )
    report = evaluate_real_corpus(corpus_dir, gt_path, extractor=fake_extractor)
    assert report["benchmark_kind"] == "EXTERNAL_REAL_CORPUS_BENCHMARK"
    assert report["synthetic_corpus_used"] is False
    assert report["thresholds_ratified"] is False
    assert report["aggregate"]["count"] == 1
    assert report["aggregate"]["mean_cer"] == 0.0
    assert report["aggregate"]["mean_field_accuracy"] == 1.0
    assert report["documents"][0]["extraction_method"] == "LOCAL_OCR"
    assert "eng" in report["per_language"]

    # Substring mismatch ("1200000" vs "120000") and missing extracted field must get 0 field_accuracy
    mismatch_extractor = SimpleNamespace(
        extract_document=lambda path, expected_type=None, ocr_langs=None: ExtractedDocument(
            doc_type=expected_type or DocumentType.INCOME_CERT,
            file_path=path,
            raw_text="Annual Income 120000",
            fields={"annual_income": ExtractedField(field_name="annual_income", raw_value="1200000", normalized_value=1200000.0)},
            status="EXTRACTED",
            extraction_method="LOCAL_OCR",
        )
    )
    mismatch_report = evaluate_real_corpus(corpus_dir, gt_path, extractor=mismatch_extractor)
    assert mismatch_report["aggregate"]["mean_field_accuracy"] == 0.0
    assert mismatch_report["aggregate"]["mean_raw_text_presence_rate"] == 1.0

    missing_field_extractor = SimpleNamespace(
        extract_document=lambda path, expected_type=None, ocr_langs=None: ExtractedDocument(
            doc_type=expected_type or DocumentType.INCOME_CERT,
            file_path=path,
            raw_text="Annual Income 120000",
            fields={},
            status="EXTRACTED",
            extraction_method="LOCAL_OCR",
        )
    )
    missing_report = evaluate_real_corpus(corpus_dir, gt_path, extractor=missing_field_extractor)
    assert missing_report["aggregate"]["mean_field_accuracy"] == 0.0
    assert missing_report["aggregate"]["mean_raw_text_presence_rate"] == 1.0

    # Empty expected_text with nonempty extracted text must preserve 1.0 CER/WER
    empty_gt = tmp_path / "empty_gt.json"
    empty_gt.write_text(
        json.dumps(
            [
                {
                    "document_id": "REAL_EMPTY_01",
                    "relative_path": "eng_01.png",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "",
                    "expected_fields": {},
                    "source": "Owner Batch",
                    "license": "Owner Consent",
                }
            ]
        ),
        encoding="utf-8",
    )
    empty_report = evaluate_real_corpus(corpus_dir, empty_gt, extractor=fake_extractor)
    assert empty_report["aggregate"]["mean_cer"] == 1.0
    assert empty_report["aggregate"]["mean_wer"] == 1.0

    # PDF input must be rasterized to PNG before calling extractor (never scored as NATIVE_VECTOR)
    import pymupdf

    pdf_path = corpus_dir / "native_layer.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Annual Income 120000")
        pdf.save(str(pdf_path))
    pdf_gt = tmp_path / "pdf_gt.json"
    pdf_gt.write_text(
        json.dumps(
            [
                {
                    "document_id": "REAL_PDF_01",
                    "relative_path": "native_layer.pdf",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "Annual Income 120000",
                    "expected_fields": {},
                    "source": "Owner Batch",
                    "license": "Owner Consent",
                }
            ]
        ),
        encoding="utf-8",
    )
    seen_paths: list[str] = []

    def _spy_extract(path, expected_type=None, ocr_langs=None):
        seen_paths.append(path)
        return ExtractedDocument(
            doc_type=expected_type or DocumentType.INCOME_CERT,
            file_path=path,
            raw_text="Annual Income 120000",
            fields={},
            status="EXTRACTED",
            extraction_method="LOCAL_OCR",
        )

    pdf_report = evaluate_real_corpus(corpus_dir, pdf_gt, extractor=SimpleNamespace(extract_document=_spy_extract))
    assert seen_paths and seen_paths[0].endswith(".png")
    assert pdf_report["documents"][0]["extraction_method"] == "LOCAL_OCR"

    # Unsupported format must fail
    bad_ext = corpus_dir / "notes.txt"
    bad_ext.write_text("hello", encoding="utf-8")
    txt_gt = tmp_path / "txt_gt.json"
    txt_gt.write_text(
        json.dumps(
            [
                {
                    "document_id": "REAL_TXT_01",
                    "relative_path": "notes.txt",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "hello",
                    "expected_fields": {},
                    "source": "Owner Batch",
                    "license": "Owner Consent",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unsupported input format"):
        evaluate_real_corpus(corpus_dir, txt_gt, extractor=fake_extractor)

    # Malformed PDF must be recorded as CORRUPTED without aborting the run
    corrupt_pdf = corpus_dir / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"%PDF-1.4\n%corrupt_garbage")
    corrupt_gt = tmp_path / "corrupt_gt.json"
    corrupt_gt.write_text(
        json.dumps(
            [
                {
                    "document_id": "REAL_CORRUPT_01",
                    "relative_path": "corrupt.pdf",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "Annual Income 120000",
                    "expected_fields": {},
                    "source": "Owner Batch",
                    "license": "Owner Consent",
                }
            ]
        ),
        encoding="utf-8",
    )
    corrupt_report = evaluate_real_corpus(corpus_dir, corrupt_gt, extractor=fake_extractor)
    assert corrupt_report["documents"][0]["status"] == "CORRUPTED"
    assert "REAL_CORRUPT_01" in corrupt_report["degraded_or_failed_documents"]

    # Multi-page PDF where page 1 is UNREADABLE and page 2 is EXTRACTED must retain UNREADABLE
    multi_pdf = corpus_dir / "multi.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Page 1")
        pdf.new_page().insert_text((72, 72), "Page 2")
        pdf.save(str(multi_pdf))
    multi_gt = tmp_path / "multi_gt.json"
    multi_gt.write_text(
        json.dumps(
            [
                {
                    "document_id": "REAL_MULTI_01",
                    "relative_path": "multi.pdf",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "Page 1\nPage 2",
                    "expected_fields": {},
                    "source": "Owner Batch",
                    "license": "Owner Consent",
                }
            ]
        ),
        encoding="utf-8",
    )
    call_idx = {"n": 0}

    def _multi_extract(path, expected_type=None, ocr_langs=None):
        call_idx["n"] += 1
        status = "UNREADABLE" if call_idx["n"] == 1 else "EXTRACTED"
        return ExtractedDocument(
            doc_type=expected_type or DocumentType.INCOME_CERT,
            file_path=path,
            raw_text=f"Page {call_idx['n']}",
            fields={},
            status=status,
            extraction_method="LOCAL_OCR",
        )

    multi_report = evaluate_real_corpus(corpus_dir, multi_gt, extractor=SimpleNamespace(extract_document=_multi_extract))
    assert multi_report["documents"][0]["status"] == "UNREADABLE"
    assert "REAL_MULTI_01" in multi_report["degraded_or_failed_documents"]

    # Missing file or path traversal must fail
    bad_gt = tmp_path / "bad_gt.json"
    bad_gt.write_text(
        json.dumps(
            [
                {
                    "document_id": "BAD_01",
                    "relative_path": "../escape.png",
                    "language": "eng",
                    "doc_type": "INCOME_CERT",
                    "expected_text": "x",
                    "expected_fields": {},
                    "source": "s",
                    "license": "l",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="escapes"):
        build_real_provenance(corpus_dir, bad_gt)
