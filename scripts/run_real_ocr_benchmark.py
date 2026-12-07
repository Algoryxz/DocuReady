"""Run OCR accuracy benchmark on an owner-supplied real-world paired corpus.

Reads an external corpus directory and ground-truth JSON (using document_id,
expected_text, expected_fields, language, source, and license), evaluates real
documents, and emits a clearly labeled EXTERNAL_REAL_CORPUS_BENCHMARK report
separate from synthetic Loop 11/12 results.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from docuready.domain.models import DocumentType
from docuready.ingest.extractor import DocumentExtractor
from research.loop12_audit.reference_scorer import compute_cer_reference, compute_wer_reference
from scripts.generate_real_ocr_provenance import _resolve_corpus_file, build_real_provenance


def _coerce_doc_type(raw_doc_type: str) -> DocumentType | None:
    try:
        return DocumentType(raw_doc_type)
    except ValueError:
        return None


def evaluate_real_corpus(
    corpus_dir: Path,
    gt_path: Path,
    extractor: DocumentExtractor | None = None,
) -> Dict[str, Any]:
    provenance = build_real_provenance(corpus_dir, gt_path)
    doc_extractor = extractor or DocumentExtractor()

    per_document: List[Dict[str, Any]] = []
    by_lang: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    degraded: List[str] = []

    for rec in provenance["records"]:
        doc_id = rec["document_id"]
        lang = rec["language"]
        input_path = _resolve_corpus_file(corpus_dir, rec["relative_path"])
        gt_rec = rec["ground_truth_record"]
        expected_text = gt_rec["expected_text"]
        expected_fields = gt_rec["expected_fields"]

        extracted = doc_extractor.extract_document(
            str(input_path),
            expected_type=_coerce_doc_type(rec["doc_type"]),
            ocr_langs=[lang],
        )
        hyp_text = extracted.raw_text or ""
        cer = compute_cer_reference(expected_text, hyp_text) if expected_text else 0.0
        wer = compute_wer_reference(expected_text, hyp_text) if expected_text else 0.0

        matched_fields = 0
        for field_key, field_val in expected_fields.items():
            ext_field = extracted.fields.get(field_key)
            ext_val = str(ext_field.normalized_value or ext_field.raw_value or "") if ext_field else ""
            if str(field_val).strip().lower() in ext_val.strip().lower() or str(field_val).strip().lower() in hyp_text.lower():
                matched_fields += 1
        field_acc = round(matched_fields / len(expected_fields), 4) if expected_fields else 1.0

        entry = {
            "document_id": doc_id,
            "language": lang,
            "doc_type": rec["doc_type"],
            "sha256": rec["sha256"],
            "status": extracted.status,
            "cer": cer,
            "wer": wer,
            "field_accuracy": field_acc,
        }
        per_document.append(entry)
        by_lang[lang].append(entry)
        if extracted.status in ("UNREADABLE", "CORRUPTED") or cer > 0.25:
            degraded.append(doc_id)

    def _agg(items: List[Dict[str, Any]]) -> Dict[str, Any]:
        n = len(items)
        return {
            "count": n,
            "mean_cer": round(sum(i["cer"] for i in items) / n, 4) if n else 0.0,
            "mean_wer": round(sum(i["wer"] for i in items) / n, 4) if n else 0.0,
            "mean_field_accuracy": round(sum(i["field_accuracy"] for i in items) / n, 4) if n else 0.0,
        }

    return {
        "benchmark_kind": "EXTERNAL_REAL_CORPUS_BENCHMARK",
        "synthetic_corpus_used": False,
        "thresholds_ratified": False,
        "provenance": {
            "corpus_dir": provenance["corpus_dir"],
            "ground_truth_manifest": provenance["ground_truth_manifest"],
            "document_count": provenance["document_count"],
        },
        "aggregate": _agg(per_document),
        "per_language": {lang: _agg(items) for lang, items in sorted(by_lang.items())},
        "degraded_or_failed_documents": degraded,
        "documents": per_document,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate OCR accuracy on an owner-supplied real-world paired corpus."
    )
    parser.add_argument("--corpus-dir", required=True, type=Path, help="Root directory of real input documents.")
    parser.add_argument("--ground-truth", required=True, type=Path, help="Path to ground-truth JSON array.")
    parser.add_argument("--output", required=True, type=Path, help="Output path for real-corpus benchmark JSON.")
    parser.add_argument(
        "--provenance-output",
        type=Path,
        default=None,
        help="Optional output path to also write the real-corpus provenance manifest.",
    )
    args = parser.parse_args(argv)

    if args.provenance_output is not None:
        prov = build_real_provenance(args.corpus_dir, args.ground_truth)
        args.provenance_output.parent.mkdir(parents=True, exist_ok=True)
        args.provenance_output.write_text(json.dumps(prov, indent=2, ensure_ascii=False), encoding="utf-8")

    report = evaluate_real_corpus(args.corpus_dir, args.ground_truth)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Evaluated {report['aggregate']['count']} real-corpus documents -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
