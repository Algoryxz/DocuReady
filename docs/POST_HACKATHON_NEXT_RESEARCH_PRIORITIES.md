# Post-Hackathon Next Research Priorities

**Date:** 2026-11-30
**Branch:** `research/puredocbench-indicdlp-refresh`

---

## Prioritized Backlog (Evidence-Backed)

1. **Per-Page Selective OCR in `DocumentExtractor.extract_document()` (`src/docuready/ingest/extractor.py`):**
   - **Evidence (Exp 2):** Current `extractor.py` checks `len(native_text.strip()) >= 30` across all pages concatenated, causing a 2-page mixed PDF (Page 1 native text + Page 2 scanned image) to skip OCR on Page 2 (`page2_scanned_text_recovered: False`).
   - **Next Action:** Move native-text detection per-page (preserve native vector text on digital pages; run `_ocr_page` or `execute_adaptive_ocr` on scanned pages; evaluate `Page.get_textpage_ocr(full=False)`).
2. **Content-Addressed OCR Result Cache (`(sha256(image_bytes), lang, psm, dpi, tessdata_hash)`):**
   - **Evidence (Exp 5):** Repeated-document warm latency drops from `135.52 ms` to `0.17 ms` p50 (`0.20 ms` p95) with verified invalidation on `lang`/`psm` changes.
3. **Wire `execute_adaptive_ocr()` into `DocumentExtractor` & Resolve `sidecar/dist/.../tessdata` Discovery:**
   - **Evidence (Architecture Audit):** `tesseract_discovery.py` currently misses `sidecar/dist/docuready_sidecar/tesseract/tessdata` in dev checkouts unless `TESSDATA_PREFIX` is set.
4. **PureDocBench Offline Acquisition (if 37.6 GB archive is mirrored/extracted offline):**
   - Use the pre-generated deterministic 100-page stratified `research/ocr_research_refresh/split_manifest.json` (60 DEV / 20 VAL / 20 SEALED CHALLENGE).
5. **Layout Segmentation Granularity (`onath/dlp-sample`):**
   - Current `segment_page_into_regions()` achieves `0.1242` mean best IoU (`0.0749` recall @ 0.5) because it only segments coarse horizontal bands + single gutter. Add paragraph/block-level connected-component or projection-box splitting if downstream field association requires finer regions.
