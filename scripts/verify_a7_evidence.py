"""Validate A7 interactive Windows acceptance evidence under docs/release-evidence/A7/."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

_REQUIRED_SCREENSHOTS = [
    "01_launch.png",
    "02_initial_audit.png",
    "03_replaced_stale.png",
    "04_reaudit_updated.png",
    "05_active_cancel.png",
    "06_reset_session.png",
    "07_restart_clean.png",
]
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_RAW_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")


def validate_a7_evidence(evidence_dir: Path) -> list[str]:
    """Return a list of validation errors; empty means A7 evidence is complete."""
    errors: list[str] = []

    pngs = sorted(p for p in evidence_dir.glob("*.png") if p.is_file())
    if len(pngs) < 7:
        errors.append(f"Expected at least 7 PNG screenshots in {evidence_dir}, found {len(pngs)}.")

    for name in _REQUIRED_SCREENSHOTS:
        path = evidence_dir / name
        if not path.is_file():
            errors.append(f"Missing required screenshot: {path}")
            continue
        data = path.read_bytes()
        if len(data) < 1024 or not data.startswith(_PNG_SIG):
            errors.append(f"Invalid or truncated PNG screenshot: {path}")

    json_path = evidence_dir / "exports" / "report_a7.json"
    if not json_path.is_file():
        errors.append(f"Missing exported JSON report: {json_path}")
    else:
        raw_json = json_path.read_text(encoding="utf-8")
        try:
            payload = json.loads(raw_json)
            if not payload:
                errors.append(f"Exported JSON report is empty: {json_path}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {json_path}: {exc}")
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
