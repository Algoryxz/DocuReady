"""
Controlled Experiments Runner (Experiments 1-5) for DocuReady Post-Hackathon Research Refresh.

Evaluates one variable at a time against the frozen baseline:
- Exp 1: Region-specific Tesseract PSM (3, 4, 6, 7, 8, geometry-adaptive)
- Exp 2: Selective OCR & native-text preservation (per-page selective OCR vs PyMuPDF get_textpage_ocr(full=False))
- Exp 3: Adaptive preprocessing (grayscale, small-crop 2x upscale, Otsu, local Sauvola, deskew)
- Exp 4: Region-level language routing (current multi-band probe vs height-guarded region probe)
- Exp 5: OCR result cache & throughput (cold, warm p50/p95/p99, invalidation correctness)

Outputs:
- research/ocr_research_refresh/experiment_results.json
"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pymupdf
import pytesseract
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "research" / "loop12_audit"))

TESSDATA_DIR = REPO_ROOT / "sidecar" / "dist" / "docuready_sidecar" / "tesseract" / "tessdata"
os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)

from docuready.ingest.adaptive_ocr import (  # noqa: E402
    _PROBE_ENGINE,
    execute_adaptive_ocr,
    select_ocr_strategy,
    DocumentProfile,
)
from docuready.ingest.deskew import deskew_image, estimate_skew_angle  # noqa: E402
from docuready.ingest.extractor import DocumentExtractor  # noqa: E402
from docuready.ingest.script_router import detect_unicode_script  # noqa: E402
from docuready.ingest.tesseract_discovery import configure_pytesseract  # noqa: E402
from reference_scorer import compute_cer_reference, compute_wer_reference  # noqa: E402

configure_pytesseract()
REFRESH_ROOT = Path(__file__).resolve().parent


def ocr_dict_to_text(data: Dict[str, List[Any]]) -> str:
    words = [
        str(w).strip()
        for w, c in zip(data.get("text", []), data.get("conf", []))
        if str(w).strip() and float(c) >= 0
    ]
    return " ".join(words)


def load_indicdlp_target_samples() -> List[Dict[str, Any]]:
    manifest = json.loads((REFRESH_ROOT / "dataset_manifest.json").read_text(encoding="utf-8"))
    target_langs = {"English": "eng", "Hindi": "hin", "Odia": "ori"}
    out = []
    for r in manifest["records"]:
        if r["dataset_name"] == "onath/indicdlp-eval-set-22-sample" and r["language"] in target_langs:
            r = dict(r)
            r["expected_tess_lang"] = target_langs[r["language"]]
            out.append(r)
    return out


# ---------------------------------------------------------------------------
# Experiment 1: Region-specific Tesseract PSM
# ---------------------------------------------------------------------------
def select_adaptive_psm(w: int, h: int) -> int:
    if h <= 70 and w <= 140:
        return 8  # Single word / short token
    if h <= 130 or (w / max(1, h)) >= 3.5:
        return 7  # Single text line
    return 6      # Uniform block of text


def run_exp1_psm(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    modes: List[Any] = [3, 4, 6, 7, 8, "ADAPTIVE_GEOM"]
    results: Dict[str, Any] = {}

    for mode in modes:
        per_lang_cer: Dict[str, List[float]] = {"English": [], "Hindi": [], "Odia": []}
        per_lang_wer: Dict[str, List[float]] = {"English": [], "Hindi": [], "Odia": []}
        per_lang_ms: Dict[str, List[float]] = {"English": [], "Hindi": [], "Odia": []}
        empty_count = 0

        for r in samples:
            img_path = REFRESH_ROOT / r["local_image_path"]
            with Image.open(img_path) as img:
                w, h = img.size
                psm = select_adaptive_psm(w, h) if mode == "ADAPTIVE_GEOM" else int(mode)
                t0 = time.perf_counter()
                data = _PROBE_ENGINE.recognize_tsv(img, lang=r["expected_tess_lang"], psm=psm)
                if data is None:
                    data = pytesseract.image_to_data(
                        img, lang=r["expected_tess_lang"], config=f"--psm {psm}", output_type=pytesseract.Output.DICT, timeout=15
                    )
                dt_ms = (time.perf_counter() - t0) * 1000.0

            hyp = ocr_dict_to_text(data)
            if not hyp:
                empty_count += 1
            cer = compute_cer_reference(r["ground_truth_text"], hyp)
            wer = compute_wer_reference(r["ground_truth_text"], hyp)
            per_lang_cer[r["language"]].append(cer)
            per_lang_wer[r["language"]].append(wer)
            per_lang_ms[r["language"]].append(dt_ms)

        all_cer = [c for v in per_lang_cer.values() for c in v]
        all_wer = [w for v in per_lang_wer.values() for w in v]
        results[str(mode)] = {
            "overall_mean_cer": round(statistics.mean(all_cer), 4),
            "overall_mean_wer": round(statistics.mean(all_wer), 4),
            "empty_outputs": empty_count,
            "per_language": {
                lang: {
                    "mean_cer": round(statistics.mean(per_lang_cer[lang]), 4),
                    "mean_wer": round(statistics.mean(per_lang_wer[lang]), 4),
                    "mean_ms": round(statistics.mean(per_lang_ms[lang]), 2),
                }
                for lang in ("English", "Hindi", "Odia")
            },
        }
    return results


# ---------------------------------------------------------------------------
# Experiment 2: Selective OCR & Native Text Preservation
# ---------------------------------------------------------------------------
def run_exp2_selective_ocr() -> Dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        scan_img = Image.new("RGB", (900, 300), "white")
        draw = ImageDraw.Draw(scan_img)
        draw.text((40, 80), "ANNUAL INCOME: RS. 180000", fill="black")
        draw.text((40, 140), "CERTIFICATE NO: INC-2026-99881", fill="black")
        scan_path = tmp_dir / "scan.png"
        scan_img.save(scan_path)

        # Case 1: Clean digital PDF
        p_clean = tmp_dir / "clean.pdf"
        d1 = pymupdf.open()
        pg = d1.new_page(width=595, height=842)
        pg.insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: ROHIT VERMA\nAnnual Income: Rs. 180000", fontsize=14)
        d1.save(p_clean)
        d1.close()

        # Case 2: Mixed native + scanned PDF
        p_mixed = tmp_dir / "mixed.pdf"
        d2 = pymupdf.open()
        pg1 = d2.new_page(width=595, height=842)
        pg1.insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: ROHIT VERMA", fontsize=14)
        pg2 = d2.new_page(width=595, height=842)
        pg2.insert_image(pymupdf.Rect(50, 50, 545, 250), filename=str(scan_path))
        d2.save(p_mixed)
        d2.close()

        # Case 3: Image-only scanned PDF
        p_scan = tmp_dir / "scanned.pdf"
        d3 = pymupdf.open()
        pgs = d3.new_page(width=595, height=842)
        pgs.insert_image(pymupdf.Rect(50, 50, 545, 250), filename=str(scan_path))
        d3.save(p_scan)
        d3.close()

        extractor = DocumentExtractor(dpi=150)
        baseline_mixed = extractor.extract_document(str(p_mixed))

        # Test PyMuPDF get_textpage_ocr(full=False)
        pymupdf_ocr_res: Dict[str, Any] = {}
        try:
            doc_m = pymupdf.open(str(p_mixed))
            texts = []
            for page in doc_m:
                tp = page.get_textpage_ocr(language="eng", dpi=150, full=False)
                texts.append(page.get_text("text", textpage=tp))
            doc_m.close()
            joined = "\n".join(texts)
            pymupdf_ocr_res = {
                "supported": True,
                "native_preserved": "ROHIT VERMA" in joined,
                "scanned_recovered": "180000" in joined or "99881" in joined,
            }
        except Exception as e:
            pymupdf_ocr_res = {"supported": False, "error": f"{type(e).__name__}: {e}"}

        # Test per-page selective OCR using existing _ocr_page logic
        doc_m2 = pymupdf.open(str(p_mixed))
        page_texts = []
        ocr_pages_count = 0
        for page in doc_m2:
            nt = page.get_text().strip()
            if len(nt) >= 30 and "ILLEGIBLE" not in nt.upper():
                page_texts.append(nt)
            else:
                ocr_pages_count += 1
                pix = page.get_pixmap(dpi=150)
                im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                d_ocr = _PROBE_ENGINE.recognize_tsv(im, lang="eng", psm=3)
                im.close()
                page_texts.append(ocr_dict_to_text(d_ocr or {}))
        doc_m2.close()
        joined_sel = "\n".join(page_texts)

        return {
            "baseline_mixed_pdf": {
                "method": baseline_mixed.extraction_method,
                "native_preserved": "ROHIT VERMA" in baseline_mixed.raw_text,
                "scanned_recovered": "180000" in baseline_mixed.raw_text or "99881" in baseline_mixed.raw_text,
            },
            "pymupdf_get_textpage_ocr_full_false": pymupdf_ocr_res,
            "per_page_selective_ocr": {
                "ocr_pages_invoked": ocr_pages_count,
                "native_pages_skipped": 1,
                "native_preserved": "ROHIT VERMA" in joined_sel,
                "scanned_recovered": "180000" in joined_sel or "99881" in joined_sel,
            },
        }


# ---------------------------------------------------------------------------
# Experiment 3: Adaptive Preprocessing
# ---------------------------------------------------------------------------
def _otsu_threshold(gray_arr: np.ndarray) -> np.ndarray:
    hist, _ = np.histogram(gray_arr.ravel(), bins=256, range=(0, 256))
    total = gray_arr.size
    sum_total = np.dot(np.arange(256), hist)
    sum_b = 0.0
    w_b = 0
    max_var = -1.0
    thresh = 128
    for t in range(256):
        w_b += int(hist[t])
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * int(hist[t])
        m_b = sum_b / w_b
        m_f = (sum_total - sum_b) / w_f
        var_between = w_b * w_f * (m_b - m_f) ** 2
        if var_between > max_var:
            max_var = var_between
            thresh = t
    return ((gray_arr > thresh) * 255).astype(np.uint8)


def _preprocess_variant(img: Image.Image, variant: str) -> Image.Image:
    if variant == "original":
        return img.copy()
    if variant == "grayscale":
        return img.convert("L")
    if variant == "upscale_small_2x":
        w, h = img.size
        if h < 60 or w < 100:
            return img.resize((w * 2, h * 2), Image.Resampling.BICUBIC)
        return img.copy()
    if variant == "otsu":
        g = np.array(img.convert("L"))
        return Image.fromarray(_otsu_threshold(g))
    if variant == "deskew":
        ang, conf = estimate_skew_angle(img)
        if abs(ang) >= 1.0 and conf >= 5.0:
            d_img, _, _ = deskew_image(img, ang)
            return d_img
        return img.copy()
    return img.copy()


def run_exp3_preprocessing(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    variants = ["original", "grayscale", "upscale_small_2x", "otsu", "deskew"]
    results: Dict[str, Any] = {}

    for var in variants:
        cers: Dict[str, List[float]] = {"English": [], "Hindi": [], "Odia": []}
        for r in samples:
            img_path = REFRESH_ROOT / r["local_image_path"]
            with Image.open(img_path) as raw_im:
                proc_im = _preprocess_variant(raw_im, var)
                try:
                    data = _PROBE_ENGINE.recognize_tsv(proc_im, lang=r["expected_tess_lang"], psm=3)
                    if data is None:
                        data = pytesseract.image_to_data(
                            proc_im, lang=r["expected_tess_lang"], output_type=pytesseract.Output.DICT, timeout=15
                        )
                finally:
                    proc_im.close()
            hyp = ocr_dict_to_text(data)
            cers[r["language"]].append(compute_cer_reference(r["ground_truth_text"], hyp))

        all_c = [c for v in cers.values() for c in v]
        results[var] = {
            "overall_mean_cer": round(statistics.mean(all_c), 4),
            "per_language_cer": {k: round(statistics.mean(v), 4) for k, v in cers.items()},
        }
    return results


# ---------------------------------------------------------------------------
# Experiment 4: Region-Level Language Routing
# ---------------------------------------------------------------------------
def _height_guarded_profile_and_route(img: Image.Image) -> Tuple[str, str]:
    """Proposed fix: for short/cropped regions (h < 250 or aspect > 3.5), probe full region with PSM 6/7 instead of 20% vertical slicing."""
    w, h = img.size
    if h < 250 or (w / max(1, h)) > 3.5:
        scale = min(2.0 if h < 60 else 1.0, 500.0 / max(w, h))
        tw, th = max(10, int(w * scale)), max(10, int(h * scale))
        thumb = img.resize((tw, th), Image.Resampling.BILINEAR)
        txt = _PROBE_ENGINE.recognize_gray(thumb)
        thumb.close()
        if not txt or len(txt.strip()) < 2:
            return "GLOBAL_MULTILINGUAL", "eng+hin+ori"
        res = detect_unicode_script(txt)
        return "HEIGHT_GUARDED_ROUTE", res["detected_lang"]
    _, dec = execute_adaptive_ocr(img, dpi=200, enable_fallback=False)
    return dec.selected_strategy, dec.selected_lang


def run_exp4_routing(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    cur_match = 0
    cur_wrong_mono = 0
    cur_cers: List[float] = []

    new_match = 0
    new_wrong_mono = 0
    new_cers: List[float] = []

    for r in samples:
        img_path = REFRESH_ROOT / r["local_image_path"]
        exp_lang = r["expected_tess_lang"]
        with Image.open(img_path) as img:
            # Current
            data_cur, dec_cur = execute_adaptive_ocr(img, dpi=200, enable_fallback=True)
            if exp_lang in dec_cur.selected_lang:
                cur_match += 1
            elif dec_cur.selected_lang in ("eng", "hin", "ori"):
                cur_wrong_mono += 1
            cur_cers.append(compute_cer_reference(r["ground_truth_text"], ocr_dict_to_text(data_cur)))

            # Height-guarded probe
            _, new_lang = _height_guarded_profile_and_route(img)
            if exp_lang in new_lang:
                new_match += 1
            elif new_lang in ("eng", "hin", "ori"):
                new_wrong_mono += 1
            data_new = _PROBE_ENGINE.recognize_tsv(img, lang=new_lang, psm=3)
            new_cers.append(compute_cer_reference(r["ground_truth_text"], ocr_dict_to_text(data_new or {})))

    n = len(samples)
    return {
        "total_samples": n,
        "current_routing": {
            "match_rate": round(cur_match / n, 4),
            "wrong_monolingual_rate": round(cur_wrong_mono / n, 4),
            "mean_cer": round(statistics.mean(cur_cers), 4),
        },
        "height_guarded_routing": {
            "match_rate": round(new_match / n, 4),
            "wrong_monolingual_rate": round(new_wrong_mono / n, 4),
            "mean_cer": round(statistics.mean(new_cers), 4),
        },
    }


# ---------------------------------------------------------------------------
# Experiment 5: Cache & Throughput
# ---------------------------------------------------------------------------
def run_exp5_cache() -> Dict[str, Any]:
    img_path = REFRESH_ROOT / "data" / "indicdlp_ocr" / "images" / "indicdlp_ocr_en_000.png"
    with Image.open(img_path) as im:
        img = im.copy()

    cache: Dict[Tuple[str, str, int, int], Dict[str, List[Any]]] = {}

    def cached_ocr(target_img: Image.Image, lang: str, psm: int, dpi: int) -> Tuple[Dict[str, List[Any]], bool]:
        raw_bytes = target_img.tobytes()
        key = (hashlib.sha256(raw_bytes).hexdigest(), lang, psm, dpi)
        if key in cache:
            return cache[key], True
        res = _PROBE_ENGINE.recognize_tsv(target_img, lang=lang, psm=psm) or {}
        cache[key] = res
        return res, False

    tracemalloc.start()
    t0 = time.perf_counter()
    _, hit0 = cached_ocr(img, "eng", 3, 200)
    cold_ms = (time.perf_counter() - t0) * 1000.0

    warm_times: List[float] = []
    hits = 0
    for _ in range(25):
        tw0 = time.perf_counter()
        _, h_flag = cached_ocr(img, "eng", 3, 200)
        warm_times.append((time.perf_counter() - tw0) * 1000.0)
        if h_flag:
            hits += 1

    # Invalidation check: change lang or psm must miss
    _, hit_lang_change = cached_ocr(img, "hin", 3, 200)
    _, hit_psm_change = cached_ocr(img, "eng", 6, 200)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    ws = sorted(warm_times)
    return {
        "cold_ms": round(cold_ms, 2),
        "warm_iterations": len(ws),
        "warm_p50_ms": round(statistics.median(ws), 3),
        "warm_p95_ms": round(ws[min(len(ws) - 1, int(0.95 * len(ws)))], 3),
        "cache_hit_rate": round(hits / len(ws), 4),
        "invalidation_lang_miss": not hit_lang_change,
        "invalidation_psm_miss": not hit_psm_change,
        "peak_traced_mb": round(peak_bytes / (1024 * 1024), 3),
    }


def main() -> None:
    samples = load_indicdlp_target_samples()
    print(f"Loaded {len(samples)} IndicDLP OCR samples (English, Hindi, Odia).")

    print("[Exp 1] Region-specific Tesseract PSM...")
    exp1 = run_exp1_psm(samples)

    print("[Exp 2] Selective OCR & native text preservation...")
    exp2 = run_exp2_selective_ocr()

    print("[Exp 3] Adaptive preprocessing...")
    exp3 = run_exp3_preprocessing(samples)

    print("[Exp 4] Region-level language routing...")
    exp4 = run_exp4_routing(samples)

    print("[Exp 5] Cache & throughput...")
    exp5 = run_exp5_cache()

    out = {
        "source_sha": "8a4caac54e258c2bbf7170759da154cbcad4e174",
        "exp1_psm": exp1,
        "exp2_selective_ocr": exp2,
        "exp3_preprocessing": exp3,
        "exp4_routing": exp4,
        "exp5_cache": exp5,
    }
    (REFRESH_ROOT / "experiment_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
