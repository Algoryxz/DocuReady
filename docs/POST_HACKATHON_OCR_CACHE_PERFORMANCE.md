# Post-Hackathon OCR Cache Performance Report

**Date:** 2026-11-30
**Raw Benchmark Artifact:** `research/ocr_research_refresh/cache_e2e_benchmark.json`
**Environment:** Python `3.12.10`, Tesseract `5.4.0.20240606`, PyMuPDF `2.1`

---

## 1. End-to-End Document Processing (`DocumentExtractor.extract_document()`)

| Document Fixture | Output Equiv. | Uncached p50 (ms) | Cached Cold (ms) | Cached Warm p50 (ms, n=20) | Cached Warm p95 (ms, n=20) | Warm Speedup | OCR Calls (Uncached 5x -> Cached Warm 20x) | Peak Traced Mem |
|---|---|---|---|---|---|---|---|---|
| **Digital 3-Page** (`01_digital_3page.pdf`) | `True` | 9.73 | 16.92 | 18.80 | 49.58 | 0.52x (cache bypassed) | 0 -> 0 | 0.05 MB |
| **Scanned 3-Page** (`02_scanned_3page.pdf`) | `True` | 4193.05 | 5289.28 | **233.94** | **327.66** | **17.92x** | 15 -> 0 (60 hits) | 12.54 MB |
| **Mixed 3-Page** (`03_digital_scanned_digital.pdf`) | `True` | 1256.33 | 1476.49 | **72.59** | **126.92** | **17.31x** | 5 -> 0 (20 hits) | 12.52 MB |

- **Modified Document Invalidation (`04_scanned_digital.pdf`):** When run after `03_digital_scanned_digital.pdf`, `modified_doc_ocr_calls = 1` (`1653.36 ms`), confirming changed image content triggers live OCR.

## 2. `execute_adaptive_ocr()` (`indicdlp_ocr_en_000.png`, n=20 warm)

- **Uncached p50:** `145.84 ms`
- **Cached Cold:** `158.65 ms`
- **Cached Warm p50 / p95:** `114.24 ms` / `180.07 ms` (`40` cache hits, `2` misses; remaining ~114 ms is `profile_document()`).
