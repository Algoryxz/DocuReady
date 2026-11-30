# Post-Hackathon Benchmark Report

**Date:** 2026-11-30
**Baseline Source SHA:** `8a4caac54e258c2bbf7170759da154cbcad4e174`
**Environment:** Python `3.12.10`, PyMuPDF `2.1` (MuPDF `1.28.6`), Tesseract `5.4.0.20240606`, `TESSDATA_PREFIX=sidecar/dist/docuready_sidecar/tesseract/tessdata` (`eng`, `hin`, `ori`, `osd`)
**Raw Artifacts:** `research/ocr_research_refresh/BASELINE_RESULTS.json`, `research/ocr_research_refresh/failure_records.json`

---

## 1. IndicDLP OCR Evaluation Baseline (External Eval Set)

Normalized with Unicode **NFC** and collapsed whitespace (`reference_scorer.py`).

| Language | Model | Sample Count | Mean CER | Median CER | Mean WER | Routing Match Rate | Abstains | Mean Latency (ms) |
|---|---|---|---|---|---|---|---|---|
| **English** | `eng` | 10 | 0.3225 | 0.1310 | 0.5617 | 0.80 | 0 | 787.32 |
| **Hindi** | `hin` | 10 | 0.2936 | 0.0462 | 0.4182 | 0.90 | 0 | 1354.04 |
| **Odia** | `ori` | 10 | 0.2217 | 0.1487 | 0.4192 | 1.00 | 0 | 1040.00 |
| **20 Other Languages** | N/A | 200 (20 × 10) | NOT RUN | NOT RUN | NOT RUN | N/A | N/A | `MODEL_UNAVAILABLE` |

*Note: Small sample size (`n=10` per language) is explicitly reported; broad multilingual generalization is not claimed from 10 samples/language.*

---

## 2. IndicDLP Layout Baseline (`onath/dlp-sample`, `en`/`hi`/`or` Validation+Test, `n=72` pages)

Evaluated `segment_page_into_regions()` (`region_ocr.py`) against 42-class object bounding boxes:

- **Mean Best IoU:** `0.1242` (`en`: `0.1195`, `hi`: `0.1155`, `or`: `0.1377`)
- **Region Recall @ IoU 0.5:** `0.0749`
- **Region Precision @ IoU 0.5:** `0.2859`

---

## 3. Mixed Native + Scanned PDF Selective OCR Check

Tested `DocumentExtractor.extract_document()` on a 2-page PDF (Page 1: native vector text; Page 2: rasterized scanned image):

- **Extraction Method:** `NATIVE_VECTOR`
- **Page 1 Native Preserved:** `True`
- **Page 2 Scanned Text Recovered:** `False` (**FAIL** — whole-PDF native text check skipped OCR on Page 2)

---

## 4. PureDocBench Baseline

- **Status:** `NOT RUN` (`BLOCKED_ON_37GB_ARCHIVE_PACKAGING`). Deterministic 100-page stratified split (60 DEV / 20 VAL / 20 SEALED CHALLENGE) saved in `research/ocr_research_refresh/split_manifest.json`.
