"""
End-to-End Document Processing Cache Benchmark (Phase 4).

Compares:
  A. Cache disabled (enable_ocr_cache=False)
  B. Cache enabled, cold run
  C. Cache enabled, repeated warm run (20 iterations -> p50, p95)
  D. Cache enabled, modified document

Across:
  - Digital-only 3-page PDF (01_digital_3page.pdf)
  - Scanned-only 3-page PDF (02_scanned_3page.pdf)
  - Mixed native/scanned 3-page PDF (03_digital_scanned_digital.pdf)
  - execute_adaptive_ocr() on indicdlp_ocr_en_000.png

Outputs:
  - research/ocr_research_refresh/cache_e2e_benchmark.json
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List

import pytesseract
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

TESSDATA_DIR = REPO_ROOT / "sidecar" / "dist" / "docuready_sidecar" / "tesseract" / "tessdata"
os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)

from docuready.ingest.adaptive_ocr import execute_adaptive_ocr  # noqa: E402
from docuready.ingest.extractor import DocumentExtractor  # noqa: E402
from docuready.ingest.ocr_cache import OCRResultCache  # noqa: E402

REFRESH_ROOT = Path(__file__).resolve().parent
FIXTURE_DIR = REFRESH_ROOT / "mixed_pdf_fixtures"


def _pct(vals: List[float], p: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, int(p * len(s)))
    return round(s[idx], 2)


def bench_pdf(pdf_path: Path, alt_pdf_path: Path, warm_iters: int = 20) -> Dict[str, Any]:
    calls = {"count": 0}
    orig_fn = pytesseract.image_to_data

    def spy(*args, **kwargs):
        calls["count"] += 1
        return orig_fn(*args, **kwargs)

    pytesseract.image_to_data = spy
    try:
        # A. Cache disabled (5 runs for p50)
        ext_off = DocumentExtractor(dpi=150, enable_ocr_cache=False)
        off_times: List[float] = []
        calls["count"] = 0
        ref_doc = None
        for _ in range(5):
            t0 = time.perf_counter()
            ref_doc = ext_off.extract_document(str(pdf_path))
            off_times.append((time.perf_counter() - t0) * 1000.0)
        off_ocr_calls = calls["count"]

        # B. Cache enabled, cold run
        cache = OCRResultCache(max_entries=64)
        ext_on = DocumentExtractor(dpi=150, enable_ocr_cache=True, ocr_cache=cache, cache_namespace="bench")
        tracemalloc.start()
        calls["count"] = 0
        t0 = time.perf_counter()
        cold_doc = ext_on.extract_document(str(pdf_path))
        cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cold_ocr_calls = calls["count"]
        cold_stats = cache.stats()

        # C. Cache enabled, repeated warm runs (20 iterations)
        warm_times: List[float] = []
        calls["count"] = 0
        warm_doc = None
        for _ in range(warm_iters):
            t0 = time.perf_counter()
            warm_doc = ext_on.extract_document(str(pdf_path))
            warm_times.append((time.perf_counter() - t0) * 1000.0)
        warm_ocr_calls = calls["count"]
        warm_stats = cache.stats()
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        # D. Modified document -> invalidation check
        calls["count"] = 0
        t0 = time.perf_counter()
        _ = ext_on.extract_document(str(alt_pdf_path))
        mod_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        mod_ocr_calls = calls["count"]

        equiv = (
            ref_doc.status == cold_doc.status == warm_doc.status
            and ref_doc.raw_text == cold_doc.raw_text == warm_doc.raw_text
            and set(ref_doc.fields.keys()) == set(cold_doc.fields.keys()) == set(warm_doc.fields.keys())
        )
        uncached_med = round(statistics.median(off_times), 2)
        warm_p50 = round(statistics.median(warm_times), 2)
        return {
            "pdf": pdf_path.name,
            "output_equivalent": equiv,
            "uncached_p50_ms": uncached_med,
            "uncached_ocr_calls_5_runs": off_ocr_calls,
            "cached_cold_ms": cold_ms,
            "cached_cold_ocr_calls": cold_ocr_calls,
            "cached_cold_stats": cold_stats,
            "cached_warm_iterations": warm_iters,
            "cached_warm_p50_ms": warm_p50,
            "cached_warm_p95_ms": _pct(warm_times, 0.95),
            "cached_warm_ocr_calls": warm_ocr_calls,
            "cached_warm_stats": warm_stats,
            "speedup_warm_vs_uncached": round(uncached_med / max(0.01, warm_p50), 2),
            "modified_doc_ms": mod_ms,
            "modified_doc_ocr_calls": mod_ocr_calls,
            "peak_traced_mb": round(peak_bytes / (1024 * 1024), 2),
        }
    finally:
        pytesseract.image_to_data = orig_fn


def bench_adaptive_ocr(warm_iters: int = 20) -> Dict[str, Any]:
    img_path = REFRESH_ROOT / "data" / "indicdlp_ocr" / "images" / "indicdlp_ocr_en_000.png"
    with Image.open(img_path) as im:
        img = im.copy()

    # Uncached
    off_times: List[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        execute_adaptive_ocr(img, dpi=200, enable_cache=False)
        off_times.append((time.perf_counter() - t0) * 1000.0)

    # Cached
    cache = OCRResultCache(max_entries=32)
    t0 = time.perf_counter()
    execute_adaptive_ocr(img, dpi=200, enable_cache=True, ocr_cache=cache, cache_namespace="adp")
    cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    warm_times: List[float] = []
    for _ in range(warm_iters):
        t0 = time.perf_counter()
        execute_adaptive_ocr(img, dpi=200, enable_cache=True, ocr_cache=cache, cache_namespace="adp")
        warm_times.append((time.perf_counter() - t0) * 1000.0)

    return {
        "uncached_p50_ms": round(statistics.median(off_times), 2),
        "cached_cold_ms": cold_ms,
        "cached_warm_p50_ms": round(statistics.median(warm_times), 2),
        "cached_warm_p95_ms": _pct(warm_times, 0.95),
        "cache_stats": cache.stats(),
    }


def main() -> None:
    results = {
        "digital_3page": bench_pdf(FIXTURE_DIR / "01_digital_3page.pdf", FIXTURE_DIR / "04_scanned_digital.pdf"),
        "scanned_3page": bench_pdf(FIXTURE_DIR / "02_scanned_3page.pdf", FIXTURE_DIR / "04_scanned_digital.pdf"),
        "mixed_3page": bench_pdf(FIXTURE_DIR / "03_digital_scanned_digital.pdf", FIXTURE_DIR / "04_scanned_digital.pdf"),
        "adaptive_ocr_en_000": bench_adaptive_ocr(),
    }
    (REFRESH_ROOT / "cache_e2e_benchmark.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
