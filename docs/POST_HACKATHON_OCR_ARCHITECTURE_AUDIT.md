# Post-Hackathon OCR Architecture Audit

**Date:** 2026-11-30
**Audited Revision:** `8a4caac54e258c2bbf7170759da154cbcad4e174` (`upstream/main`)
**Scope:** `src/docuready/ingest/` (`extractor.py`, `script_router.py`, `spatial_layout.py`, `region_ocr.py`, `adaptive_ocr.py`, `deskew.py`, `tesseract_discovery.py`, `table_association.py`, `pdf_backend/`) and `src/docuready/evidence/calibrator.py`, plus Loop 15–47 integration status.

---

## 1. Executive Summary

DocuReady's repository already contains an extensive Loop 15–47 OCR subsystem (`adaptive_ocr.py`, `region_ocr.py`, `script_router.py`, `spatial_layout.py`, `table_association.py`, `deskew.py`). However, code inspection reveals a key architectural split:

- `DocumentExtractor.extract_document()` in `src/docuready/ingest/extractor.py` still calls `_ocr_page()` directly (using default `psm=3`, no `execute_adaptive_ocr()`, no `region_ocr`, and document-level all-or-nothing native text detection).
- `execute_adaptive_ocr()` in `src/docuready/ingest/adaptive_ocr.py` is exercised by the Loop 16–47 benchmark scripts and implements in-process `libtesseract` probing, multi-band script detection, two-column gutter splitting, and `ABSTAIN_UNREADABLE` gating, but hardcodes `psm=3` for recognition, lacks adaptive thresholding/preprocessing, has no OCR result cache, and requires `eng+hin+ori` in `TESSDATA_PREFIX` for its in-process `TessBaseAPI` pool.

---

## 2. Capability & Weakness Matrix

| Capability | Existing implementation | Existing evidence | Remaining weakness | Proposed experiment |
|---|---|---|---|---|
| **Region-aware script routing** | `script_router.py` (`detect_unicode_script`, `detect_image_script_osd`), `adaptive_ocr.py` (`profile_document` 3-band probe, `select_ocr_strategy`), `region_ocr.py` (`segment_page_into_regions`, `classify_region_script`) | Loop 15–18 & Loop 43–47 reports (`docs/LOOP_15_*`, `research/loop43`–`loop47`) | `extractor.py` does not invoke `execute_adaptive_ocr()`; `adaptive_ocr.py` `REGION_AWARE_ROUTING` hardcodes `right_lang = "eng"` for 2-column pages; `profile_document()` always runs `eng+hin+ori` on raster scans (`BUG-038-001`) | **Exp 4**: Measure region-level script & language routing accuracy, small-region failure rate, and wrong-model rate on IndicDLP & PureDocBench |
| **Region-specific Tesseract PSM** | `adaptive_ocr.py` uses `psm=6` in `_probe_band` and `psm=3` in `_run_image_to_data`; `region_ocr.py` uses default `psm=3` | Loop 15–16 region OCR benchmarks | Recognition always uses `psm=3` regardless of whether a region is a single line, header, table cell, or uniform block | **Exp 1**: Compare PSM 3, 4, 6, 7, 8 across region geometries (lines, headers, tables, full pages) holding crops & preprocessing fixed |
| **Adaptive preprocessing & thresholding** | `deskew.py` (`estimate_skew_angle`, `deskew_image`, `transform_bbox_inverse`); `extractor.py` (`_ocr_page` speculative 0° -> deskew -> OSD) | Loop 01–04 deskew & orientation reports | No grayscale/contrast/Otsu/Sauvola preprocessing for low-contrast, shadow, or photocopy-degraded scans; `adaptive_ocr.py` does not call `deskew.py` | **Exp 3**: Evaluate grayscale, deskew, rescaling, Otsu, and adaptive thresholding on degraded PureDocBench & IndicDLP tracks |
| **Selective OCR & native PDF text preservation** | `extractor.py` checks `len(native_text.strip()) >= 30` across all pages concatenated; `pdf_backend/` wraps PyMuPDF 2.1 (MuPDF 1.28.6) & PDFium | Loop 05–10 native vector extraction tests | All-or-nothing PDF check: a mixed PDF (1 native page + 1 scanned page) skips OCR on the scanned page; `Page.get_textpage_ocr` is unused | **Exp 2**: Test per-page / selective OCR vs `Page.get_textpage_ocr(full=False)` on mixed native + scanned pages while preserving coordinates |
| **OCR result caching & cache invalidation** | `_InProcessScriptProbe` (`adaptive_ocr.py`) caches `TessBaseAPI` handles by `(lang, psm)` | Loop 39–42 in-process probe reuse benchmarks | No OCR page/region result cache exists; repeated identical documents re-run full OCR; `get_ocr_runtime_info()` is uncached | **Exp 5**: Benchmark cold vs warm vs repeated document latency, memory retention, and cache-key safety |
| **Bbox reconstruction & reading order** | `PageOCRData` (`extractor.py`), `spatial_layout.py` (`detect_page_layout_structure`, `is_label_value_or_table_row`), `table_association.py` (2D grid reconstruction) | Loop 13, 19–25 table & layout reports | `adaptive_ocr.py` 2-column split (`split_x`) concatenates left then right without `spatial_layout.py` header/gutter checks | Evaluate layout IoU, reading-order accuracy, and coordinate fidelity on IndicDLP layout sample & PureDocBench |
| **Confidence calibration & False READY safeguards** | `calibrator.py` (`ConfidenceCalibrator`, `validate_field_syntax`), `extractor.py` (`CALIBRATED_LABEL_AWARE`, `CONSERVATIVE_ABSTAIN`), `adaptive_ocr.py` (`ABSTAIN_UNREADABLE`) | Loop 03, 06, 17–29 calibration & abstention audits | Must verify no OCR change increases false extractions or suppresses abstention | Enforced as hard acceptance gate across all experiments |
| **Tessdata & runtime discovery** | `tesseract_discovery.py` (`find_tesseract_binary_with_source`, `get_unified_tessdata_dir`) | Loop 36–41 Windows deployment audits | `get_unified_tessdata_dir()` checks `sidecar/tessdata_extra` and `sidecar/tessdata` but not `sidecar/dist/docuready_sidecar/tesseract/tessdata`, leaving `hin`/`ori` unfound in dev checkouts unless `TESSDATA_PREFIX` is set | Document exact `tessdata` path in benchmark config; evaluate `eng`, `hin`, `ori` explicitly and record missing models separately |
