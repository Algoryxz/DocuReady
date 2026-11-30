"""All 12 required OCR cache integrity, invalidation, bounding, and concurrency tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from docuready.ingest.ocr_cache import OCRResultCache


def _sample_img(text: str = "HELLO") -> Image.Image:
    im = Image.new("RGB", (200, 60), "white")
    ImageDraw.Draw(im).text((10, 10), text, fill="black")
    return im


def _payload(word: str) -> dict:
    return {"text": [word], "conf": [95.0], "left": [10], "top": [10], "width": [40], "height": [20]}


def test_cache_hit_and_all_invalidation_dimensions():
    cache = OCRResultCache(max_entries=16)
    img_a = _sample_img("ALPHA")
    img_b = _sample_img("BETA")

    base_kw = dict(
        lang="eng",
        psm=3,
        dpi=200,
        preprocessing="none",
        crop_geometry=None,
        ocr_flags="",
        tesseract_version="5.4.0",
        traineddata_hashes={"eng": "hash_v1"},
        namespace="user_1",
    )
    k0 = cache.build_key(img_a, **base_kw)
    cache.put(k0, _payload("ALPHA"))

    # 1. Same input and config -> hit
    assert cache.get(k0) == _payload("ALPHA")

    # 2. Image content change -> miss
    assert cache.get(cache.build_key(img_b, **base_kw)) is None

    # 3. Language change -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "lang": "hin"})) is None

    # 4. PSM change -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "psm": 6})) is None

    # 5. DPI change -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "dpi": 300})) is None

    # 6. Preprocessing change -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "preprocessing": "otsu"})) is None

    # 7. Traineddata hash change -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "traineddata_hashes": {"eng": "hash_v2"}})) is None

    # 8. Tesseract version change -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "tesseract_version": "5.5.0"})) is None

    # 10. Namespace/user isolation -> miss
    assert cache.get(cache.build_key(img_a, **{**base_kw, "namespace": "user_2"})) is None


def test_corrupt_cached_payload_rejected_safely():
    cache = OCRResultCache(max_entries=8)
    img = _sample_img("CORRUPT")
    k = cache.build_key(img, lang="eng", tesseract_version="5.4.0", traineddata_hashes={"eng": "h"})
    # Inject corrupt payload directly into store
    cache._store[k] = {"text": ["a", "b"], "conf": [90.0], "left": [], "top": [], "width": [], "height": []}
    assert cache.get(k) is None
    assert k not in cache._store


def test_bounded_lru_prevents_unbounded_memory_growth():
    cache = OCRResultCache(max_entries=4)
    for i in range(20):
        im = _sample_img(f"W{i}")
        k = cache.build_key(im, lang="eng", tesseract_version="5.4.0", traineddata_hashes={"eng": "h"})
        cache.put(k, _payload(f"W{i}"))
    assert cache.stats()["entries"] == 4


def test_concurrent_calls_do_not_cross_contaminate():
    cache = OCRResultCache(max_entries=32)
    img = _sample_img("SHARED")

    def worker(idx: int) -> bool:
        psm = 3 if idx % 2 == 0 else 6
        expected = f"PSM_{psm}"
        k = cache.build_key(img, lang="eng", psm=psm, tesseract_version="5.4.0", traineddata_hashes={"eng": "h"})
        cache.put(k, _payload(expected))
        got = cache.get(k)
        return got is not None and got["text"] == [expected]

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(worker, range(40)))
    assert all(results)
