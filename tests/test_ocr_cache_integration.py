"""Integration tests proving OCRResultCache works end-to-end inside DocumentExtractor and execute_adaptive_ocr."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image, ImageDraw, ImageFont

from docuready.ingest.extractor import DocumentExtractor
from docuready.ingest.ocr_cache import OCRResultCache


def _make_scanned_pdf(pdf_path: Path, lines: list[str]) -> Path:
    im = Image.new("RGB", (900, 340), "white")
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
    img_p = pdf_path.with_suffix(".png")
    im.save(img_p)
    im.close()

    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pymupdf.Rect(40, 60, 550, 280), filename=str(img_p))
    doc.save(pdf_path)
    doc.close()
    img_p.unlink(missing_ok=True)
    return pdf_path


def test_extractor_first_call_runs_ocr_second_hits_cache_and_matches_uncached(tmp_path, monkeypatch):
    pdf = _make_scanned_pdf(
        tmp_path / "scanned.pdf",
        ["INCOME CERTIFICATE", "Applicant Name: ROHIT VERMA", "Annual Income: Rs. 180000", "Certificate No: INC-2026-1001"],
    )

    # Reference uncached run
    uncached_ext = DocumentExtractor(dpi=150, enable_ocr_cache=False)
    ref_doc = uncached_ext.extract_document(str(pdf))

    # Spy on pytesseract.image_to_data
    calls = {"count": 0}
    orig_fn = pytesseract.image_to_data

    def spy_image_to_data(*args, **kwargs):
        calls["count"] += 1
        return orig_fn(*args, **kwargs)

    monkeypatch.setattr(pytesseract, "image_to_data", spy_image_to_data)

    cache = OCRResultCache(max_entries=16)
    cached_ext = DocumentExtractor(dpi=150, enable_ocr_cache=True, ocr_cache=cache, cache_namespace="t1")

    doc1 = cached_ext.extract_document(str(pdf))
    calls_after_first = calls["count"]
    assert calls_after_first >= 1
    assert cache.stats()["misses"] >= 1

    doc2 = cached_ext.extract_document(str(pdf))
    assert calls["count"] == calls_after_first  # Zero new OCR calls on 2nd run
    assert cache.stats()["hits"] >= 1

    # Semantic & provenance equivalence
    assert doc1.status == ref_doc.status == doc2.status
    assert doc1.raw_text == ref_doc.raw_text == doc2.raw_text
    assert set(doc1.fields.keys()) == set(ref_doc.fields.keys()) == set(doc2.fields.keys())
    for k in doc1.fields:
        assert doc1.fields[k].normalized_value == doc2.fields[k].normalized_value
        assert doc1.fields[k].provenance.bounding_box == doc2.fields[k].provenance.bounding_box


def test_extractor_cache_invalidates_on_image_lang_and_dpi_changes(tmp_path, monkeypatch):
    pdf1 = _make_scanned_pdf(tmp_path / "p1.pdf", ["INCOME CERTIFICATE", "Applicant Name: ROHIT VERMA", "Annual Income: Rs. 180000", "Ref: INC-1"])
    pdf2 = _make_scanned_pdf(tmp_path / "p2.pdf", ["INCOME CERTIFICATE", "Applicant Name: PRIYA SHARMA", "Annual Income: Rs. 240000", "Ref: INC-2"])

    calls = {"count": 0}
    orig_fn = pytesseract.image_to_data

    def spy(*args, **kwargs):
        calls["count"] += 1
        return orig_fn(*args, **kwargs)

    monkeypatch.setattr(pytesseract, "image_to_data", spy)

    cache = OCRResultCache(max_entries=32)
    ext150 = DocumentExtractor(dpi=150, ocr_cache=cache, cache_namespace="ns")
    ext200 = DocumentExtractor(dpi=200, ocr_cache=cache, cache_namespace="ns")

    ext150.extract_document(str(pdf1))
    c1 = calls["count"]

    # Changed image -> must re-run OCR
    ext150.extract_document(str(pdf2))
    c2 = calls["count"]
    assert c2 > c1

    # Changed DPI -> must re-run OCR
    ext200.extract_document(str(pdf1))
    c3 = calls["count"]
    assert c3 > c2

    # Changed language -> must re-run OCR
    ext150.extract_document(str(pdf1), ocr_langs="eng+hin")
    c4 = calls["count"]
    assert c4 > c3


def test_corrupt_cache_entry_falls_back_to_live_ocr_and_failures_not_cached(tmp_path):
    pdf = _make_scanned_pdf(tmp_path / "corrupt_test.pdf", ["INCOME CERTIFICATE", "Applicant Name: AMIT KUMAR", "Annual Income: Rs. 150000", "Ref: INC-3"])
    cache = OCRResultCache(max_entries=16)
    ext = DocumentExtractor(dpi=150, ocr_cache=cache, cache_namespace="corrupt")

    doc1 = ext.extract_document(str(pdf))
    assert doc1.status == "VALID"
    assert cache.stats()["entries"] == 1

    # Corrupt the stored entry
    key = next(iter(cache._store.keys()))
    cache._store[key] = {"text": ["bad"], "conf": [], "left": [], "top": [], "width": [], "height": []}

    doc2 = ext.extract_document(str(pdf))
    assert doc2.status == "VALID"
    assert doc2.raw_text == doc1.raw_text

    # Blank/unreadable PDF must NOT be cached
    blank_pdf = tmp_path / "blank.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842)
    d.save(blank_pdf)
    d.close()
    entries_before = cache.stats()["entries"]
    res_blank = ext.extract_document(str(blank_pdf))
    assert res_blank.status == "UNREADABLE"
    assert cache.stats()["entries"] == entries_before


def test_mixed_pdf_and_concurrent_isolation_with_cache(tmp_path):
    pdf_mix = tmp_path / "mixed.pdf"
    scan_img = tmp_path / "scan_m.png"
    im = Image.new("RGB", (900, 320), "white")
    d = ImageDraw.Draw(im)
    arial = Path(r"C:\Windows\Fonts\arial.ttf")
    font = ImageFont.truetype(str(arial), 28) if arial.is_file() else ImageFont.load_default()
    for idx, ln in enumerate(["INCOME CERTIFICATE", "Annual Income: Rs. 180000", "Certificate No: INC-2026-99881", "Status: Verified"]):
        d.text((40, 40 + idx * 60), ln, fill="black", font=font)
    im.save(scan_img); im.close()

    doc = pymupdf.open()
    doc.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: ROHIT VERMA", fontsize=14)
    doc.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan_img))
    doc.save(pdf_mix); doc.close()

    cache = OCRResultCache(max_entries=16)

    def run_worker(ns: str) -> str:
        ext = DocumentExtractor(dpi=150, ocr_cache=cache, cache_namespace=ns)
        res = ext.extract_document(str(pdf_mix))
        assert res.status == "VALID"
        assert "ROHIT VERMA" in res.raw_text
        assert "180000" in res.raw_text
        return res.raw_text

    with ThreadPoolExecutor(max_workers=4) as ex:
        outs = list(ex.map(run_worker, ["u1", "u2", "u1", "u2"]))
    assert len(set(outs)) == 1
