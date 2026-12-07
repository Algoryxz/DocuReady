"""Validate A7 interactive Windows acceptance evidence under docs/release-evidence/A7/."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any, List

from PIL import Image, UnidentifiedImageError

_REQUIRED_SCREENSHOTS = [
    "01_launch.png",
    "02_initial_audit.png",
    "03_replaced_stale.png",
    "04_reaudit_updated.png",
    "05_active_cancel.png",
    "06_reset_session.png",
    "07_restart_clean.png",
]
_RAW_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")

_VALID_READINESS = {"NOT_READY", "NEEDS_CHECKS", "NO_ISSUES_FOUND"}
_CANONICAL_STATUS_KEYS = ("FAIL", "WARN", "REVIEW", "PASS", "MISSING", "NOT_APPLICABLE")
_VALID_FINDING_STATUSES = set(_CANONICAL_STATUS_KEYS)
_VALID_SEVERITIES = {"FATAL", "CRITICAL", "REVIEW", "WARNING", "INFO"}
_VALID_MATCH_GRADES = {"EXACT", "COMPATIBLE", "CONFLICT", "AMBIGUOUS"}
_VALID_SLOT_STATES = {
    "VALID",
    "MISSING",
    "OPTIONAL_ABSENT",
    "MISMATCHED",
    "UNCERTAIN",
    "DUPLICATE",
    "UNSUPPORTED",
}
_FORBIDDEN_ROOT_KEYS = {
    "documents",
    "pack_status",
    "legacy_overall_status_snapshot",
    "legacy_readiness_score_snapshot",
}
_FORBIDDEN_FINDING_KEYS = {"legacy_status_snapshot", "legacy_penalty_snapshot"}


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_nonneg_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _validate_png_file(path: Path) -> str | None:
    """Verify complete PNG structure and decodable pixel data."""
    try:
        with Image.open(path) as img:
            if img.format != "PNG":
                return f"Screenshot is not a PNG image ({img.format}): {path}"
            img.verify()
        with Image.open(path) as img:
            img.load()
            width, height = img.size
            if width <= 0 or height <= 0:
                return f"Screenshot has invalid dimensions {img.size}: {path}"
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        return f"Corrupt or undecodable PNG screenshot {path}: {exc}"
    return None


def _validate_evidence_item(ev: Any, prefix: str) -> List[str]:
    if not isinstance(ev, dict):
        return [f"{prefix} must be an object."]
    errs: List[str] = []
    for key in ("document_type", "file_name", "raw_snippet", "extracted_field", "extraction_method"):
        if not isinstance(ev.get(key), str):
            errs.append(f"{prefix}.{key} must be a string.")
    raw_snippet = ev.get("raw_snippet")
    if isinstance(raw_snippet, str) and raw_snippet not in ("", "[REDACTED EVIDENCE SNIPPET]"):
        errs.append(f"{prefix}.raw_snippet must be empty or '[REDACTED EVIDENCE SNIPPET]'.")
    if ev.get("page_number") is not None and not _is_finite_number(ev.get("page_number")):
        errs.append(f"{prefix}.page_number must be null or finite number.")
    bbox = ev.get("bounding_box")
    if bbox is not None and (not isinstance(bbox, list) or not all(_is_finite_number(n) for n in bbox)):
        errs.append(f"{prefix}.bounding_box must be null or array of finite numbers.")
    if ev.get("ocr_confidence") is not None and not _is_finite_number(ev.get("ocr_confidence")):
        errs.append(f"{prefix}.ocr_confidence must be null or finite number.")
    if "ocr_lang" in ev and not isinstance(ev["ocr_lang"], str):
        errs.append(f"{prefix}.ocr_lang must be a string.")
    return errs


def _validate_slot_status(slot: Any, prefix: str) -> List[str]:
    if not isinstance(slot, dict):
        return [f"{prefix} must be an object."]
    errs: List[str] = []
    for key in ("slot_id", "display_name", "scheme_id", "reason"):
        if not isinstance(slot.get(key), str):
            errs.append(f"{prefix}.{key} must be a string.")
    for key in ("required", "satisfied", "needs_review", "action_required"):
        if not isinstance(slot.get(key), bool):
            errs.append(f"{prefix}.{key} must be a boolean.")
    if slot.get("state") not in _VALID_SLOT_STATES:
        errs.append(f"{prefix}.state has invalid value {slot.get('state')!r}.")
    for key in ("assigned_document", "detected_type", "reason_code"):
        if key not in slot or (slot[key] is not None and not isinstance(slot[key], str)):
            errs.append(f"{prefix}.{key} must be present and null or string.")
    if "duplicate_documents" not in slot or not _is_str_list(slot["duplicate_documents"]):
        errs.append(f"{prefix}.duplicate_documents must be a string array.")
    return errs


def validate_redacted_audit_result(payload: Any) -> List[str]:
    """Validate payload against RedactedAuditResult (apps/desktop/src/shared/types.ts)."""
    if not isinstance(payload, dict):
        return ["Exported JSON report must be a JSON object matching RedactedAuditResult."]

    errors: List[str] = []
    for forbidden in sorted(_FORBIDDEN_ROOT_KEYS):
        if forbidden in payload:
            errors.append(f"Exported JSON report contains forbidden unredacted/internal key: {forbidden!r}.")

    for key in ("packet_id", "scheme_name"):
        if not isinstance(payload.get(key), str):
            errors.append(f"Missing or invalid string field: {key!r}.")

    if not _is_finite_number(payload.get("readiness_score")):
        errors.append("Missing or invalid finite number field: 'readiness_score'.")

    overall_status = payload.get("overall_status")
    readiness = payload.get("readiness")
    if overall_status not in _VALID_READINESS:
        errors.append(f"Invalid 'overall_status': {overall_status!r}.")
    if readiness not in _VALID_READINESS:
        errors.append(f"Invalid 'readiness': {readiness!r}.")
    elif readiness != overall_status:
        errors.append("'readiness' must match 'overall_status'.")

    summary_counts = payload.get("summary_counts")
    if not isinstance(summary_counts, dict) or set(summary_counts.keys()) != set(_CANONICAL_STATUS_KEYS):
        errors.append(f"'summary_counts' must be an object with exact keys {_CANONICAL_STATUS_KEYS}.")
    else:
        for k in _CANONICAL_STATUS_KEYS:
            if not _is_nonneg_int(summary_counts.get(k)):
                errors.append(f"'summary_counts[{k!r}]' must be a non-negative integer.")

    if "execution_time_ms" in payload and not _is_finite_number(payload["execution_time_ms"]):
        errors.append("'execution_time_ms' must be a finite number.")
    for opt_str in ("timestamp", "as_of"):
        if opt_str in payload and not isinstance(payload[opt_str], str):
            errors.append(f"{opt_str!r} must be a string.")
    if "demo_snapshot_disclaimer" in payload:
        disc = payload["demo_snapshot_disclaimer"]
        if not isinstance(disc, dict) or not isinstance(disc.get("title"), str) or not isinstance(disc.get("body"), str):
            errors.append("'demo_snapshot_disclaimer' must be an object with string 'title' and 'body'.")
    if "slot_statuses" in payload:
        slots = payload["slot_statuses"]
        if not isinstance(slots, list):
            errors.append("'slot_statuses' must be an array.")
        else:
            for idx, slot in enumerate(slots):
                errors.extend(_validate_slot_status(slot, f"slot_statuses[{idx}]"))

    findings = payload.get("findings")
    if not isinstance(findings, list):
        errors.append("Missing or invalid array field: 'findings'.")
    else:
        for idx, finding in enumerate(findings):
            prefix = f"findings[{idx}]"
            if not isinstance(finding, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            for forbidden in sorted(_FORBIDDEN_FINDING_KEYS):
                if forbidden in finding:
                    errors.append(f"{prefix} contains forbidden internal key {forbidden!r}.")
            for str_key in (
                "rule_id",
                "rule_name",
                "field",
                "message",
                "remediation",
                "statutory_reference",
                "reason_code",
            ):
                if not isinstance(finding.get(str_key), str):
                    errors.append(f"{prefix}.{str_key} must be a string.")
            if finding.get("status") not in _VALID_FINDING_STATUSES:
                errors.append(f"{prefix}.status invalid: {finding.get('status')!r}.")
            if finding.get("severity") not in _VALID_SEVERITIES:
                errors.append(f"{prefix}.severity invalid: {finding.get('severity')!r}.")
            if not _is_finite_number(finding.get("penalty")):
                errors.append(f"{prefix}.penalty must be a finite number.")
            if not _is_str_list(finding.get("documents_involved")):
                errors.append(f"{prefix}.documents_involved must be a string array.")
            if not isinstance(finding.get("evidence"), list):
                errors.append(f"{prefix}.evidence must be an array.")
            else:
                for ev_idx, ev in enumerate(finding["evidence"]):
                    errors.extend(_validate_evidence_item(ev, f"{prefix}.evidence[{ev_idx}]"))
            if "match_grade" in finding and finding["match_grade"] not in _VALID_MATCH_GRADES:
                errors.append(f"{prefix}.match_grade invalid: {finding['match_grade']!r}.")

    return errors


def validate_a7_evidence(evidence_dir: Path) -> List[str]:
    """Return a list of validation errors; empty means A7 evidence is complete."""
    errors: List[str] = []

    pngs = sorted(p for p in evidence_dir.glob("*.png") if p.is_file())
    if len(pngs) < 7:
        errors.append(f"Expected at least 7 PNG screenshots in {evidence_dir}, found {len(pngs)}.")

    for name in _REQUIRED_SCREENSHOTS:
        path = evidence_dir / name
        if not path.is_file():
            errors.append(f"Missing required screenshot: {path}")
            continue
        png_err = _validate_png_file(path)
        if png_err:
            errors.append(png_err)

    json_path = evidence_dir / "exports" / "report_a7.json"
    if not json_path.is_file():
        errors.append(f"Missing exported JSON report: {json_path}")
    else:
        raw_json = json_path.read_text(encoding="utf-8")
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {json_path}: {exc}")
        else:
            errors.extend(validate_redacted_audit_result(payload))
        if _RAW_AADHAAR_RE.search(raw_json):
            errors.append(f"Unredacted 12-digit number detected in {json_path}")

    md_path = evidence_dir / "exports" / "report_a7.md"
    if not md_path.is_file():
        errors.append(f"Missing exported Markdown report: {md_path}")
    else:
        raw_md = md_path.read_text(encoding="utf-8").strip()
        if not raw_md:
            errors.append(f"Exported Markdown report is empty: {md_path}")
        if _RAW_AADHAAR_RE.search(raw_md):
            errors.append(f"Unredacted 12-digit number detected in {md_path}")

    return errors


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    evidence_dir = repo_root / "docs" / "release-evidence" / "A7"
    errors = validate_a7_evidence(evidence_dir)
    if errors:
        print("A7 EVIDENCE VALIDATION: FAILED", file=sys.stderr)
        for err in errors:
            print(f" - {err}", file=sys.stderr)
        return 1
    print(f"A7 EVIDENCE VALIDATION: PASS ({evidence_dir})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
