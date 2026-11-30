# Post-Hackathon OCR Cache Integrity Audit

**Date:** 2026-11-30
**Module:** `src/docuready/ingest/ocr_cache.py`
**Tests:** `tests/test_ocr_cache_integrity.py`
**Benchmark:** `research/ocr_research_refresh/cache_integrity_results.json`

---

## 1. Cache Key Identity (`CACHE_SCHEMA_VERSION = "1.0"`)

The SHA-256 cache key in `OCRResultCache.build_key()` includes all output-affecting inputs and excludes filenames, paths, and timestamps:
- `schema` (`"1.0"`)
- `namespace` (user/document isolation key)
- `image_sha256` (SHA-256 of `width x height : mode : raw_pixel_bytes`)
- `lang`, `psm`, `dpi`, `preprocessing`, `crop_geometry`, `ocr_flags`
- `tesseract_version`
- `traineddata_hashes` (SHA-256 of every `.traineddata` file in `lang.split("+")`)

## 2. Integrity & Concurrency Verification (`PASS`)

All 12 required invariants verified in `tests/test_ocr_cache_integrity.py`:
1. Same input & config -> cache hit (`lookup_p50_ms = 0.0494 ms`, `lookup_p95_ms = 0.1115 ms`).
2. Image content, `lang`, `psm`, `dpi`, `preprocessing`, `traineddata_hashes`, `tesseract_version`, and `namespace` changes each invalidate the cache.
3. Corrupt/malformed payloads are rejected by `_validate_ocr_payload()` and evicted safely.
4. Bounded LRU (`OrderedDict`, `max_entries=128`) prevents unbounded memory growth (`peak_traced_kb = 3.19 KB` in 30-iteration check).
5. `threading.RLock()` + defensive `copy.deepcopy()` prevent cross-contamination across 8 concurrent threads.
