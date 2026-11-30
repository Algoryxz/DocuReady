# Post-Hackathon Controlled Experiment Analysis

**Date:** 2026-11-30
**Raw Results:** `research/ocr_research_refresh/experiment_results.json`

---

## 1. Experiment 1 — Region-Specific Tesseract PSM (`n=30`, fixed ground-truth language)

| Mode | Overall Mean CER | Overall Mean WER | Empty Outputs | English CER | Hindi CER | Odia CER | Status |
|---|---|---|---|---|---|---|---|
| `PSM 3` (baseline) | 0.2024 | 0.4471 | 2 | 0.2430 | 0.2436 | 0.1206 | Baseline |
| `PSM 4` | 0.1559 | 0.4244 | 1 | 0.1382 | 0.2102 | 0.1193 | Improved |
| **`PSM 6`** | **0.1518** | **0.4094** | **0** | **0.1291** | **0.2102** | **0.1163** | **PASS (Best)** |
| `PSM 7` | 0.6683 | 0.8075 | 12 | 0.4113 | 0.6805 | 0.9130 | FAIL (brittle on multi-line/padded crops) |
| `PSM 8` | 0.6552 | 0.7942 | 2 | 0.4298 | 0.6445 | 0.8913 | FAIL |
| `ADAPTIVE_GEOM` (7/8/6) | 0.4380 | 0.6011 | 8 | 0.4113 | 0.3589 | 0.5438 | FAIL |

**Conclusion:** `PSM 6` (uniform block of text) reduced overall CER by **25.0% relative** (`0.2024 -> 0.1518`), eliminated all empty-page failures (`2 -> 0`), and reduced latency across all three languages.

---

## 2. Experiment 2 — Selective OCR & Native-Text Preservation

| Approach | Native Text Preserved | Scanned Page Recovered | OCR Pages Invoked | Status |
|---|---|---|---|---|
| Baseline `DocumentExtractor` | `True` | **`False`** | 0 | **FAIL** |
| `PyMuPDF Page.get_textpage_ocr(full=False)` | `True` | `True` | N/A (MuPDF internal) | **PASS (Supported in PyMuPDF 2.1)** |
| Per-page selective OCR | `True` | `True` | 1 (1 native skipped) | **PASS** |

---

## 3. Experiment 3 — Adaptive Preprocessing (`n=30`, fixed language, `PSM 3`)

| Variant | Overall Mean CER | English CER | Hindi CER | Odia CER | Status |
|---|---|---|---|---|---|
| `original` | 0.2024 | 0.2430 | 0.2436 | 0.1206 | Baseline |
| `grayscale` | 0.2024 | 0.2430 | 0.2436 | 0.1206 | No change |
| `upscale_small_2x` | 0.2024 | 0.2430 | 0.2436 | 0.1206 | No change |
| `otsu` | 0.2025 | 0.2307 | 0.2429 | 0.1338 | **NOT QUALIFIED** (regresses Odia) |
| `deskew` | 0.2024 | 0.2430 | 0.2436 | 0.1206 | No change (no skewed crops) |

---

## 4. Experiment 4 — Region-Level Language Routing (`n=30`)

| Probe Strategy | Routing Match Rate | Wrong Monolingual Rate | Overall Mean CER | Status |
|---|---|---|---|---|
| Current `profile_document()` (0.25..0.45 slice) | 0.8667 | 0.10 | 0.2793 | Baseline |
| **Height-guarded probe (`h < 250` or `w/h > 3.5` -> full region)** | **0.9000** | 0.10 | **0.2427** | **PASS** (-13.1% relative CER) |

---

## 5. Experiment 5 — OCR Result Cache & Throughput

- Cold latency: `15.5 ms` -> Warm p50: `0.17 ms`, Warm p95: `0.20 ms` (25 iterations, `cache_hit_rate = 1.0`, `peak_traced_mb = 0.162`).
- Cache invalidation verified: changing `lang` or `psm` triggered cache misses (`invalidation_lang_miss = True`, `invalidation_psm_miss = True`).
