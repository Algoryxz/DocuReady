"""Generate provenance manifest for an owner-supplied real-world OCR corpus.

This tool is strictly for external real-world corpora and keeps its output
separate from synthetic Loop 11/12 manifests. It never fabricates source or
license metadata or labels real inputs as synthetic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

_ALLOWED_LANGUAGES = {"eng", "hin", "ori"}
_REQUIRED_GT_FIELDS = (
    "document_id",
    "relative_path",
    "language",
    "doc_type",
    "expected_text",
    "expected_fields",
    "source",
    "license",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _resolve_corpus_file(corpus_dir: Path, relative_path: str) -> Path:
    rel = Path(relative_path)
    if rel.is_absolute():
        raise ValueError(f"Ground-truth relative_path must be relative, got: {relative_path!r}")
    corpus_root = corpus_dir.resolve()
    candidate = (corpus_root / rel).resolve()
    try:
        candidate.relative_to(corpus_root)
    except ValueError as exc:
        raise ValueError(f"Path escapes corpus directory: {relative_path!r}") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"Real corpus input file missing: {candidate}")
    return candidate


def load_and_validate_ground_truth(gt_path: Path) -> List[Dict[str, Any]]:
    raw = json.loads(gt_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Ground-truth manifest must be a non-empty JSON array.")

    seen_ids: set[str] = set()
    validated: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"Ground-truth entry #{idx} must be a JSON object.")
        for key in _REQUIRED_GT_FIELDS:
            if key not in item:
                raise ValueError(f"Ground-truth entry #{idx} missing required key: {key!r}")

        doc_id = item["document_id"]
        if not isinstance(doc_id, str) or not doc_id.strip():
            raise ValueError(f"Ground-truth entry #{idx} has invalid document_id.")
        if doc_id in seen_ids:
            raise ValueError(f"Duplicate document_id in ground truth: {doc_id!r}")
        seen_ids.add(doc_id)

        lang = item["language"]
        if lang not in _ALLOWED_LANGUAGES:
            raise ValueError(f"Entry {doc_id!r} has unsupported language {lang!r}; expected {_ALLOWED_LANGUAGES}.")
        for str_key in ("relative_path", "doc_type", "source", "license"):
            val = item[str_key]
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Entry {doc_id!r} requires non-empty string for {str_key!r}.")
        if not isinstance(item["expected_text"], str):
            raise ValueError(f"Entry {doc_id!r} expected_text must be a string.")
        if not isinstance(item["expected_fields"], dict):
            raise ValueError(f"Entry {doc_id!r} expected_fields must be a JSON object.")
        validated.append(item)
    return validated


def build_real_provenance(corpus_dir: Path, gt_path: Path) -> Dict[str, Any]:
    entries = load_and_validate_ground_truth(gt_path)
    records: List[Dict[str, Any]] = []
    for item in entries:
        input_path = _resolve_corpus_file(corpus_dir, item["relative_path"])
        records.append(
            {
                "document_id": item["document_id"],
                "relative_path": item["relative_path"].replace("\\", "/"),
                "language": item["language"],
                "doc_type": item["doc_type"],
                "source": item["source"],
                "license": item["license"],
                "file_size_bytes": int(input_path.stat().st_size),
                "sha256": _sha256_file(input_path),
                "ground_truth_record": {
                    "document_id": item["document_id"],
                    "expected_text": item["expected_text"],
                    "expected_fields": item["expected_fields"],
                },
            }
        )
    return {
        "provenance_kind": "EXTERNAL_REAL_CORPUS",
        "synthetic_corpus_used": False,
        "corpus_dir": str(corpus_dir.resolve()),
        "ground_truth_manifest": str(gt_path.resolve()),
        "document_count": len(records),
        "records": records,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate SHA-256 provenance manifest for an owner-supplied real OCR corpus."
    )
    parser.add_argument("--corpus-dir", required=True, type=Path, help="Root directory of real input documents.")
    parser.add_argument("--ground-truth", required=True, type=Path, help="Path to ground-truth JSON array.")
    parser.add_argument("--output", required=True, type=Path, help="Output path for real-corpus provenance JSON.")
    args = parser.parse_args(argv)

    manifest = build_real_provenance(args.corpus_dir, args.ground_truth)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated real-corpus provenance for {manifest['document_count']} documents -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
