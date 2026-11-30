# Post-Hackathon OCR Cache Integration

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Starting SHA:** `08836298eaaf9845438cab63c93c389fb3f88bd5`

---

## 1. Integrated Execution Paths

1. **`DocumentExtractor` & `_ocr_page()` (`src/docuready/ingest/extractor.py`):**
   - Added `enable_ocr_cache: bool = True`, `ocr_cache: Optional[OCRResultCache] = None`, and `cache_namespace: str = "default"` to `DocumentExtractor.__init__()`.
   - `_ocr_page()` keys the rendered page image on `image_sha256`, `lang`, `psm=3`, `dpi=effective_dpi`, `preprocessing="auto_deskew_osd"`, `tesseract_version` (cached by binary path + mtime), `traineddata_hashes` (cached by file path + mtime + size), and `namespace`.
   - Cache hits preserve `rotation_applied`, `skew_angle`, `orig_size`, and `rot_size` metadata so `PageOCRData` reconstructs identical lines and bounding boxes.
   - Hybrid single-page non-overlapping image region OCR (`psm=6`, `preprocessing="hybrid_region"`, `crop_geometry`) is also cached.
   - Failures (`ocr_error is not None` or zero valid tokens) are **never** cached.
   - When `pytesseract.image_to_data` is monkeypatched without an explicit `ocr_cache`, the global cache is bypassed so mock-based unit tests remain isolated.
2. **`execute_adaptive_ocr()` (`src/docuready/ingest/adaptive_ocr.py`):**
   - Added `enable_cache: bool = True`, `ocr_cache: Optional[OCRResultCache] = None`, and `cache_namespace: str = "default"`.
   - `_run_image_to_data()` checks and populates `OCRResultCache` (`preprocessing="adaptive_ocr"`) when `pytesseract.image_to_data` is unmocked.
3. **`OCRResultCache` (`src/docuready/ingest/ocr_cache.py`):**
   - Added `get_cached_tesseract_version()` and mtime/size-cached `_resolve_traineddata_hashes()` so cache key construction avoids spawning `tesseract --version` or re-hashing `.traineddata` files on every lookup.
