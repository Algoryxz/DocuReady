"""Run OCR accuracy benchmark on an owner-supplied real-world paired corpus.

Reads an external corpus directory and ground-truth JSON (using document_id,
expected_text, expected_fields, language, source, and license), forces the OCR
extraction route (rasterizing PDFs so native vector text layers cannot be
scored as OCR accuracy), and emits a clearly labeled
EXTERNAL_REAL_CORPUS_BENCHMARK report separate from synthetic Loop 11/12 data.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

import pymupdf

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from docuready.domain.enums import ExtractionMethod
from docuready.domain.models import DocumentType, ExtractedDocument, ExtractedField
from docuready.ingest.extractor import DocumentExtractor
from docuready.normalize.normalizer import (
    normalize_cert_number,
    normalize_income,
    parse_and_normalize_date,
)
from research.loop12_audit.reference_scorer import compute_cer_reference, compute_wer_reference
from scripts.generate_real_ocr_provenance import _resolve_corpus_file, build_real_provenance

_SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def _coerce_doc_type(raw_doc_type: str) -> DocumentType | None:
    try:
        return DocumentType(raw_doc_type)
    except ValueError:
        return None


def _normalize_text_token(value: Any) -> str:
    return " ".join(str(value).strip().casefold().split())


def _fields_match(field_key: str, expected_val: Any, extracted_field: ExtractedField | None) -> bool:
    """Compare expected field against the corresponding extracted field using field-specific normalization."""
    if extracted_field is None:
        return False

    ext_candidate = extracted_field.normalized_value if extracted_field.normalized_value is not None else extracted_field.raw_value
    if ext_candidate is None:
        return False

    key_lower = field_key.strip().lower()
    if key_lower in ("annual_income", "income"):
        exp_num = normalize_income(expected_val)
        ext_num = normalize_income(ext_candidate)
        if exp_num is not None and ext_num is not None:
            return exp_num == ext_num
        return False

    if key_lower in ("dob", "issue_date", "date_of_birth"):
        exp_date, _, _ = parse_and_normalize_date(expected_val)
        ext_date, _, _ = parse_and_normalize_date(ext_candidate)
        if exp_date is not None and ext_date is not None:
            return exp_date == ext_date
        return False

    if "cert" in key_lower and ("no" in key_lower or "num" in key_lower):
        exp_cert = normalize_cert_number(str(expected_val))
        ext_cert = normalize_cert_number(str(ext_candidate))
        return bool(exp_cert) and exp_cert == ext_cert

    return _normalize_text_token(expected_val) == _normalize_text_token(ext_candidate)


def _extract_via_ocr_route(
    input_path: Path,
    doc_extractor: DocumentExtractor,
    doc_type: DocumentType | None,
    lang: str,
) -> ExtractedDocument:
    """Run extraction strictly via OCR/image inputs so native PDF text layers are never scored as OCR."""
    ext = input_path.suffix.lower()
    if ext not in _SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported input format {ext!r} for {input_path.name}; supported: {sorted(_SUPPORTED_EXTENSIONS)}"
        )

    if ext != ".pdf":
        extracted = doc_extractor.extract_document(
            str(input_path),
            expected_type=doc_type,
            ocr_langs=[lang],
        )
        if extracted.extraction_method == ExtractionMethod.NATIVE_VECTOR.value:
            raise RuntimeError(f"OCR benchmark received NATIVE_VECTOR route for image {input_path.name}")
        return extracted

    # Rasterize every PDF page to PNG so DocumentExtractor cannot use NATIVE_VECTOR.
    with tempfile.TemporaryDirectory() as tmp_dir:
        page_texts: List[str] = []
        merged_fields: Dict[str, ExtractedField] = {}
        last_method = ExtractionMethod.LOCAL_OCR.value
        page_statuses: List[str] = []

        try:
            with pymupdf.open(str(input_path)) as pdf_doc:
                if len(pdf_doc) == 0:
                    return ExtractedDocument(
                        doc_type=doc_type or DocumentType.APPLICATION_FORM,
                        file_path=str(input_path),
                        raw_text="",
                        status="UNREADABLE",
                        extraction_method=ExtractionMethod.UNEXTRACTED.value,
                    )
                for idx, page in enumerate(pdf_doc):
                    pix = page.get_pixmap(dpi=300)
                    page_png = Path(tmp_dir) / f"page_{idx + 1}.png"
                    pix.save(str(page_png))
                    page_res = doc_extractor.extract_document(
                        str(page_png),
                        expected_type=doc_type,
                        ocr_langs=[lang],
                    )
                    if page_res.extraction_method == ExtractionMethod.NATIVE_VECTOR.value:
                        raise RuntimeError(f"OCR benchmark received NATIVE_VECTOR route for rasterized {page_png.name}")
                    last_method = page_res.extraction_method or ExtractionMethod.LOCAL_OCR.value
                    page_statuses.append(page_res.status)
                    if page_res.raw_text:
                        page_texts.append(page_res.raw_text)
                    for k, v in page_res.fields.items():
                        merged_fields.setdefault(k, v)
        except RuntimeError as exc:
            if "NATIVE_VECTOR" in str(exc):
                raise
            return ExtractedDocument(
                doc_type=doc_type or DocumentType.APPLICATION_FORM,
                file_path=str(input_path),
                raw_text="",
                status="CORRUPTED",
                extraction_method=ExtractionMethod.UNEXTRACTED.value,
            )
        except Exception:
            return ExtractedDocument(
                doc_type=doc_type or DocumentType.APPLICATION_FORM,
                file_path=str(input_path),
                raw_text="",
                status="CORRUPTED",
                extraction_method=ExtractionMethod.UNEXTRACTED.value,
            )

        if "CORRUPTED" in page_statuses:
            agg_status = "CORRUPTED"
        elif "UNREADABLE" in page_statuses:
            agg_status = "UNREADABLE"
        else:
            agg_status = page_statuses[-1] if page_statuses else "EXTRACTED"

        return ExtractedDocument(
            doc_type=doc_type or DocumentType.APPLICATION_FORM,
            file_path=str(input_path),
            raw_text="\n".join(page_texts),
            fields=merged_fields,
            status=agg_status,
            extraction_method=last_method,
        )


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

        extracted = _extract_via_ocr_route(
            input_path=input_path,
            doc_extractor=doc_extractor,
            doc_type=_coerce_doc_type(rec["doc_type"]),
            lang=lang,
        )
        hyp_text = extracted.raw_text or ""
        cer = compute_cer_reference(expected_text, hyp_text)
        wer = compute_wer_reference(expected_text, hyp_text)

        matched_fields = 0
        raw_text_present = 0
        for field_key, field_val in expected_fields.items():
            if _fields_match(field_key, field_val, extracted.fields.get(field_key)):
                matched_fields += 1
            if _normalize_text_token(field_val) in _normalize_text_token(hyp_text):
                raw_text_present += 1
        field_acc = round(matched_fields / len(expected_fields), 4) if expected_fields else 1.0
        raw_presence = round(raw_text_present / len(expected_fields), 4) if expected_fields else 1.0

        entry = {
            "document_id": doc_id,
            "language": lang,
            "doc_type": rec["doc_type"],
            "sha256": rec["sha256"],
            "extraction_method": extracted.extraction_method,
            "status": extracted.status,
            "cer": cer,
            "wer": wer,
            "field_accuracy": field_acc,
            "raw_text_presence_rate": raw_presence,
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
            "mean_raw_text_presence_rate": round(sum(i["raw_text_presence_rate"] for i in items) / n, 4) if n else 0.0,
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
