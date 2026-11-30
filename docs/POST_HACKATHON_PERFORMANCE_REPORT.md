# Post-Hackathon Performance Report

**Date:** 2026-11-30
**Baseline SHA:** `8a4caac54e258c2bbf7170759da154cbcad4e174`
**Modified Branch:** `research/puredocbench-indicdlp-refresh`

---

## 1. End-to-End `execute_adaptive_ocr()` Latency (`indicdlp_ocr_en_000.png`, 20 warm iterations)

| Metric | Baseline (`8a4caac`) | Post-Change (`adaptive_ocr.py`) | Delta |
|---|---|---|---|
| Cold Latency (ms) | 222.00 | 179.29 | -19.2% |
| Warm p50 Latency (ms) | 227.66 | 135.52 | -40.5% |
| Warm p95 Latency (ms) | 261.47 | 181.56 | -30.6% |
| Peak Traced Memory (MB) | 0.10 | 0.12 | +0.02 MB |
| Cold OCR Invocations | 2 | 2 | 0 |

---

## 2. Per-Language Mean Latency on IndicDLP OCR (`n=10` per language)

| Language | Baseline Mean (ms) | Post-Change Mean (ms) | Delta |
|---|---|---|---|
| English (`eng`) | 787.32 | 313.06 | -60.2% |
| Hindi (`hin`) | 1354.04 | 618.70 | -54.3% |
| Odia (`ori`) | 1040.00 | 1240.17 | +19.2% |

---

## 3. Experiment 5 Prototype: SHA-256 OCR Result Cache (25 warm iterations)

- **Cold Latency:** `15.50 ms`
- **Warm p50 / p95:** `0.17 ms` / `0.20 ms` (`cache_hit_rate = 1.0`)
- **Invalidation:** Verified miss on `lang` change and `psm` change.
- **Status:** Prototyped in `run_experiments.py`; queued as next engineering priority without sacrificing cache correctness.
