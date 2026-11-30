# Dataset Provenance & Governance Record

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`
**Base Commit:** `8a4caac54e258c2bbf7170759da154cbcad4e174`

---

## 1. Dataset Inventory & Status

| Dataset | HF Repo | Pinned Revision | License | Status | Notes |
|---|---|---|---|---|---|
| **PureDocBench** | `zhihengli-casia/puredocbench` | `a062ddb8ac38909b9817ac9df735572b6da454f1` | CC BY 4.0 (assets; `LICENSE` says v2, `README_FULL_DATASET_PARTS.txt` says v1.0) | **BLOCKED** (metadata + split manifest acquired) | All 4,425 images are packed in `pdb_full.tar.part-000..009` (37.6 GB total, ~4.09 GB/part); selective per-page/per-track image retrieval is unsupported within the 4 GB budget. |
| **IndicDLP OCR Eval Sample** | `onath/indicdlp-eval-set-22-sample` | `a290507d248c6fab61fcf64bbd9f7a7f3c3384f7` | CC BY 4.0 | **ACQUIRED** | 230 cropped text-block samples across 23 Indian languages (10 per language). Fixed external evaluation set; never used for training or parameter tuning. |
| **IndicDLP Layout Sample** | `onath/dlp-sample` | `a8453c6fb8fc1284215c9d306db7cdb2434e24a5` | CC BY 4.0 | **ACQUIRED (Filtered)** | Selected `en-*`, `hi-*`, `or-*` configurations (36 configs × `validation` + `test` splits = 72 pages: 24 `en`, 24 `hi`, 24 `or`; 54.66 MB parquet). Layout bounding boxes only. |
| **Odia OCR Benchmark** | `Iftesha/odia-ocr-benchmark` | `d606d39014698dfd1d1a2b609a64c17a5f469ee2` | Top-level CC BY 4.0 (unverified upstream mix) | **HOLD / EXCLUDED** | Combines `OdiaGenAIOCR/odia-ocr-merged`, `darknight054/indic-mozhi-ocr`, `darknight054/indicstr12-crops`, and unattributed `newspaper`/`books`/`digital` sources without verified upstream redistribution rights. |

---

## 2. PII & Privacy Inspection

- Automated scan of all 230 `indicdlp-eval-set-22-sample` ground-truth transcriptions flagged 1 record: `indicdlp_ocr_doi_008` (Dogri), containing `'1943404410\n hello@meowmeow.com'` (synthetic placeholder string, not real PII).
- No real applicant PII is present or committed. All binary payloads live under `research/ocr_research_refresh/data/` (gitignored).

---

## 3. Reproducibility & Checksums

- Full per-sample metadata: `research/ocr_research_refresh/dataset_manifest.json`
- Parquet SHA-256 checksums: `research/ocr_research_refresh/SHA256SUMS.txt`
- PureDocBench 100-page stratified split manifest (60 DEV / 20 VAL / 20 SEALED CHALLENGE, seed `20261130`): `research/ocr_research_refresh/split_manifest.json`
- Reproduction script: `python research/ocr_research_refresh/acquire_datasets.py`
