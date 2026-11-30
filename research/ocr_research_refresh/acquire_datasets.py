"""
Reproducible Dataset Acquisition & Governance Script for DocuReady Post-Hackathon Research Refresh.

Acquires:
1. PureDocBench metadata + deterministic 100-page stratified split manifest (full 37.6 GB split tar
   is NOT downloaded; image acquisition is recorded as BLOCKED_ON_37GB_ARCHIVE_PACKAGING).
2. IndicDLP OCR evaluation sample (`onath/indicdlp-eval-set-22-sample`, pinned SHA).
3. IndicDLP Layout sample (`onath/dlp-sample`, pinned SHA, `en`/`hi`/`or` validation+test splits).
4. Odia OCR benchmark (`Iftesha/odia-ocr-benchmark`) is EXCLUDED / HELD pending upstream provenance.

Produces:
- research/ocr_research_refresh/dataset_manifest.json
- research/ocr_research_refresh/SHA256SUMS.txt
- research/ocr_research_refresh/split_manifest.json
- research/ocr_research_refresh/DATASET_PROVENANCE.md
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import random
import re
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

PUREDOCBENCH_REPO = "zhihengli-casia/puredocbench"
PUREDOCBENCH_SHA = "a062ddb8ac38909b9817ac9df735572b6da454f1"

INDICDLP_OCR_REPO = "onath/indicdlp-eval-set-22-sample"
INDICDLP_OCR_SHA = "a290507d248c6fab61fcf64bbd9f7a7f3c3384f7"

INDICDLP_LAYOUT_REPO = "onath/dlp-sample"
INDICDLP_LAYOUT_SHA = "a8453c6fb8fc1284215c9d306db7cdb2434e24a5"

ODIA_HOLD_REPO = "Iftesha/odia-ocr-benchmark"
ODIA_HOLD_SHA = "d606d39014698dfd1d1a2b609a64c17a5f469ee2"

LANG_SCRIPT_MAP = {
    "Assamese": ("as", "BENGALI"),
    "Bengali": ("bn", "BENGALI"),
    "Bodo": ("brx", "DEVANAGARI"),
    "Dogri": ("doi", "DEVANAGARI"),
    "English": ("en", "LATIN"),
    "Gujarati": ("gu", "GUJARATI"),
    "Hindi": ("hi", "DEVANAGARI"),
    "Kannada": ("kn", "KANNADA"),
    "Kashmiri": ("ks", "ARABIC"),
    "Konkani": ("gom", "DEVANAGARI"),
    "Maithili": ("mai", "DEVANAGARI"),
    "Malayalam": ("ml", "MALAYALAM"),
    "Manipuri": ("mni", "BENGALI"),
    "Marathi": ("mr", "DEVANAGARI"),
    "Nepali": ("ne", "DEVANAGARI"),
    "Odia": ("or", "ODIA"),
    "Punjabi": ("pa", "GURMUKHI"),
    "Sanskrit": ("sa", "DEVANAGARI"),
    "Santhali": ("sat", "OL_CHIKI"),
    "Sindhi": ("sd", "ARABIC"),
    "Tamil": ("ta", "TAMIL"),
    "Telugu": ("te", "TELUGU"),
    "Urdu": ("ur", "ARABIC"),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def download_file(url: str, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    req = urllib.request.Request(url, headers={"User-Agent": "DocuReady-Research/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    dst.write_bytes(data)
    return dst


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "DocuReady-Research/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_pii_basic(text: str) -> List[str]:
    flags: List[str] = []
    if re.search(r"\b\d{4}\s?\d{4}\s?\d{4}\b", text):
        flags.append("12_digit_aadhaar_like")
    if re.search(r"\b[A-Z]{5}\d{4}[A-Z]\b", text):
        flags.append("pan_like")
    if re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text):
        flags.append("email_like")
    return flags


def acquire_puredocbench_meta() -> Dict[str, Any]:
    meta_dir = DATA_DIR / "puredocbench_meta"
    files = ["LICENSE", "DATASET_CARD.md", "SHA256SUMS.txt", "README_FULL_DATASET_PARTS.txt", "release_manifest_candidate_1475.csv"]
    downloaded = {}
    for fname in files:
        url = f"https://huggingface.co/datasets/{PUREDOCBENCH_REPO}/raw/{PUREDOCBENCH_SHA}/{fname}"
        p = download_file(url, meta_dir / fname)
        downloaded[fname] = {"path": str(p.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256_file(p), "size": p.stat().st_size}

    # Build deterministic 100-page stratified split from release_manifest_candidate_1475.csv
    rows: List[Dict[str, str]] = []
    with (meta_dir / "release_manifest_candidate_1475.csv").open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)

    by_domain: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_domain[r["category"]].append(r)

    rng = random.Random(20261130)
    selected: List[Dict[str, str]] = []
    domains = sorted(by_domain.keys())
    per_domain = 100 // len(domains)  # 10 per domain across 10 domains = 100
    for dom in domains:
        pool = sorted(by_domain[dom], key=lambda x: x["page_id"])
        rng.shuffle(pool)
        selected.extend(pool[:per_domain])

    rng.shuffle(selected)
    dev_pages = selected[:60]
    val_pages = selected[60:80]
    chal_pages = selected[80:100]

    split_manifest = {
        "dataset": PUREDOCBENCH_REPO,
        "revision": PUREDOCBENCH_SHA,
        "status": "BLOCKED_ON_37GB_ARCHIVE_PACKAGING",
        "blocker_reason": (
            "All 4,425 images are packed inside pdb_full.tar.part-000..009 (37.6 GB total, ~4.09 GB/part); "
            "individual page/track images are not exposed for selective HF retrieval within the 4 GB budget."
        ),
        "seed": 20261130,
        "total_source_pages_in_manifest": len(rows),
        "selected_target_pages": len(selected),
        "splits": {
            "DEVELOPMENT": [r["page_id"] for r in dev_pages],
            "VALIDATION": [r["page_id"] for r in val_pages],
            "SEALED_CHALLENGE": [r["page_id"] for r in chal_pages],
        },
        "domain_counts": {d: sum(1 for r in selected if r["category"] == d) for d in domains},
    }
    (ROOT / "split_manifest.json").write_text(json.dumps(split_manifest, indent=2), encoding="utf-8")
    return {"downloaded": downloaded, "split_manifest": split_manifest}


def acquire_indicdlp_ocr(manifest_records: List[Dict[str, Any]], sha_lines: List[str]) -> Dict[str, Any]:
    out_dir = DATA_DIR / "indicdlp_ocr"
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    repo_info = fetch_json(f"https://huggingface.co/api/datasets/{INDICDLP_OCR_REPO}/tree/{INDICDLP_OCR_SHA}/data")
    parquet_files = [it["path"] for it in repo_info if it["path"].endswith(".parquet")]

    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    lang_counts: Dict[str, int] = {}
    pii_hits: List[Dict[str, Any]] = []
    rows_meta: List[Dict[str, Any]] = []

    for rel_path in sorted(parquet_files):
        url = f"https://huggingface.co/datasets/{INDICDLP_OCR_REPO}/resolve/{INDICDLP_OCR_SHA}/{rel_path}"
        local_pq = download_file(url, out_dir / "parquet" / Path(rel_path).name)
        sha_lines.append(f"{sha256_file(local_pq)}  {local_pq.relative_to(ROOT).as_posix()}")

        lang_name = Path(rel_path).name.split("-")[0]
        lang_code, script = LANG_SCRIPT_MAP.get(lang_name, (lang_name.lower()[:3], "UNKNOWN"))

        df = pd.read_parquet(local_pq)
        lang_counts[lang_name] = len(df)

        for idx, row in df.iterrows():
            img_obj = row["image"]
            img_bytes = img_obj["bytes"] if isinstance(img_obj, dict) else img_obj
            pil_img = Image.open(io.BytesIO(img_bytes))
            w, h = pil_img.size
            pil_img.close()

            orig_name = str(row.get("image_name", f"{lang_code}_{idx:03d}.png"))
            sample_id = f"indicdlp_ocr_{lang_code}_{idx:03d}"
            img_path = img_dir / f"{sample_id}.png"
            img_path.write_bytes(img_bytes)

            gt_text = str(row["text"])
            pii = check_pii_basic(gt_text)
            if pii:
                pii_hits.append({"sample_id": sample_id, "flags": pii})

            rec = {
                "sample_id": sample_id,
                "dataset_name": INDICDLP_OCR_REPO,
                "dataset_revision": INDICDLP_OCR_SHA,
                "original_source_url": url,
                "download_timestamp": ts,
                "original_relative_file_path": f"{rel_path}::{orig_name}",
                "sha256": sha256_bytes(img_bytes),
                "file_size": len(img_bytes),
                "dimensions": [w, h],
                "language": lang_name,
                "language_code": lang_code,
                "script": script,
                "document_domain": "indicdlp_cropped_text_block",
                "document_layout_type": "cropped_text_block",
                "degradation_track": "real_scanned_cropped_block",
                "ground_truth_source": "IndicDLP block-level transcription",
                "annotation_methodology": "Human/curated block-level transcription from IndicDLP",
                "licence": "CC BY 4.0",
                "attribution": "onath/indicdlp-eval-set-22-sample (CC BY 4.0)",
                "split": "EXTERNAL_EVAL_PILOT",
                "provenance": f"hf://{INDICDLP_OCR_REPO}@{INDICDLP_OCR_SHA}/{rel_path}",
                "known_limitations": "10 samples per language; cropped blocks only; not for training or parameter tuning.",
                "local_image_path": img_path.relative_to(ROOT).as_posix(),
                "ground_truth_text": gt_text,
                "pii_flags": pii,
            }
            manifest_records.append(rec)
            rows_meta.append({"sample_id": sample_id, "language": lang_name, "language_code": lang_code, "script": script})

    return {"total_samples": len(rows_meta), "languages": lang_counts, "pii_hits": pii_hits}


def acquire_indicdlp_layout(manifest_records: List[Dict[str, Any]], sha_lines: List[str]) -> Dict[str, Any]:
    out_dir = DATA_DIR / "indicdlp_layout"
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    tree = fetch_json(f"https://huggingface.co/api/datasets/{INDICDLP_LAYOUT_REPO}/tree/{INDICDLP_LAYOUT_SHA}/data")
    target_dirs = sorted([it["path"] for it in tree if it["path"].split("/")[1].startswith(("en-", "hi-", "or-"))])

    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    split_counts: Dict[str, int] = defaultdict(int)
    lang_counts: Dict[str, int] = defaultdict(int)
    total_bytes = 0

    for d_path in target_dirs:
        files = fetch_json(f"https://huggingface.co/api/datasets/{INDICDLP_LAYOUT_REPO}/tree/{INDICDLP_LAYOUT_SHA}/{d_path}")
        for f_info in files:
            fpath = f_info["path"]
            fname = Path(fpath).name
            if not (fname.startswith("validation-") or fname.startswith("test-")):
                continue
            split_name = "VALIDATION" if fname.startswith("validation-") else "TEST"
            cfg_name = d_path.split("/")[1]
            url = f"https://huggingface.co/datasets/{INDICDLP_LAYOUT_REPO}/resolve/{INDICDLP_LAYOUT_SHA}/{fpath}"
            local_pq = download_file(url, out_dir / "parquet" / cfg_name / fname)
            total_bytes += local_pq.stat().st_size
            sha_lines.append(f"{sha256_file(local_pq)}  {local_pq.relative_to(ROOT).as_posix()}")

            df = pd.read_parquet(local_pq)
            for idx, row in df.iterrows():
                img_obj = row["image"]
                img_bytes = img_obj["bytes"] if isinstance(img_obj, dict) else img_obj
                w = int(row["width"])
                h = int(row["height"])
                lcode = str(row["language_code"])
                lang = str(row["language"])
                dom = str(row["domain"])
                dcode = str(row["domain_code"])
                objs = row["objects"]
                labels = list(objs["label"]) if isinstance(objs, dict) else []
                bboxes = [list(map(float, b)) for b in objs["bbox"]] if isinstance(objs, dict) else []

                sample_id = f"dlp_layout_{cfg_name}_{split_name.lower()}_{idx:03d}"
                img_path = img_dir / f"{sample_id}.png"
                img_path.write_bytes(img_bytes)

                split_counts[split_name] += 1
                lang_counts[lcode] += 1

                rec = {
                    "sample_id": sample_id,
                    "dataset_name": INDICDLP_LAYOUT_REPO,
                    "dataset_revision": INDICDLP_LAYOUT_SHA,
                    "original_source_url": url,
                    "download_timestamp": ts,
                    "original_relative_file_path": f"{fpath}::{row['file_name']}",
                    "sha256": sha256_bytes(img_bytes),
                    "file_size": len(img_bytes),
                    "dimensions": [w, h],
                    "language": lang,
                    "language_code": lcode,
                    "script": {"en": "LATIN", "hi": "DEVANAGARI", "or": "ODIA"}.get(lcode, "UNKNOWN"),
                    "document_domain": dom,
                    "document_layout_type": f"layout_{dcode}",
                    "degradation_track": "real_document_page",
                    "ground_truth_source": "IndicDLP layout bounding-box annotations",
                    "annotation_methodology": "42-class document layout object detection annotations",
                    "licence": "CC BY 4.0",
                    "attribution": "onath/dlp-sample (CC BY 4.0)",
                    "split": split_name,
                    "provenance": f"hf://{INDICDLP_LAYOUT_REPO}@{INDICDLP_LAYOUT_SHA}/{fpath}",
                    "known_limitations": "Layout bounding boxes only; no OCR text transcription field.",
                    "local_image_path": img_path.relative_to(ROOT).as_posix(),
                    "objects": {"label": labels, "bbox": bboxes},
                }
                manifest_records.append(rec)

    return {
        "configs_selected": len(target_dirs),
        "split_counts": dict(split_counts),
        "language_counts": dict(lang_counts),
        "parquet_bytes": total_bytes,
    }


def main() -> None:
    manifest_records: List[Dict[str, Any]] = []
    sha_lines: List[str] = []

    print("[1/3] Fetching PureDocBench metadata & creating stratified split manifest...")
    pdb_info = acquire_puredocbench_meta()
    print("  PureDocBench status:", pdb_info["split_manifest"]["status"])

    print("[2/3] Acquiring IndicDLP OCR evaluation sample (23 languages)...")
    ocr_info = acquire_indicdlp_ocr(manifest_records, sha_lines)
    print("  IndicDLP OCR samples:", ocr_info["total_samples"], "| PII flags:", len(ocr_info["pii_hits"]))

    print("[3/3] Acquiring IndicDLP Layout sample (en, hi, or; validation+test)...")
    layout_info = acquire_indicdlp_layout(manifest_records, sha_lines)
    print("  IndicDLP Layout:", layout_info)

    (ROOT / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "puredocbench_status": pdb_info["split_manifest"]["status"],
                "indicdlp_ocr_summary": ocr_info,
                "indicdlp_layout_summary": layout_info,
                "odia_benchmark_status": "HOLD_EXCLUDED_UNVERIFIED_UPSTREAM_PROVENANCE",
                "records": manifest_records,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    (ROOT / "SHA256SUMS.txt").write_text("\n".join(sorted(set(sha_lines))) + "\n", encoding="utf-8")
    print("Done! Manifest and SHA256SUMS.txt written.")


if __name__ == "__main__":
    main()
