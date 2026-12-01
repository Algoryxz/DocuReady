"""
Privacy-Conscious Audit Report Exporter for DocuReady
Exports audit results and evidence citations to structured JSON and formatted Markdown summaries.
Ensures citizen privacy by masking raw evidence snippets and PII values by default.
"""

import json
import re
import os
from typing import Dict, Any, List
from docuready.domain.models import (
    AuditResult,
    DEMO_SNAPSHOT_DISCLAIMER_BODY,
    DEMO_SNAPSHOT_DISCLAIMER_TITLE,
)
from docuready.domain.enums import Status
from docuready.report.redact import (
    redact_text_pii,
    redact_audit_result_dict,
    redact_noncanonical_filenames,
)

def _sanitize_message(text: str, extra_names: tuple[str, ...] | list[str] = ()) -> str:
    return redact_text_pii(redact_noncanonical_filenames(text, extra_names))


def export_audit_report_json(
    result: AuditResult,
    output_path: str,
    redact: bool = True,
    canonical: bool = False,
) -> str:
    """
    Exports AuditResult object into formatted JSON report.
    By default (redact=True), masks raw document snippets and extracted citizen PII.
    When canonical=True, excludes volatile execution metrics for deterministic replay.
    """
    data = result.to_public_dict(canonical=canonical)
    if redact:
        data = redact_audit_result_dict(data)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return output_path


def generate_readiness_summary_markdown(
    result: AuditResult,
    redact: bool = True,
    canonical: bool = False,
) -> str:
    """
    Generates a professional markdown Pre-Submission Readiness Certificate / Audit Report.
    By default (redact=True), masks raw document snippets and citizen PII.
    When canonical=True, excludes volatile execution metrics for deterministic replay.
    """
    status_emojis = {
        "NO_ISSUES_FOUND": "🟢 NO ISSUES FOUND",
        "NEEDS_CHECKS": "🟡 CHECKS NEEDED",
        "NOT_READY": "🔴 NOT READY",
    }
    status_label = status_emojis[result.readiness.value]

    md = []
    md.append("# DOCUREADY PRE-SUBMISSION READINESS REPORT")
    if result.pack_status == "demo_snapshot":
        md.append(f"**{DEMO_SNAPSHOT_DISCLAIMER_TITLE}**\n")
        md.append(f"{DEMO_SNAPSHOT_DISCLAIMER_BODY}\n")
    if redact:
        md.append("> *Privacy Notice: This report has been redacted to mask extracted personal snippets and citizen identifiers.*  \n")
    md.append(f"**Packet ID:** `{result.packet_id}`  ")
    md.append(f"**Target Scheme:** {result.scheme_name}  ")
    if result.as_of:
        md.append(f"**Effective As Of:** `{result.as_of}`  ")
    if not canonical:
        md.append(f"**Audit Generation Timestamp:** {result.timestamp}  ")
        md.append(f"**Execution Latency:** {result.execution_time_ms:.1f} ms  ")
    md.append(f"**Overall Readiness Score:** **{result.readiness_score} / 100**  ")
    md.append(f"**Determination:** **{status_label}**  \n")
    md.append("---")
    md.append("## Executive Summary")
    counts = result.v2_summary_counts
    md.append(f"- **Confirmed Matches:** {counts[Status.PASS.value]}")
    md.append(f"- **Probable Defects:** {counts[Status.WARN.value]}")
    md.append(f"- **Human Review:** {counts[Status.REVIEW.value]}")
    md.append(f"- **Confirmed Defects:** {counts[Status.FAIL.value]}")
    md.append(f"- **Missing Documents:** {counts[Status.MISSING.value]}")
    md.append(f"- **Not Applicable:** {counts[Status.NOT_APPLICABLE.value]}\n")

    md.append("---")
    md.append("## Detailed Evidence-Linked Findings\n")

    extra_names: List[str] = []
    if redact:
        for f in result.findings:
            for ev in getattr(f, "evidence", []) or []:
                if getattr(ev, "file_name", None):
                    extra_names.append(str(ev.file_name))
        for slot in getattr(result, "slot_statuses", []) or []:
            if getattr(slot, "assigned_document", None):
                extra_names.append(str(slot.assigned_document))
            for d in getattr(slot, "duplicate_documents", []) or []:
                if d:
                    extra_names.append(str(d))

    for idx, f in enumerate(result.findings, 1):
        status_badge = f"[{f.resolved_status.value}]"
        penalty_str = f"(-{f.penalty} pts)" if f.penalty > 0 else "(0 pts)"
        msg = _sanitize_message(f.message, extra_names) if redact else f.message

        md.append(f"### {idx}. {status_badge} {f.rule_name} {penalty_str}")
        md.append(f"- **Rule ID:** `{f.rule_id}`")
        md.append(f"- **Reason Code:** `{f.reason_code}`")
        md.append(f"- **Severity Tier:** `{f.severity.value}`")
        md.append(f"- **Documents Involved:** {', '.join(f.documents_involved)}")
        md.append(f"- **Description:** {msg}")
        md.append(f"- **Statutory Source:** *{f.statutory_reference}*")

        if f.evidence:
            md.append("- **Source Provenance & Evidence:**")
            for ev in f.evidence:
                loc = f"Page {ev.page_number}"
                if ev.bounding_box:
                    loc += f" (Bounding Box: {ev.bounding_box})"
                snippet_txt = "[REDACTED EVIDENCE SNIPPET]" if redact else f'"{ev.raw_snippet}"'
                field_info = f" [Field: `{ev.extracted_field}`]" if ev.extracted_field else ""
                md.append(f"  - `{ev.document_type}`: {snippet_txt} [{loc}]{field_info}")

        remediation_txt = _sanitize_message(f.remediation, extra_names) if redact else f.remediation
        md.append(f"- **Actionable Remediation Guidance:**  \n  👉 **{remediation_txt}**\n")

    md.append("---")
    md.append("### Legal Notice & System Boundaries")
    md.append(
        "> **Note:** DocuReady is an offline pre-submission demographic consistency and document readiness linter. "
        "It is NOT an official government portal, legal authority, or Aadhaar authentication service. "
        "A successful pre-check does not guarantee scheme eligibility, acceptance, or benefit disbursement. "
        "Final eligibility and benefit disbursement remain strictly under the jurisdiction of official scheme authorities."
    )

    return "\n".join(md)
