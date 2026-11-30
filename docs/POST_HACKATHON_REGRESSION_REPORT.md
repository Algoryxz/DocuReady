# Post-Hackathon Regression Report

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Environment:** Python `3.12.10`, Tesseract `5.4.0.20240606`, `TESSDATA_PREFIX=sidecar/dist/docuready_sidecar/tesseract/tessdata`

---

## 1. Targeted Regression Test Run

**Command:**
```powershell
$env:TESSDATA_PREFIX = "c:\Users\smara\Desktop\DOCUREADY\sidecar\dist\docuready_sidecar\tesseract\tessdata"
python -m pytest tests/test_region_psm_and_height_probe.py tests/test_loop15_region_aware_ocr.py tests/test_loop16_adaptive_ocr.py tests/test_loop17_adaptive_efficiency.py tests/test_loop14_multilingual_ocr.py tests/test_evidence_calibration.py tests/test_golden_baseline.py tests/test_ocr_acceptance.py -q
```

**Result:** **`67 passed, 2 warnings in 22.80s`** (`PASS`)

| Test Suite | Scope | Status |
|---|---|---|
| `tests/test_region_psm_and_height_probe.py` | Height-guarded probe, short-region PSM 6 vs full-page PSM 3, `ABSTAIN_UNREADABLE` | **PASS** (3/3) |
| `tests/test_loop15_region_aware_ocr.py` | Region segmentation, coordinate mapping, bilingual two-column de-interleaving | **PASS** |
| `tests/test_loop16_adaptive_ocr.py` | Fast-path English, Hindi/Odia routing, two-column challenge, unreadable abstention | **PASS** |
| `tests/test_loop17_adaptive_efficiency.py` | Profiling latency, critical field contracts, abstention gate | **PASS** |
| `tests/test_loop14_multilingual_ocr.py` | Script detection, Hindi/Odia OCR extraction, manifest integrity | **PASS** |
| `tests/test_evidence_calibration.py` | 9-feature logistic calibration, syntax validation, conservative abstention | **PASS** |
| `tests/test_golden_baseline.py` | Golden baseline determinism & packet field filtering | **PASS** |
| `tests/test_ocr_acceptance.py` | Tesseract discovery, blank/noisy handling, runtime error contracts | **PASS** |

---

## 2. Safety & Invariant Verification

- **Region-OCR Bilingual Two-Column Regression Caught & Reverted:** An initial edit to `region_ocr.py` forcing `--psm 6` on tall column regions broke `test_ocr_page_by_regions_bilingual_two_column` (inserting `\u200c`). `region_ocr.py` was reverted to preserve Loop 15 bilingual column behavior.
- **False READY / Abstention Invariants:** All calibration and unreadable-scan abstention tests pass (`67/67`).
