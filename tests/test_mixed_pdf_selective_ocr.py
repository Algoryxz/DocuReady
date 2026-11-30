"""Tests for Page-Level Selective OCR across all 8 mixed/digital/scanned/hybrid/blank PDF cases."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from docuready.ingest.extractor import DocumentExtractor


def _make_scan(path: Path, lines: list[str]) -> Path:
    im = Image.new("RGB", (900, 320), "white")
    d = ImageDraw.Draw(im)
    arial = Path(r"C:\Windows\Fonts\arial.ttf")
    try:
        font = ImageFont.truetype(str(arial), 28) if arial.is_file() else ImageFont.load_default(size=24)
    except Exception:
        font = ImageFont.load_default()
    y = 40
    for ln in lines:
        d.text((40, y), ln, fill="black", font=font)
        y += 60
    im.save(path)
    im.close()
    return path


def test_digital_only_three_page_pdf_skips_ocr(tmp_path, monkeypatch):
    pdf = tmp_path / "digital3.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nPage 1 Header", fontsize=14)
    d.new_page(width=595, height=842).insert_text((50, 80), "Applicant Name: ROHIT VERMA\nPage 2 Body", fontsize=14)
    d.new_page(width=595, height=842).insert_text((50, 80), "Annual Income: Rs. 180000\nPage 3 Footer", fontsize=14)
    d.save(pdf); d.close()

    monkeypatch.setattr("docuready.ingest.extractor._ocr_page", lambda *a, **k: (_ for _ in ()).throw(AssertionError("OCR must not run on digital PDF")))
    res = DocumentExtractor(dpi=150).extract_document(str(pdf))
    assert res.status == "VALID"
    assert res.extraction_method == "NATIVE_VECTOR"
    assert res.page_count == 3
    assert "ROHIT VERMA" in res.raw_text


def test_mixed_digital_scanned_digital_recovers_page2_in_order(tmp_path):
    scan = _make_scan(tmp_path / "p2.png", ["ANNUAL INCOME: RS. 180000", "CERTIFICATE NO: INC-2026-99881"])
    pdf = tmp_path / "mixed_1_2_3.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: ROHIT VERMA", fontsize=14)
    d.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan))
    d.new_page(width=595, height=842).insert_text((50, 80), "Issuing Authority: District Magistrate", fontsize=14)
    d.save(pdf); d.close()

    res = DocumentExtractor(dpi=150).extract_document(str(pdf))
    assert res.status == "VALID"
    assert res.page_count == 3
    idx1 = res.raw_text.find("ROHIT VERMA")
    idx2 = res.raw_text.find("180000")
    idx3 = res.raw_text.find("District Magistrate")
    assert 0 <= idx1 < idx2 < idx3


def test_mixed_scanned_then_digital_preserves_both_pages(tmp_path):
    scan = _make_scan(tmp_path / "p1.png", ["INCOME CERTIFICATE RECORD", "APPLICANT NAME: PRIYA SHARMA", "DATE OF BIRTH: 12/04/2003", "DISTRICT: CUTTACK ODISHA"])
    pdf = tmp_path / "mixed_scan_dig.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan))
    d.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nAnnual Income: Rs. 240000", fontsize=14)
    d.save(pdf); d.close()

    res = DocumentExtractor(dpi=150).extract_document(str(pdf))
    assert res.status == "VALID"
    assert "PRIYA SHARMA" in res.raw_text
    assert "240000" in res.raw_text


def test_hybrid_single_page_separate_image_recovers_without_duplicating_native(tmp_path):
    scan = _make_scan(tmp_path / "sep.png", ["ANNUAL INCOME: RS. 180000"])
    pdf = tmp_path / "hybrid_sep.pdf"
    d = pymupdf.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: AMIT KUMAR", fontsize=14)
    pg.insert_image(pymupdf.Rect(40, 240, 550, 440), filename=str(scan))
    d.save(pdf); d.close()

    res = DocumentExtractor(dpi=150).extract_document(str(pdf))
    assert res.status == "VALID"
    assert res.raw_text.count("AMIT KUMAR") == 1
    assert "180000" in res.raw_text


def test_hybrid_overlapping_image_does_not_duplicate_native_text(tmp_path):
    scan = _make_scan(tmp_path / "ov.png", ["ANNUAL INCOME: RS. 180000"])
    pdf = tmp_path / "hybrid_ov.pdf"
    d = pymupdf.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan))
    pg.insert_text((50, 100), "INCOME CERTIFICATE\nANNUAL INCOME: RS. 180000", fontsize=14)
    d.save(pdf); d.close()

    res = DocumentExtractor(dpi=150).extract_document(str(pdf))
    assert res.status == "VALID"
    assert res.extraction_method == "NATIVE_VECTOR"
    assert res.raw_text.count("180000") == 1


def test_unreadable_and_blank_pages_abstain_safely(tmp_path):
    blank_img = tmp_path / "blank.png"
    Image.new("RGB", (600, 200), "white").save(blank_img)

    p_unreadable = tmp_path / "unreadable.pdf"
    d1 = pymupdf.open()
    d1.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(blank_img))
    d1.save(p_unreadable); d1.close()

    p_blank = tmp_path / "blank.pdf"
    d2 = pymupdf.open()
    d2.new_page(width=595, height=842)
    d2.save(p_blank); d2.close()

    ext = DocumentExtractor(dpi=150)
    assert ext.extract_document(str(p_unreadable)).status == "UNREADABLE"
    assert ext.extract_document(str(p_blank)).status == "UNREADABLE"
