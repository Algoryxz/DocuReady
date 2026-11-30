# Post-Hackathon Remediation Benchmark Report

**Date:** 2026-11-30
**Raw Artifacts:** `research/ocr_research_refresh/BASELINE_RESULTS.json`, `research/ocr_research_refresh/POST_REMEDIATION_RESULTS.json`, `research/ocr_research_refresh/mixed_pdf_expected_results.json`, `research/ocr_research_refresh/cache_integrity_results.json`

---

## 1. Multilingual IndicDLP OCR (`n=10` per language, NFC-normalized)

| Language | Baseline Mean CER | Post-Remediation Mean CER | Baseline Routing Match | Post-Remediation Routing Match | Status |
|---|---|---|---|---|---|
| **English** (`eng`) | 0.3225 | **0.1291** (-60.0%) | 0.80 | **1.00** | **PASS** |
| **Hindi** (`hin`) | 0.2936 | **0.0768** (-73.8%) | 0.90 | **1.00** | **PASS** |
| **Odia** (`ori`) | 0.2217 | 0.2394 (median `0.1487 -> 0.1167`) | 1.00 | **1.00** | **PROVISIONAL** (see Odia Forensics) |

*20 other IndicDLP languages (200 samples) remain `NOT RUN` (`MODEL_UNAVAILABLE`).*

## 2. Mixed-PDF Selective OCR (`8/8` Fixtures)

- Baseline `DocumentExtractor` on 2-page mixed PDF: `page2_scanned_text_recovered: False` (`FAIL`).
- Post-remediation `DocumentExtractor` across all 8 fixtures (`01_digital_3page` .. `08_blank_page`): **`8/8 PASS`**.

## 3. Separated Performance Measurements

- **Cache Lookup (`OCRResultCache.get`):** `p50 = 0.0494 ms`, `p95 = 0.1115 ms` (30 iterations).
- **End-to-End `execute_adaptive_ocr()` (`indicdlp_ocr_en_000.png`, 20 warm iterations):** `cold = 272.24 ms`, `warm_p50 = 279.12 ms`, `warm_p95 = 328.71 ms`, `peak_traced_mb = 0.12 MB`.
- **Digital-Only 3-Page PDF (`01_digital_3page.pdf`):** `87.58 ms` (0 OCR calls).
- **Mixed 3-Page PDF (`03_digital_scanned_digital.pdf`):** `2043.49 ms` (1 OCR page, 2 native pages skipped).
