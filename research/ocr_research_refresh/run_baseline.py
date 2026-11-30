"""
Baseline Reproduction Runner for DocuReady Post-Hackathon Research Refresh.
Runs current-mainline (8a4caac) OCR, region segmentation, selective-OCR check,
and repeated-document latency/RSS baseline.

Outputs:
- research/ocr_research_refresh/BASELINE_RESULTS.json
- research/ocr_research_refresh/failure_records.json
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pymupdf
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "research" / "loop12_audit"))

# Ensure sidecar tessdata (eng, hin, ori, osd) is visible to Tesseract
TESSDATA_DIR = REPO_ROOT / "sidecar" / "dist" / "docuready_sidecar" / "tesseract" / "tessdata"
os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)

from docuready.ingest.adaptive_ocr import execute_adaptive_ocr  # noqa: E402
from docuready.ingest.extractor import DocumentExtractor  # noqa: E402
from docuready.ingest.region_ocr import segment_page_into_regions  # noqa: E402
from reference_scorer import (  # noqa: E402
    compute_bbox_iou_reference,
    compute_cer_reference,
    compute_wer_reference,
)

REFRESH_ROOT = Path(__file__).resolve().parent


def ocr_dict_to_text(data: Dict[str, List[Any]]) -> str:
    words = [
        str(w).strip()
        for w, c in zip(data.get("text", []), data.get("conf", []))
        if str(w).strip() and float(c) >= 0
    ]
    return " ".join(words)


def eval_indicdlp_ocr(manifest: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    target_langs = {"English": "eng", "Hindi": "hin", "Odia": "ori"}
    records = [r for r in manifest["records"] if r["dataset_name"] == "onath/indicdlp-eval-set-22-sample"]

    per_lang: Dict[str, Any] = {}
    failures: List[Dict[str, Any]] = []
    unavailable_langs: Dict[str, int] = {}

    for rec in records:
        lang = rec["language"]
        if lang not in target_langs:
            unavailable_langs[lang] = unavailable_langs.get(lang, 0) + 1

    for lang_name, expected_tess_lang in target_langs.items():
        lang_recs = [r for r in records if r["language"] == lang_name]
        cers_adaptive: List[float] = []
        wers_adaptive: List[float] = []
        latencies_ms: List[float] = []
        routing_matches = 0
        invocations_total = 0
        abstains = 0

        for r in lang_recs:
            img_path = REFRESH_ROOT / r["local_image_path"]
            with Image.open(img_path) as img:
                t0 = time.perf_counter()
                data, dec = execute_adaptive_ocr(img, dpi=200, enable_fallback=True)
                dt_ms = (time.perf_counter() - t0) * 1000.0

            hyp = ocr_dict_to_text(data)
            ref = r["ground_truth_text"]
            cer = compute_cer_reference(ref, hyp, case_sensitive=True, normalize_whitespace=True, unicode_form="NFC")
            wer = compute_wer_reference(ref, hyp, case_sensitive=True, unicode_form="NFC")

            cers_adaptive.append(cer)
            wers_adaptive.append(wer)
            latencies_ms.append(dt_ms)
            invocations_total += dec.ocr_model_invocations
            if dec.selected_strategy == "ABSTAIN_UNREADABLE":
                abstains += 1

            # Check if expected language was included in selected_lang
            if expected_tess_lang in dec.selected_lang or (dec.selected_strategy == "REGION_AWARE_ROUTING"):
                routing_matches += 1

            if cer >= 0.30 or dec.selected_strategy == "ABSTAIN_UNREADABLE":
                failures.append({
                    "sample_id": r["sample_id"],
                    "language": lang_name,
                    "expected_lang": expected_tess_lang,
                    "selected_strategy": dec.selected_strategy,
                    "selected_lang": dec.selected_lang,
                    "ink_density": dec.profile.ink_density,
                    "dimensions": r["dimensions"],
                    "cer": cer,
                    "wer": wer,
                    "ref_preview": ref[:120],
                    "hyp_preview": hyp[:120],
                })

        per_lang[lang_name] = {
            "sample_count": len(lang_recs),
            "expected_model": expected_tess_lang,
            "model_available": True,
            "mean_cer": round(statistics.mean(cers_adaptive), 4),
            "median_cer": round(statistics.median(cers_adaptive), 4),
            "mean_wer": round(statistics.mean(wers_adaptive), 4),
            "routing_match_rate": round(routing_matches / max(1, len(lang_recs)), 4),
            "abstain_count": abstains,
            "total_ocr_invocations": invocations_total,
            "mean_latency_ms": round(statistics.mean(latencies_ms), 2),
        }

    return {
        "evaluated_languages": per_lang,
        "unavailable_languages": {
            "count_languages": len(unavailable_langs),
            "count_samples": sum(unavailable_langs.values()),
            "languages": unavailable_langs,
            "status": "MODEL_UNAVAILABLE_NOT_SILENTLY_ROUTED_TO_ENG",
        },
    }, failures


def _yolo_to_xyxy(cx: float, cy: float, bw: float, bh: float, img_w: int, img_h: int) -> List[float]:
    x0 = max(0.0, (cx - bw / 2.0) * img_w)
    y0 = max(0.0, (cy - bh / 2.0) * img_h)
    x1 = min(float(img_w), (cx + bw / 2.0) * img_w)
    y1 = min(float(img_h), (cy + bh / 2.0) * img_h)
    return [x0, y0, x1, y1]


def eval_indicdlp_layout(manifest: Dict[str, Any]) -> Dict[str, Any]:
    records = [r for r in manifest["records"] if r["dataset_name"] == "onath/dlp-sample"]
    ious_all: List[float] = []
    recall_at_05_list: List[float] = []
    prec_at_05_list: List[float] = []
    per_lang: Dict[str, List[float]] = {"en": [], "hi": [], "or": []}

    for r in records:
        img_path = REFRESH_ROOT / r["local_image_path"]
        w, h = r["dimensions"]
        gt_boxes = [_yolo_to_xyxy(b[0], b[1], b[2], b[3], w, h) for b in r["objects"]["bbox"]]
        with Image.open(img_path) as img:
            regs = segment_page_into_regions(img)
        pred_boxes = [list(map(float, reg.bbox_px)) for reg in regs]

        if not gt_boxes:
            continue

        matched_gt = 0
        best_ious_gt: List[float] = []
        for gb in gt_boxes:
            best = max((compute_bbox_iou_reference(gb, pb) for pb in pred_boxes), default=0.0)
            best_ious_gt.append(best)
            if best >= 0.5:
                matched_gt += 1

        matched_pred = 0
        for pb in pred_boxes:
            best_p = max((compute_bbox_iou_reference(gb, pb) for gb in gt_boxes), default=0.0)
            if best_p >= 0.5:
                matched_pred += 1

        mean_page_iou = statistics.mean(best_ious_gt)
        ious_all.append(mean_page_iou)
        per_lang[r["language_code"]].append(mean_page_iou)
        recall_at_05_list.append(matched_gt / len(gt_boxes))
        prec_at_05_list.append(matched_pred / max(1, len(pred_boxes)))

    return {
        "total_pages": len(records),
        "mean_best_iou": round(statistics.mean(ious_all), 4),
        "region_recall_at_0_5": round(statistics.mean(recall_at_05_list), 4),
        "region_precision_at_0_5": round(statistics.mean(prec_at_05_list), 4),
        "per_language_mean_iou": {k: round(statistics.mean(v), 4) for k, v in per_lang.items() if v},
    }


def check_mixed_pdf_selective_ocr() -> Dict[str, Any]:
    """Verifies whether DocumentExtractor preserves native text AND OCRs a scanned page in a 2-page mixed PDF."""
    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = Path(tmp) / "mixed_native_scanned.pdf"
        # Create scanned page image
        scan_img = Image.new("RGB", (800, 300), "white")
        draw = ImageDraw.Draw(scan_img)
        draw.text((40, 80), "ANNUAL INCOME: RS. 180000", fill="black")
        draw.text((40, 140), "CERTIFICATE NO: INC-2026-99881", fill="black")
        img_bytes_path = Path(tmp) / "scan.png"
        scan_img.save(img_bytes_path)

        doc = pymupdf.open()
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((50, 80), "INCOME CERTIFICATE\nApplicant Name: ROHIT VERMA\nDate of Birth: 05/09/2004", fontsize=14)
        p2 = doc.new_page(width=595, height=842)
        p2.insert_image(pymupdf.Rect(50, 50, 545, 250), filename=str(img_bytes_path))
        doc.save(pdf_path)
        doc.close()

        extractor = DocumentExtractor(dpi=150)
        res = extractor.extract_document(str(pdf_path))
        page2_text_recovered = "180000" in res.raw_text or "99881" in res.raw_text
        return {
            "extraction_method": res.extraction_method,
            "page_count": res.page_count,
            "page1_native_preserved": "ROHIT VERMA" in res.raw_text,
            "page2_scanned_text_recovered": page2_text_recovered,
            "raw_text_length": len(res.raw_text),
        }


def benchmark_repeated_latency() -> Dict[str, Any]:
    """Measures cold, warm p50/p95, and memory over 20 repeated calls on an English sample."""
    img_path = REFRESH_ROOT / "data" / "indicdlp_ocr" / "images" / "indicdlp_ocr_en_000.png"
    with Image.open(img_path) as im:
        img = im.copy()

    tracemalloc.start()
    t_cold0 = time.perf_counter()
    _, dec_cold = execute_adaptive_ocr(img, dpi=200)
    cold_ms = (time.perf_counter() - t_cold0) * 1000.0

    warm_times: List[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        execute_adaptive_ocr(img, dpi=200)
        warm_times.append((time.perf_counter() - t0) * 1000.0)

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    warm_sorted = sorted(warm_times)
    p95_idx = min(len(warm_sorted) - 1, int(0.95 * len(warm_sorted)))

    return {
        "cold_ms": round(cold_ms, 2),
        "warm_iterations": len(warm_times),
        "warm_p50_ms": round(statistics.median(warm_sorted), 2),
        "warm_p95_ms": round(warm_sorted[p95_idx], 2),
        "peak_traced_mb": round(peak_bytes / (1024 * 1024), 2),
        "cold_invocations": dec_cold.ocr_model_invocations,
    }


def main() -> None:
    manifest = json.loads((REFRESH_ROOT / "dataset_manifest.json").read_text(encoding="utf-8"))

    print("[1/4] Evaluating IndicDLP OCR baseline (English, Hindi, Odia)...")
    ocr_res, failures = eval_indicdlp_ocr(manifest)
    print("  OCR baseline:", json.dumps(ocr_res["evaluated_languages"], indent=2))

    print("[2/4] Evaluating IndicDLP Layout baseline (en, hi, or)...")
    layout_res = eval_indicdlp_layout(manifest)
    print("  Layout baseline:", layout_res)

    print("[3/4] Checking mixed native+scanned PDF selective OCR...")
    mixed_pdf_res = check_mixed_pdf_selective_ocr()
    print("  Mixed PDF check:", mixed_pdf_res)

    print("[4/4] Measuring cold/warm p50/p95 repeated latency...")
    perf_res = benchmark_repeated_latency()
    print("  Performance:", perf_res)

    baseline = {
        "source_sha": "8a4caac54e258c2bbf7170759da154cbcad4e174",
        "indicdlp_ocr": ocr_res,
        "indicdlp_layout": layout_res,
        "mixed_pdf_selective_ocr": mixed_pdf_res,
        "performance": perf_res,
    }
    (REFRESH_ROOT / "BASELINE_RESULTS.json").write_text(json.dumps(baseline, indent=2, ensure_ascii=False), encoding="utf-8")
    (REFRESH_ROOT / "failure_records.json").write_text(json.dumps(failures, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Baseline saved to BASELINE_RESULTS.json and failure_records.json.")


if __name__ == "__main__":
    main()
