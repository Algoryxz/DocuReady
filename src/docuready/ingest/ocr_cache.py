"""
Content-Addressed, Thread-Safe OCR Result Cache for DocuReady.

Keyed strictly by content and output-affecting configuration (never filenames,
paths, or timestamps):
  - cache_schema_version
  - image_sha256 (pixel bytes + dimensions + mode)
  - lang, psm, dpi, preprocessing, crop_geometry, ocr_flags
  - tesseract_version, traineddata_hashes
  - isolation namespace
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from docuready.ingest.tesseract_discovery import (
    _file_sha256,
    find_tesseract_binary_with_source,
    get_unified_tessdata_dir,
)

CACHE_SCHEMA_VERSION = "1.0"
_VERSION_LOCK = threading.Lock()
_VERSION_CACHE: Dict[Tuple[str, float], str] = {}


def get_cached_tesseract_version() -> str:
    """Returns Tesseract version string, cached by (binary_path, mtime) to avoid per-lookup subprocess overhead."""
    tess_bin, _ = find_tesseract_binary_with_source()
    if tess_bin is None or not tess_bin.is_file():
        return "unavailable"
    try:
        mtime = tess_bin.stat().st_mtime
    except OSError:
        mtime = 0.0
    cache_k = (str(tess_bin), mtime)
    with _VERSION_LOCK:
        if cache_k in _VERSION_CACHE:
            return _VERSION_CACHE[cache_k]
    try:
        out = subprocess.check_output([str(tess_bin), "--version"], text=True, timeout=5)
        ver = out.splitlines()[0].strip() if out else "unknown"
    except Exception:
        ver = "unknown"
    with _VERSION_LOCK:
        _VERSION_CACHE[cache_k] = ver
    return ver


def _compute_image_content_hash(img: Image.Image) -> str:
    h = hashlib.sha256()
    h.update(f"{img.width}x{img.height}:{img.mode}:".encode("utf-8"))
    h.update(img.tobytes())
    return h.hexdigest()


_TD_HASH_LOCK = threading.Lock()
_TD_HASH_CACHE: Dict[Tuple[str, float, int], str] = {}


def _resolve_traineddata_hashes(lang: str) -> Dict[str, str]:
    """Computes SHA-256 hashes of all traineddata files for the requested languages (cached by path, mtime, size)."""
    tess_bin, _ = find_tesseract_binary_with_source()
    tessdata_dir: Optional[Path] = None
    if tess_bin is not None:
        tessdata_dir = get_unified_tessdata_dir(tess_bin)
    if tessdata_dir is None and os.environ.get("TESSDATA_PREFIX"):
        tessdata_dir = Path(os.environ["TESSDATA_PREFIX"])

    hashes: Dict[str, str] = {}
    for code in sorted({c.strip() for c in lang.split("+") if c.strip()}):
        if tessdata_dir is not None:
            td_file = tessdata_dir / f"{code}.traineddata"
            if td_file.is_file():
                try:
                    st = td_file.stat()
                    tk = (str(td_file), st.st_mtime, st.st_size)
                except OSError:
                    tk = (str(td_file), 0.0, 0)
                with _TD_HASH_LOCK:
                    cached = _TD_HASH_CACHE.get(tk)
                if cached is None:
                    cached = _file_sha256(td_file)
                    with _TD_HASH_LOCK:
                        _TD_HASH_CACHE[tk] = cached
                hashes[code] = cached
                continue
        hashes[code] = "missing"
    return hashes


def _validate_ocr_payload(payload: Any) -> bool:
    """Rejects malformed or corrupt cached OCR payloads."""
    if not isinstance(payload, dict):
        return False
    required = ("text", "conf", "left", "top", "width", "height")
    for k in required:
        if k not in payload or not isinstance(payload[k], list):
            return False
    n = len(payload["text"])
    return all(len(payload[k]) == n for k in required)


class OCRResultCache:
    """Thread-safe bounded LRU cache for Tesseract OCR output dictionaries."""

    def __init__(self, max_entries: int = 128) -> None:
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.RLock()
        self._store: OrderedDict[str, Dict[str, List[Any]]] = OrderedDict()
        self._hits = 0
        self._misses = 0

    def build_key(
        self,
        img: Image.Image,
        *,
        lang: str,
        psm: int = 3,
        dpi: int = 200,
        preprocessing: str = "none",
        crop_geometry: Optional[Tuple[int, int, int, int]] = None,
        ocr_flags: str = "",
        tesseract_version: Optional[str] = None,
        traineddata_hashes: Optional[Dict[str, str]] = None,
        namespace: str = "default",
    ) -> str:
        td_hashes = traineddata_hashes if traineddata_hashes is not None else _resolve_traineddata_hashes(lang)
        t_ver = tesseract_version if tesseract_version is not None else get_cached_tesseract_version()
        key_obj = {
            "schema": CACHE_SCHEMA_VERSION,
            "namespace": namespace,
            "image_sha256": _compute_image_content_hash(img),
            "lang": lang,
            "psm": int(psm),
            "dpi": int(dpi),
            "preprocessing": preprocessing,
            "crop_geometry": list(crop_geometry) if crop_geometry is not None else None,
            "ocr_flags": ocr_flags,
            "tesseract_version": str(t_ver),
            "traineddata_hashes": td_hashes,
        }
        canonical = json.dumps(key_obj, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Optional[Dict[str, List[Any]]]:
        with self._lock:
            val = self._store.get(key)
            if val is None:
                self._misses += 1
                return None
            if not _validate_ocr_payload(val):
                del self._store[key]
                self._misses += 1
                return None
            self._store.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(val)

    def put(self, key: str, payload: Dict[str, List[Any]]) -> None:
        if not _validate_ocr_payload(payload):
            return
        with self._lock:
            self._store[key] = copy.deepcopy(payload)
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._store),
                "max_entries": self._max_entries,
                "hits": self._hits,
                "misses": self._misses,
            }

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._hits = 0
            self._misses = 0


_GLOBAL_OCR_CACHE = OCRResultCache(max_entries=128)


def get_global_ocr_cache() -> OCRResultCache:
    return _GLOBAL_OCR_CACHE
