# Reproduction Instructions — Post-Hackathon OCR Research Refresh

**Branch:** `research/puredocbench-indicdlp-refresh`
**Base Commit:** `8a4caac54e258c2bbf7170759da154cbcad4e174`

## 1. Environment Setup

- Python `3.12.10`
- PyMuPDF `2.1` (MuPDF `1.28.6`)
- Tesseract `5.4.0.20240606`
- Tessdata directory (with `eng`, `hin`, `ori`, `osd`):
  `set TESSDATA_PREFIX=c:\Users\smara\Desktop\DOCUREADY\sidecar\dist\docuready_sidecar\tesseract\tessdata`

## 2. Dataset Acquisition

```powershell
python research/ocr_research_refresh/acquire_datasets.py
```

Verify checksums:
```powershell
# Parquet SHA-256 sums are recorded in research/ocr_research_refresh/SHA256SUMS.txt
```

## 3. Baseline & Post-Change Benchmark

```powershell
python research/ocr_research_refresh/run_baseline.py
```

## 4. Controlled Experiments (1-5)

```powershell
python research/ocr_research_refresh/run_experiments.py
```

## 5. Regression Tests

```powershell
$env:TESSDATA_PREFIX = "c:\Users\smara\Desktop\DOCUREADY\sidecar\dist\docuready_sidecar\tesseract\tessdata"
python -m pytest tests/test_region_psm_and_height_probe.py tests/test_loop15_region_aware_ocr.py tests/test_loop16_adaptive_ocr.py tests/test_loop17_adaptive_efficiency.py tests/test_loop14_multilingual_ocr.py tests/test_evidence_calibration.py tests/test_golden_baseline.py tests/test_ocr_acceptance.py -q
```
