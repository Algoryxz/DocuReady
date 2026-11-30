# Post-Hackathon Mixed-PDF Selective OCR

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Module Modified:** `src/docuready/ingest/extractor.py`

---

## 1. Root Cause Fixed

Previously, `DocumentExtractor.extract_document()` concatenated `p.get_text()` across all pages and applied a document-wide threshold (`len(native_text.strip()) >= 30`), causing scanned pages inside mixed PDFs to be silently skipped (`NATIVE_VECTOR` only).

## 2. Page-Level Selective OCR Implementation

- **Case A (Digital-only PDF):** Pages with `>= 30` native chars and no non-overlapping images preserve native text with zero OCR invocations (`NATIVE_VECTOR`).
- **Case B (Scanned-only PDF):** Pages without sufficient native text run `_ocr_page()` with exact 1-based page provenance (`LOCAL_OCR`).
- **Case C (Mixed native + scanned pages):** Native pages preserve vector text without OCR; scanned pages run `_ocr_page()`. Page texts are merged in exact document order (`0..page_count-1`), and fields are merged with native vector provenance taking precedence over OCR.
- **Case D (Hybrid single page):** Using `page.get_images(full=False)`, `page.get_image_rects(xref)`, and text-only blocks (`page.get_text("blocks")` filtered to `block_type == 0`):
  - Separate non-overlapping image regions (`overlap < 5%`) are cropped and OCR'd (`--psm 6`), with bounding boxes translated to page coordinates and duplicate native lines filtered out.
  - Overlapping native text + embedded image regions (`overlap >= 5%`) preserve native text without duplication.
- **PyMuPDF `Page.get_textpage_ocr(full=False)` Evaluation:** Verified supported in PyMuPDF `2.1` (MuPDF `1.28.6`), but requires `TESSDATA_PREFIX` / explicit `tessdata` and bypasses DocuReady's `deskew.py`, `tesseract_discovery.py`, and `PageOCRData` calibration pipeline. Page-level selective OCR in `extractor.py` preserves full backend and calibration compatibility.

## 3. Fixture Verification (`8/8 PASS`)

Raw results: `research/ocr_research_refresh/mixed_pdf_expected_results.json`

| Fixture | Pages | Method | Status | Missing Tokens |
|---|---|---|---|---|
| `01_digital_3page` | 3 | `NATIVE_VECTOR` | `VALID` | `[]` |
| `02_scanned_3page` | 3 | `LOCAL_OCR` | `VALID` | `[]` |
| `03_digital_scanned_digital` | 3 | `LOCAL_OCR` | `VALID` | `[]` |
| `04_scanned_digital` | 2 | `LOCAL_OCR` | `VALID` | `[]` |
| `05_hybrid_separate_image` | 1 | `LOCAL_OCR` | `VALID` | `[]` |
| `06_hybrid_overlapping_image` | 1 | `NATIVE_VECTOR` | `VALID` | `[]` (no duplication) |
| `07_unreadable_image` | 1 | `LOCAL_OCR` | `UNREADABLE` | `[]` |
| `08_blank_page` | 1 | `LOCAL_OCR` | `UNREADABLE` | `[]` |
