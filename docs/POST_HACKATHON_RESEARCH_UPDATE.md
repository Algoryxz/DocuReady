# Post-Hackathon Research Update

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Base Commit:** `8a4caac54e258c2bbf7170759da154cbcad4e174` (`upstream/main`)
**Protected Loop 10 Release:** `bdc403a601f88008c43c0630f5e8c71ce22c9977` (unchanged)

---

## Summary of Findings & Actions

1. **Repository Reconciliation (`PASS`):** Verified that Loop 15–47 research is already integrated into `upstream/main` (`8a4caac`). Isolated all new work on `research/puredocbench-indicdlp-refresh` without modifying `bdc403a6` or `main`.
2. **Architecture Audit (`PASS`):** Audited `src/docuready/ingest/` and `src/docuready/evidence/calibrator.py`. Identified two primary gaps:
   - `adaptive_ocr.py` sub-crops a 20% vertical strip (`0.25..0.45`) and hardcodes `psm=3` even on short/cropped regions (`h < 250` or wide aspect ratio), causing script misrouting and empty outputs.
   - `DocumentExtractor.extract_document()` (`extractor.py`) checks native text at the whole-PDF level, silently skipping OCR on scanned pages inside mixed native+scanned PDFs.
3. **Dataset Acquisition (`PASS` for IndicDLP; `BLOCKED` for PureDocBench; `HOLD` for Odia Benchmark):**
   - `onath/indicdlp-eval-set-22-sample` (`a290507d`): 230 samples acquired (English, Hindi, Odia evaluated with verified traineddata; 20 other languages recorded as `MODEL_UNAVAILABLE`).
   - `onath/dlp-sample` (`a8453c6f`): 72 `en`/`hi`/`or` validation+test pages acquired for layout IoU evaluation.
   - `zhihengli-casia/puredocbench` (`a062ddb8`): **BLOCKED** — all 4,425 images are packed inside a 37.6 GB split tar (`pdb_full.tar.part-000..009`), preventing selective retrieval within the 4 GB budget. Metadata and deterministic 100-page `split_manifest.json` created.
   - `Iftesha/odia-ocr-benchmark` (`d606d390`): **HOLD / EXCLUDED** — upstream sources lack verified redistribution licenses.
4. **Controlled Experiments & Winning Change (`FIXED AND VERIFIED`):**
   - Selected and integrated height-guarded script probing + `psm=6` for short/cropped regions in `src/docuready/ingest/adaptive_ocr.py` (`tests/test_region_psm_and_height_probe.py` + 67/67 regression tests passing).
   - Detailed results in [POST_HACKATHON_BENCHMARK_REPORT.md](file:///c:/Users/smara/Desktop/DOCUREADY/docs/POST_HACKATHON_BENCHMARK_REPORT.md) and [POST_HACKATHON_FINAL_QUALIFICATION.md](file:///c:/Users/smara/Desktop/DOCUREADY/docs/POST_HACKATHON_FINAL_QUALIFICATION.md).
