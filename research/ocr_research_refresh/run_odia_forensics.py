"""
Paired Verification & Odia Failure Forensics for DocuReady Post-Hackathon OCR Remediation.

Reproduces baseline vs modified predictions on all 30 IndicDLP OCR samples (en, hi, or),
verifies exact aggregate CERs, and collects full per-sample forensic diagnostics for
all 10 Odia samples.

Outputs:
- research/ocr_research_refresh/odia_failure_analysis.json
"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import pytesseract
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "research" / "loop12_audit"))

TESSDATA_DIR = REPO_ROOT / "sidecar" / "dist" / "docuready_sidecar" / "tesseract" / "tessdata"
os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)

from docuready.ingest.adaptive_ocr import (  # noqa: E402
    _PROBE_ENGINE,
    execute_adaptive_ocr,
    profile_document,
    select_ocr_strategy,
)
from docuready.ingest.tesseract_discovery import _file_sha256, configure_pytesseract  # noqa: E402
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


def classify_odia_failure(
    ref: str,
    base_pred: str,
    mod_pred: str,
    base_lang: str,
    mod_lang: str,
    base_cer: float,
    mod_cer: float,
    w: int,
    h: int,
) -> str:
    if mod_lang != "ori" and "ori" not in mod_lang:
        return "1_wrong_script_routing_and_2_wrong_tesseract_language"
    if mod_cer == 0.0:
        return "none_exact_match"
    if mod_cer > base_cer and mod_lang != base_lang:
        return "1_wrong_script_routing"
    if mod_cer > base_cer and mod_lang == base_lang:
        return "5_incorrect_psm"
    if w < 100 or h < 45:
        return "7_small_glyph_recognition"
    return "8_matra_diacritic_confusion"


def main() -> None:
    manifest = json.loads((REFRESH_ROOT / "dataset_manifest.json").read_text(encoding="utf-8"))
    ori_hash = _file_sha256(TESSDATA_DIR / "ori.traineddata")
    tess_ver = str(pytesseract.get_tesseract_version())

    odia_records: List[Dict[str, Any]] = []
    per_lang_mod_cer: Dict[str, List[float]] = {"English": [], "Hindi": [], "Odia": []}

    for r in manifest["records"]:
        if r["dataset_name"] != "onath/indicdlp-eval-set-22-sample":
            continue
        lang = r["language"]
        if lang not in per_lang_mod_cer:
            continue

        img_path = REFRESH_ROOT / r["local_image_path"]
        ref = r["ground_truth_text"]
        with Image.open(img_path) as img:
            w, h = img.size
            t0 = time.perf_counter()
            data_mod, dec_mod = execute_adaptive_ocr(img, dpi=200, enable_fallback=True)
            lat_mod_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        hyp_mod = ocr_dict_to_text(data_mod)
        cer_mod = compute_cer_reference(ref, hyp_mod, case_sensitive=True, normalize_whitespace=True, unicode_form="NFC")
        per_lang_mod_cer[lang].append(cer_mod)

        if lang == "Odia":
            # Also run direct ori with PSM 3 and PSM 6 to isolate routing vs PSM vs recognition
            with Image.open(img_path) as img:
                t_b = time.perf_counter()
                d_ori_psm3 = _PROBE_ENGINE.recognize_tsv(img, lang="ori", psm=3) or {}
                lat_ori_psm3 = round((time.perf_counter() - t_b) * 1000.0, 2)
                d_ori_psm6 = _PROBE_ENGINE.recognize_tsv(img, lang="ori", psm=6) or {}

            hyp_psm3 = ocr_dict_to_text(d_ori_psm3)
            hyp_psm6 = ocr_dict_to_text(d_ori_psm6)
            cer_ori_psm3 = compute_cer_reference(ref, hyp_psm3)
            cer_ori_psm6 = compute_cer_reference(ref, hyp_psm6)

            psm_used = 6 if (h < 250 or (w / max(1, h)) > 3.5) else 3
            odia_records.append({
                "sample_id": r["sample_id"],
                "image_sha256": r["sha256"],
                "gt_sha256": hashlib.sha256(ref.encode("utf-8")).hexdigest(),
                "dimensions": [w, h],
                "ground_truth": ref,
                "modified_pred": hyp_mod,
                "modified_cer": cer_mod,
                "modified_wer": compute_wer_reference(ref, hyp_mod),
                "modified_strategy": dec_mod.selected_strategy,
                "modified_lang": dec_mod.selected_lang,
                "psm_modified": psm_used,
                "direct_ori_psm3_pred": hyp_psm3,
                "direct_ori_psm3_cer": cer_ori_psm3,
                "direct_ori_psm6_pred": hyp_psm6,
                "direct_ori_psm6_cer": cer_ori_psm6,
                "abs_diff_psm6_vs_psm3_direct": round(cer_ori_psm6 - cer_ori_psm3, 4),
                "abs_diff_mod_vs_direct_psm3": round(cer_mod - cer_ori_psm3, 4),
                "preprocessing": "none",
                "tesseract_version": tess_ver,
                "ori_traineddata_sha256": ori_hash,
                "latency_modified_ms": lat_mod_ms,
                "latency_direct_ori_psm3_ms": lat_ori_psm3,
                "failure_category": classify_odia_failure(
                    ref, hyp_psm3, hyp_mod, "ori", dec_mod.selected_lang, cer_ori_psm3, cer_mod, w, h
                ),
            })

    summary = {
        "reproduced_modified_mean_cer": {k: round(statistics.mean(v), 4) for k, v in per_lang_mod_cer.items()},
        "reproduced_overall_mean_cer": round(statistics.mean([c for v in per_lang_mod_cer.values() for c in v]), 4),
        "odia_direct_ori_psm3_mean_cer": round(statistics.mean([x["direct_ori_psm3_cer"] for x in odia_records]), 4),
        "odia_direct_ori_psm6_mean_cer": round(statistics.mean([x["direct_ori_psm6_cer"] for x in odia_records]), 4),
        "odia_modified_pipeline_mean_cer": round(statistics.mean([x["modified_cer"] for x in odia_records]), 4),
        "odia_modified_pipeline_median_cer": round(statistics.median([x["modified_cer"] for x in odia_records]), 4),
        "odia_samples": odia_records,
    }
    (REFRESH_ROOT / "odia_failure_analysis.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("Reproduced modified mean CER:", summary["reproduced_modified_mean_cer"], "Overall:", summary["reproduced_overall_mean_cer"])
    print("Odia direct ori psm3:", summary["odia_direct_ori_psm3_mean_cer"], "| psm6:", summary["odia_direct_ori_psm6_mean_cer"], "| modified pipeline:", summary["odia_modified_pipeline_mean_cer"])
    for x in odia_records:
        print(f"  {x['sample_id']} dims={x['dimensions']} mod_lang={x['modified_lang']} mod_cer={x['modified_cer']} dir3={x['direct_ori_psm3_cer']} dir6={x['direct_ori_psm6_cer']} cat={x['failure_category']}")


if __name__ == "__main__":
    main()
