# Post-Hackathon Remediation Regression Report

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Environment:** Python `3.12.10`, Tesseract `5.4.0.20240606`, `TESSDATA_PREFIX=sidecar/dist/docuready_sidecar/tesseract/tessdata`

---

## Targeted Regression Suite (`77 passed, 2 warnings in 42.48s` — `PASS`)

**Command:**
```powershell
$env:TESSDATA_PREFIX = "c:\Users\smara\Desktop\DOCUREADY\sidecar\dist\docuready_sidecar\tesseract\tessdata"
python -m pytest tests/test_mixed_pdf_selective_ocr.py tests/test_ocr_cache_integrity.py tests/test_region_psm_and_height_probe.py tests/test_loop15_region_aware_ocr.py tests/test_loop16_adaptive_ocr.py tests/test_loop17_adaptive_efficiency.py tests/test_loop14_multilingual_ocr.py tests/test_evidence_calibration.py tests/test_golden_baseline.py tests/test_ocr_acceptance.py -q
```

| Test File | Scope | Status |
|---|---|---|
| `tests/test_mixed_pdf_selective_ocr.py` | Page-level selective OCR (digital, mixed 1-2-3, scan-then-digital, hybrid separate/overlapping, unreadable/blank) | **PASS** |
| `tests/test_ocr_cache_integrity.py` | All 12 cache key, invalidation, corruption rejection, LRU bounding, and concurrency checks | **PASS** |
| `tests/test_region_psm_and_height_probe.py` | Height-guarded probe, PSM 6 vs 3, `ABSTAIN_UNREADABLE` | **PASS** |
| `tests/test_golden_baseline.py` | Packet 01–08 golden parity (including trailing-newline preservation) | **PASS** |
| `tests/test_evidence_calibration.py` | Confidence calibration & conservative abstention | **PASS** |
| `tests/test_loop14_multilingual_ocr.py` | Multilingual script routing & Hindi/Odia OCR | **PASS** |
| `tests/test_loop15_region_aware_ocr.py` | Region segmentation & bilingual two-column de-interleaving | **PASS** |
| `tests/test_loop16_adaptive_ocr.py` | Adaptive OCR strategy selection & unreadable abstention | **PASS** |
| `tests/test_loop17_adaptive_efficiency.py` | Profiling latency & critical field contracts | **PASS** |
| `tests/test_ocr_acceptance.py` | Tesseract discovery & error handling | **PASS** |

- **Full Repo Suite:** `NOT RUN` (targeted 77-test regression + golden parity + 8 mixed-PDF fixtures verified after final edit).
