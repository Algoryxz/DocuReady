# Post-Hackathon Dataset Provenance Report

**Date:** 2026-11-30
**Manifest:** `research/ocr_research_refresh/dataset_manifest.json`
**Checksums:** `research/ocr_research_refresh/SHA256SUMS.txt`
**Split Manifest:** `research/ocr_research_refresh/split_manifest.json`

---

## 1. Dataset Status Summary

| Dataset | Repo & Pinned Revision | License | Status | Scope / Blocker |
|---|---|---|---|---|
| **PureDocBench** | `zhihengli-casia/puredocbench` @ `a062ddb8ac38909b9817ac9df735572b6da454f1` | CC BY 4.0 (assets; `LICENSE` states v2, `README_FULL_DATASET_PARTS.txt` states v1.0) | **BLOCKED** (metadata + split manifest only) | Images are inside 37.6 GB `pdb_full.tar.part-000..009` (~4.09 GB/part); selective retrieval within 4 GB budget is not supported by the HF repo layout. |
| **IndicDLP OCR Eval Sample** | `onath/indicdlp-eval-set-22-sample` @ `a290507d248c6fab61fcf64bbd9f7a7f3c3384f7` | CC BY 4.0 | **PASS (Acquired)** | 230 cropped text-block samples (23 languages × 10). Fixed external evaluation set only. 1 synthetic PII-like string (`indicdlp_ocr_doi_008`: `hello@meowmeow.com`) logged. |
| **IndicDLP Layout Sample** | `onath/dlp-sample` @ `a8453c6fb8fc1284215c9d306db7cdb2434e24a5` | CC BY 4.0 | **PASS (Acquired)** | 36 configs (`en-*`, `hi-*`, `or-*`), `validation` + `test` splits = 72 pages (24 `en`, 24 `hi`, 24 `or`; 54.66 MB parquet). Layout bounding boxes only. |
| **Odia OCR Benchmark** | `Iftesha/odia-ocr-benchmark` @ `d606d39014698dfd1d1a2b609a64c17a5f469ee2` | Top-level CC BY 4.0 (unverified upstream mix) | **BLOCKED / HOLD** | Combines `OdiaGenAIOCR/odia-ocr-merged`, `darknight054/indic-mozhi-ocr`, `darknight054/indicstr12-crops`, and unattributed `newspaper`/`books`/`digital` sources without verified upstream licenses. |

---

## 2. Data Governance Guarantees

- All binary dataset payloads are stored under `research/ocr_research_refresh/data/` (gitignored in `.gitignore`).
- No ground-truth labels enter runtime OCR or routing code.
- No models were trained or tuned on external evaluation samples.
- Language models not installed locally (20 of 23 IndicDLP languages, 200 samples) were explicitly recorded as `MODEL_UNAVAILABLE` and never silently routed to English.
