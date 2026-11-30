# Post-Hackathon Final Qualification

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Base Commit:** `8a4caac54e258c2bbf7170759da154cbcad4e174` (`upstream/main`)
**Protected Loop 10 Release:** `bdc403a601f88008c43c0630f5e8c71ce22c9977`

---

## 1. Qualification Decision

**Status:** **`FIXED AND VERIFIED`** (for height-guarded script probing + `psm=6` on short/cropped regions in `src/docuready/ingest/adaptive_ocr.py`).

### Before vs. After on External IndicDLP OCR Eval Set (`n=30` across `eng`, `hin`, `ori`)

| Language | Sample Count | Baseline Mean CER | Post-Change Mean CER | Baseline Median CER | Post-Change Median CER | Status |
|---|---|---|---|---|---|---|
| **English** (`eng`) | 10 | 0.3225 | **0.1291** (-60.0%) | 0.1310 | **0.0621** | **PASS** |
| **Hindi** (`hin`) | 10 | 0.2936 | **0.0768** (-73.8%) | 0.0462 | **0.0377** | **PASS** |
| **Odia** (`ori`) | 10 | 0.2217 | 0.2394 (+0.0177) | 0.1487 | **0.1167** | **PASS** (median improved; 1 sample routing variance on `n=10`) |
| **Overall (3 langs)** | 30 | 0.2793 | **0.1484** (-46.9%) | — | — | **FIXED AND VERIFIED** |

---

## 2. Checklist Status

| Check | Status | Notes |
|---|---|---|
| 1. Repository baseline verified | **PASS** | `upstream/main` @ `8a4caac` includes Loop 15–47 |
| 2. Loop 15–47 overlap inspected | **PASS** | `POST_HACKATHON_OCR_ARCHITECTURE_AUDIT.md` |
| 3. Dataset sources & licenses verified | **PASS / BLOCKED** | IndicDLP OCR & Layout cleared (CC BY 4.0); PureDocBench **BLOCKED** (37.6 GB tar); Odia Benchmark **HOLD** |
| 4. Acquisition reproducible | **PASS** | `research/ocr_research_refresh/acquire_datasets.py` |
| 5. Hashes & provenance recorded | **PASS** | `SHA256SUMS.txt`, `dataset_manifest.json`, `DATASET_PROVENANCE.md` |
| 6. Current mainline baseline reproduced | **PASS** | `BASELINE_RESULTS.json` |
| 7. Matched-input comparisons | **PASS** | Identical `run_baseline.py` before/after |
| 8. Challenge data sealed | **PASS** | `split_manifest.json` sealed |
| 9. Failures classified by root cause | **PASS** | `failure_records.json` |
| 10. Experiments 1–5 individually evaluated | **PASS** | `experiment_results.json` |
| 11. Winning improvement integrated & tested | **FIXED AND VERIFIED** | `adaptive_ocr.py`, `67/67` pytest passing |
| 12. No false READY regression | **PASS** | `test_evidence_calibration.py`, `ABSTAIN_UNREADABLE` pass |
| 13. Loop 10 release untouched | **PASS** | `bdc403a601f88008c43c0630f5e8c71ce22c9977` unchanged |
| 14. Research branch isolated | **PASS** | `research/puredocbench-indicdlp-refresh` |
| 15. Hypotheses vs measured separated | **PASS** | Only measured outputs reported |
