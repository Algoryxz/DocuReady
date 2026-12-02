"""Audit history, immutable run records, replacement chains, and run comparison (B7 / A7).

Maintains session-scoped immutable AuditRun records and DocumentReplacementEvent
chains without destroying prior audit evidence when documents are replaced.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from docuready.domain.models import AuditResult, DocumentType, ExtractedDocument
from docuready.report.redact import redact_text_pii


@dataclass(frozen=True)
class DocumentReplacementEvent:
    event_id: str
    packet_id: str
    run_id: str
    parent_run_id: str
    slot: str
    old_doc_id: str
    new_doc_id: str
    old_file_name: str
    new_file_name: str
    reason: str
    timestamp: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "packet_id": self.packet_id,
            "run_id": self.run_id,
            "parent_run_id": self.parent_run_id,
            "slot": self.slot,
            "old_doc_id": self.old_doc_id,
            "new_doc_id": self.new_doc_id,
            "old_file_name": self.old_file_name,
            "new_file_name": self.new_file_name,
            "reason": self.reason,
            "timestamp": self.timestamp,
        }


@dataclass
class AuditRunRecord:
    run_id: str
    packet_id: str
    parent_run_id: Optional[str]
    created_at: str
    as_of: str
    scheme_id: str
    status: str  # "ACTIVE" | "SUPERSEDED"
    readiness_score: int
    overall_status: str
    summary_counts: Dict[str, int]
    document_slots: Dict[str, Dict[str, Any]]
    findings_snapshot: List[Dict[str, Any]]
    replacement_event: Optional[DocumentReplacementEvent] = None
    superseded_by_run_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "packet_id": self.packet_id,
            "parent_run_id": self.parent_run_id,
            "superseded_by_run_id": self.superseded_by_run_id,
            "created_at": self.created_at,
            "as_of": self.as_of,
            "scheme_id": self.scheme_id,
            "status": self.status,
            "readiness_score": self.readiness_score,
            "overall_status": self.overall_status,
            "summary_counts": dict(self.summary_counts),
            "document_slots": dict(self.document_slots),
            "replacement_event": self.replacement_event.to_dict() if self.replacement_event else None,
        }


def compare_audit_runs(prev: AuditRunRecord, curr: AuditRunRecord) -> Dict[str, Any]:
    """Compute a structured diff between two immutable AuditRunRecords."""
    prev_map = {f["rule_id"]: f for f in prev.findings_snapshot}
    curr_map = {f["rule_id"]: f for f in curr.findings_snapshot}

    resolved_findings: List[Dict[str, Any]] = []
    new_findings: List[Dict[str, Any]] = []
    persisting_findings: List[Dict[str, Any]] = []
    status_transitions: List[Dict[str, Any]] = []

    for rule_id, cf in curr_map.items():
        pf = prev_map.get(rule_id)
        if pf is None:
            new_findings.append({"rule_id": rule_id, "status": cf["status"], "field": cf.get("field")})
        else:
            if pf["status"] != cf["status"]:
                transition = {
                    "rule_id": rule_id,
                    "field": cf.get("field"),
                    "from_status": pf["status"],
                    "to_status": cf["status"],
                }
                status_transitions.append(transition)
                if cf["status"] == "PASS" and pf["status"] in ("FAIL", "WARN", "REVIEW", "MISSING"):
                    resolved_findings.append(transition)
            elif cf["status"] != "PASS":
                persisting_findings.append({"rule_id": rule_id, "status": cf["status"], "field": cf.get("field")})

    for rule_id, pf in prev_map.items():
        if rule_id not in curr_map and pf["status"] != "PASS":
            resolved_findings.append(
                {
                    "rule_id": rule_id,
                    "field": pf.get("field"),
                    "from_status": pf["status"],
                    "to_status": "SUPERSEDED",
                }
            )

    return {
        "previous_run_id": prev.run_id,
        "current_run_id": curr.run_id,
        "score_delta": curr.readiness_score - prev.readiness_score,
        "previous_status": prev.overall_status,
        "current_status": curr.overall_status,
        "resolved_findings": resolved_findings,
        "new_findings": new_findings,
        "persisting_findings": persisting_findings,
        "status_transitions": status_transitions,
    }


class AuditHistoryStore:
    """Ephemeral session-scoped store of immutable audit runs per packet."""

    def __init__(self) -> None:
        self._runs_by_packet: Dict[str, List[AuditRunRecord]] = {}
        self._docs_by_packet: Dict[str, Dict[DocumentType, ExtractedDocument]] = {}

    def _snapshot_slots(
        self,
        docs: Dict[DocumentType, ExtractedDocument],
        replaced_slot: Optional[str] = None,
        old_doc_id: Optional[str] = None,
    ) -> Dict[str, Dict[str, Any]]:
        slots: Dict[str, Dict[str, Any]] = {}
        for dt, doc in docs.items():
            slot_key = dt.value if hasattr(dt, "value") else str(dt)
            slots[slot_key] = {
                "doc_id": f"doc-{slot_key}-{uuid.uuid4().hex[:6]}",
                "status": doc.status,
                "extraction_method": doc.extraction_method,
                "page_count": doc.page_count,
                "replaces": old_doc_id if slot_key == replaced_slot else None,
            }
        return slots

    def record_initial_run(
        self,
        packet_id: str,
        audit_result: AuditResult,
        extracted_docs: Dict[DocumentType, ExtractedDocument],
        public_dict: Dict[str, Any],
        as_of: str,
        scheme_id: str = "odisha_post_matric",
    ) -> AuditRunRecord:
        run_id = f"run-{len(self._runs_by_packet.get(packet_id, [])) + 1}-{uuid.uuid4().hex[:6]}"
        record = AuditRunRecord(
            run_id=run_id,
            packet_id=packet_id,
            parent_run_id=None,
            created_at=datetime.now(timezone.utc).isoformat(),
            as_of=as_of,
            scheme_id=scheme_id,
            status="ACTIVE",
            readiness_score=audit_result.readiness_score,
            overall_status=audit_result.overall_status.value,
            summary_counts=dict(public_dict.get("summary_counts", {})),
            document_slots=self._snapshot_slots(extracted_docs),
            findings_snapshot=list(public_dict.get("findings", [])),
        )
        self._runs_by_packet[packet_id] = [record]
        self._docs_by_packet[packet_id] = dict(extracted_docs)
        return record

    def get_latest_docs(self, packet_id: str) -> Optional[Dict[DocumentType, ExtractedDocument]]:
        docs = self._docs_by_packet.get(packet_id)
        return dict(docs) if docs is not None else None

    def get_history(self, packet_id: str) -> List[Dict[str, Any]]:
        return [r.to_dict() for r in self._runs_by_packet.get(packet_id, [])]

    def record_replacement_run(
        self,
        packet_id: str,
        slot: DocumentType,
        old_file_name: str,
        new_file_name: str,
        reason: str,
        audit_result: AuditResult,
        new_docs: Dict[DocumentType, ExtractedDocument],
        public_dict: Dict[str, Any],
        as_of: str,
        scheme_id: str = "odisha_post_matric",
    ) -> Dict[str, Any]:
        runs = self._runs_by_packet.get(packet_id, [])
        parent_run = runs[-1] if runs else None
        run_id = f"run-{len(runs) + 1}-{uuid.uuid4().hex[:6]}"
        slot_key = slot.value if hasattr(slot, "value") else str(slot)
        old_doc_id = (
            parent_run.document_slots.get(slot_key, {}).get("doc_id", f"doc-{slot_key}-prev")
            if parent_run
            else f"doc-{slot_key}-prev"
        )
        new_slots = self._snapshot_slots(new_docs, replaced_slot=slot_key, old_doc_id=old_doc_id)
        new_doc_id = new_slots.get(slot_key, {}).get("doc_id", f"doc-{slot_key}-new")

        event = DocumentReplacementEvent(
            event_id=f"rep-{uuid.uuid4().hex[:8]}",
            packet_id=packet_id,
            run_id=run_id,
            parent_run_id=parent_run.run_id if parent_run else "",
            slot=slot_key,
            old_doc_id=old_doc_id,
            new_doc_id=new_doc_id,
            old_file_name=redact_text_pii(old_file_name),
            new_file_name=redact_text_pii(new_file_name),
            reason=redact_text_pii(reason),
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

        if parent_run is not None:
            parent_run.status = "SUPERSEDED"
            parent_run.superseded_by_run_id = run_id

        curr_record = AuditRunRecord(
            run_id=run_id,
            packet_id=packet_id,
            parent_run_id=parent_run.run_id if parent_run else None,
            created_at=datetime.now(timezone.utc).isoformat(),
            as_of=as_of,
            scheme_id=scheme_id,
            status="ACTIVE",
            readiness_score=audit_result.readiness_score,
            overall_status=audit_result.overall_status.value,
            summary_counts=dict(public_dict.get("summary_counts", {})),
            document_slots=new_slots,
            findings_snapshot=list(public_dict.get("findings", [])),
            replacement_event=event,
        )
        runs.append(curr_record)
        self._runs_by_packet[packet_id] = runs
        self._docs_by_packet[packet_id] = dict(new_docs)

        comparison = compare_audit_runs(parent_run, curr_record) if parent_run else None
        return {
            "run": curr_record.to_dict(),
            "comparison": comparison,
            "history": self.get_history(packet_id),
        }

    def clear_packet(self, packet_id: str) -> None:
        self._runs_by_packet.pop(packet_id, None)
        self._docs_by_packet.pop(packet_id, None)

    def clear_all(self) -> int:
        count = len(self._runs_by_packet)
        self._runs_by_packet.clear()
        self._docs_by_packet.clear()
        return count
