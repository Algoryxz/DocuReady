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
            fields={"annual_income": ExtractedField(field_name="annual_income", raw_value="120000", normalized_value="120000")},
            status="EXTRACTED",
        )
    )
    report = evaluate_real_corpus(corpus_dir, gt_path, extractor=fake_extractor)
    assert report["benchmark_kind"] == "EXTERNAL_REAL_CORPUS_BENCHMARK"
    assert report["synthetic_corpus_used"] is False
    assert report["thresholds_ratified"] is False
    assert report["aggregate"]["count"] == 1
    assert report["aggregate"]["mean_cer"] == 0.0
    assert report["aggregate"]["mean_field_accuracy"] == 1.0
    assert "eng" in report["per_language"]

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
