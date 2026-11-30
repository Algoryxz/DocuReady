# Post-Hackathon Cache Regression Report

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Environment:** Python `3.12.10`, Tesseract `5.4.0.20240606`, `TESSDATA_PREFIX=sidecar/dist/docuready_sidecar/tesseract/tessdata`

---

## 1. Targeted Integration & Regression Suites

- `tests/test_ocr_cache_integration.py` (`4 passed` in `15.11s`): first-call OCR + second-call cache hit + semantic/bbox equivalence, image/DPI/lang invalidation, corrupt-entry fallback + failure non-caching, mixed-PDF + 4-thread concurrent isolation.
- `tests/test_extractor.py` + `tests/test_loop03_skew_recovery.py` + `tests/test_ocr_cache_integration.py` (`25 passed` in `46.11s`).
- Targeted OCR/cache/mixed-PDF/golden/calibration suite (`81 passed` in `69.93s`).

## 2. Full Python Test Suite (`PASS`)

- **Command:** `$env:TESSDATA_PREFIX = "c:\Users\smara\Desktop\DOCUREADY\sidecar\dist\docuready_sidecar\tesseract\tessdata"; python -m pytest tests/ -q`
- **Result:** **`1039 passed, 2 warnings in 232.95s (0:03:52)`**
- **Desktop Tests:** `NOT APPLICABLE` (no desktop code changed).
