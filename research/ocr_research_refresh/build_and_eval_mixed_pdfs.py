"""
Generates the 8 reproducible synthetic PDF fixtures for Priority A (Page-Level Selective OCR)
and evaluates DocumentExtractor against expected text, page count, provenance, and ordering.

Outputs:
- research/ocr_research_refresh/mixed_pdf_fixtures/*.pdf
- research/ocr_research_refresh/mixed_pdf_expected_results.json
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import pymupdf
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

TESSDATA_DIR = REPO_ROOT / "sidecar" / "dist" / "docuready_sidecar" / "tesseract" / "tessdata"
os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)

from docuready.ingest.extractor import DocumentExtractor  # noqa: E402

REFRESH_ROOT = Path(__file__).resolve().parent
FIXTURE_DIR = REFRESH_ROOT / "mixed_pdf_fixtures"
FIXTURE_DIR.mkdir(parents=True, exist_ok=True)


def _make_text_image(path: Path, lines: List[str], size=(900, 320)) -> Path:
    im = Image.new("RGB", size, "white")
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


def build_fixtures() -> List[Dict[str, Any]]:
    scan1 = _make_text_image(FIXTURE_DIR / "_tmp_scan1.png", ["ANNUAL INCOME: RS. 180000", "CERTIFICATE NO: INC-2026-99881"])
    scan2 = _make_text_image(FIXTURE_DIR / "_tmp_scan2.png", ["INCOME CERTIFICATE RECORD", "APPLICANT NAME: PRIYA SHARMA", "DATE OF BIRTH: 12/04/2003", "DISTRICT: CUTTACK ODISHA"])
    scan3 = _make_text_image(FIXTURE_DIR / "_tmp_scan3.png", ["ISSUING AUTHORITY: TEHSILDAR CUTTACK", "STATUS: VERIFIED"])
    unreadable_img = FIXTURE_DIR / "_tmp_unreadable.png"
    Image.new("RGB", (600, 200), "white").save(unreadable_img)

    specs: List[Dict[str, Any]] = []

    # 1. Digital-only 3-page PDF
    p1 = FIXTURE_DIR / "01_digital_3page.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nPage 1 Digital Header", fontsize=14)
    d.new_page(width=595, height=842).insert_text((50, 80), "Applicant Name: ROHIT VERMA\nPage 2 Digital Body", fontsize=14)
    d.new_page(width=595, height=842).insert_text((50, 80), "Annual Income: Rs. 180000\nPage 3 Digital Footer", fontsize=14)
    d.save(p1); d.close()
    specs.append({"id": "01_digital_3page", "path": p1, "expected_pages": 3, "expected_method": "NATIVE_VECTOR", "expected_status": "VALID", "must_contain": ["Page 1", "ROHIT VERMA", "180000"]})

    # 2. Scanned-only 3-page PDF
    p2 = FIXTURE_DIR / "02_scanned_3page.pdf"
    d = pymupdf.open()
    for img_p in (scan1, scan2, scan3):
        pg = d.new_page(width=595, height=842)
        pg.insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(img_p))
    d.save(p2); d.close()
    specs.append({"id": "02_scanned_3page", "path": p2, "expected_pages": 3, "expected_method": "LOCAL_OCR", "expected_status": "VALID", "must_contain": ["180000", "PRIYA SHARMA", "CUTTACK"]})

    # 3. Page 1 digital, Page 2 scanned, Page 3 digital
    p3 = FIXTURE_DIR / "03_digital_scanned_digital.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: ROHIT VERMA", fontsize=14)
    d.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan1))
    d.new_page(width=595, height=842).insert_text((50, 80), "Issuing Authority: District Magistrate\nPage 3 Digital End", fontsize=14)
    d.save(p3); d.close()
    specs.append({"id": "03_digital_scanned_digital", "path": p3, "expected_pages": 3, "expected_method": "LOCAL_OCR", "expected_status": "VALID", "must_contain": ["ROHIT VERMA", "180000", "District Magistrate"]})

    # 4. Page 1 scanned, Page 2 digital
    p4 = FIXTURE_DIR / "04_scanned_digital.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan2))
    d.new_page(width=595, height=842).insert_text((50, 80), "INCOME CERTIFICATE\nAnnual Income: Rs. 240000", fontsize=14)
    d.save(p4); d.close()
    specs.append({"id": "04_scanned_digital", "path": p4, "expected_pages": 2, "expected_method": "LOCAL_OCR", "expected_status": "VALID", "must_contain": ["PRIYA SHARMA", "240000"]})

    # 5. Single page with native text and separate image-only region
    p5 = FIXTURE_DIR / "05_hybrid_separate_image.pdf"
    d = pymupdf.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: AMIT KUMAR", fontsize=14)
    pg.insert_image(pymupdf.Rect(40, 240, 550, 440), filename=str(scan1))
    d.save(p5); d.close()
    specs.append({"id": "05_hybrid_separate_image", "path": p5, "expected_pages": 1, "expected_method": "LOCAL_OCR", "expected_status": "VALID", "must_contain": ["AMIT KUMAR", "180000"]})

    # 6. Single page with native text overlapping an embedded scanned image
    p6 = FIXTURE_DIR / "06_hybrid_overlapping_image.pdf"
    d = pymupdf.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(scan1))
    pg.insert_text((50, 100), "ANNUAL INCOME: RS. 180000\nCERTIFICATE NO: INC-2026-99881", fontsize=14)
    d.save(p6); d.close()
    specs.append({"id": "06_hybrid_overlapping_image", "path": p6, "expected_pages": 1, "expected_method": "NATIVE_VECTOR", "expected_status": "VALID", "must_contain": ["180000", "99881"], "max_180000_occurrences": 1})

    # 7. Page containing only unreadable image content
    p7 = FIXTURE_DIR / "07_unreadable_image.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_image(pymupdf.Rect(40, 60, 550, 260), filename=str(unreadable_img))
    d.save(p7); d.close()
    specs.append({"id": "07_unreadable_image", "path": p7, "expected_pages": 1, "expected_method": "LOCAL_OCR", "expected_status": "UNREADABLE", "must_contain": []})

    # 8. Blank page
    p8 = FIXTURE_DIR / "08_blank_page.pdf"
    d = pymupdf.open()
    d.new_page(width=595, height=842)
    d.save(p8); d.close()
    specs.append({"id": "08_blank_page", "path": p8, "expected_pages": 1, "expected_method": "LOCAL_OCR", "expected_status": "UNREADABLE", "must_contain": []})

    for tmp in (scan1, scan2, scan3, unreadable_img):
        if tmp.exists():
            tmp.unlink()
    return specs


def main() -> None:
    specs = build_fixtures()
    extractor = DocumentExtractor(dpi=150)
    results = []
    for s in specs:
        t0 = time.perf_counter()
        res = extractor.extract_document(str(s["path"]))
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        missing = [m for m in s["must_contain"] if m not in res.raw_text]
        passed = (
            res.page_count == s["expected_pages"]
            and res.extraction_method == s["expected_method"]
            and res.status == s["expected_status"]
            and not missing
        )
        if "max_180000_occurrences" in s:
            occ = res.raw_text.count("180000")
            if occ > s["max_180000_occurrences"]:
                passed = False
        results.append({
            "id": s["id"],
            "passed": passed,
            "page_count": res.page_count,
            "extraction_method": res.extraction_method,
            "status": res.status,
            "missing_tokens": missing,
            "latency_ms": dt_ms,
            "fields": list(res.fields.keys()),
        })
        print(f"  {s['id']}: passed={passed} method={res.extraction_method} status={res.status} missing={missing} ({dt_ms}ms)")

    (REFRESH_ROOT / "mixed_pdf_expected_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
