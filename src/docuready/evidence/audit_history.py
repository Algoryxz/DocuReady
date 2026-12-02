"""Audit history, immutable run records, replacement chains, and run comparison (B7 / A7).

Maintains session-scoped immutable AuditRun records and DocumentReplacementEvent
chains without destroying prior audit evidence when documents are replaced.
"""

from __future__ import annotations

import copy
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from docuready.domain.models import AuditResult, DocumentType, ExtractedDocument
from docuready.report.redact import redact_audit_result_dict, redact_noncanonical_filenames, redact_text_pii


def _redact_findings_snapshot(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return a deep-copied, structured PII-redacted findings snapshot."""
    redacted = redact_audit_result_dict({"findings": copy.deepcopy(list(findings))})
    return list(redacted.get("findings", []))


@dataclass(frozen=True)
class DocumentReplacementEvent:
    event_id: str
    packet_id: str
    run_id: str
    parent_run_id: str
    slot: str
    old_doc_id: Optional[str]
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
            "summary_counts": copy.deepcopy(self.summary_counts),
            "document_slots": copy.deepcopy(self.document_slots),
            "findings_snapshot": copy.deepcopy(self.findings_snapshot),
            "replacement_event": self.replacement_event.to_dict() if self.replacement_event else None,
        }


def _finding_composite_key(finding: Dict[str, Any], occ_counts: Dict[Tuple[str, str, Tuple[str, ...]], int]) -> Tuple[str, str, Tuple[str, ...], int]:
    """Build a stable composite key preserving multiple findings with identical rule_id."""
    rule_id = str(finding.get("rule_id", ""))
    field_name = str(finding.get("field") or "")
    docs = tuple(sorted(str(d) for d in (finding.get("documents_involved") or [])))
    base = (rule_id, field_name, docs)
    occ = occ_counts.get(base, 0)
    occ_counts[base] = occ + 1
    return (rule_id, field_name, docs, occ)


def compare_audit_runs(prev: AuditRunRecord, curr: AuditRunRecord) -> Dict[str, Any]:
    """Compute a structured diff between two immutable AuditRunRecords."""
    prev_occ: Dict[Tuple[str, str, Tuple[str, ...]], int] = {}
    curr_occ: Dict[Tuple[str, str, Tuple[str, ...]], int] = {}
    prev_map = {_finding_composite_key(f, prev_occ): f for f in prev.findings_snapshot}
    curr_map = {_finding_composite_key(f, curr_occ): f for f in curr.findings_snapshot}

    resolved_findings: List[Dict[str, Any]] = []
    new_findings: List[Dict[str, Any]] = []
    persisting_findings: List[Dict[str, Any]] = []
    status_transitions: List[Dict[str, Any]] = []

    for key, cf in curr_map.items():
        rule_id = key[0]
        docs = list(key[2])
        pf = prev_map.get(key)
        if pf is None:
            new_findings.append({"rule_id": rule_id, "status": cf["status"], "field": cf.get("field"), "documents_involved": docs})
        else:
            if pf["status"] != cf["status"]:
                transition = {
                    "rule_id": rule_id,
                    "field": cf.get("field"),
                    "documents_involved": docs,
                    "from_status": pf["status"],
                    "to_status": cf["status"],
                }
                status_transitions.append(transition)
                if cf["status"] == "PASS" and pf["status"] in ("FAIL", "WARN", "REVIEW", "MISSING"):
                    resolved_findings.append(transition)
            elif cf["status"] != "PASS":
                persisting_findings.append({"rule_id": rule_id, "status": cf["status"], "field": cf.get("field"), "documents_involved": docs})

    for key, pf in prev_map.items():
        if key not in curr_map and pf["status"] != "PASS":
            resolved_findings.append(
                {
                    "rule_id": key[0],
                    "field": pf.get("field"),
                    "documents_involved": list(key[2]),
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
        self._lock = threading.RLock()
        self._runs_by_packet: Dict[str, List[AuditRunRecord]] = {}
        self._docs_by_packet: Dict[str, Dict[DocumentType, ExtractedDocument]] = {}

    def _snapshot_slots(
        self,
        docs: Dict[DocumentType, ExtractedDocument],
        prev_slots: Optional[Dict[str, Dict[str, Any]]] = None,
        replaced_slot: Optional[str] = None,
        old_doc_id: Optional[str] = None,
    ) -> Dict[str, Dict[str, Any]]:
        slots: Dict[str, Dict[str, Any]] = {}
        for dt, doc in docs.items():
            slot_key = dt.value if hasattr(dt, "value") else str(dt)
            prev_info = prev_slots.get(slot_key) if prev_slots else None
            if prev_info is not None and slot_key != replaced_slot:
                doc_id = prev_info["doc_id"]
                replaces = prev_info.get("replaces")
            else:
                doc_id = f"doc-{slot_key}-{uuid.uuid4().hex[:6]}"
                replaces = old_doc_id if slot_key == replaced_slot else None
            slots[slot_key] = {
                "doc_id": doc_id,
                "status": doc.status,
                "extraction_method": doc.extraction_method,
                "page_count": doc.page_count,
                "replaces": replaces,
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
        with self._lock:
            if packet_id in self._runs_by_packet and self._runs_by_packet[packet_id]:
                raise ValueError(f"Audit history already exists for packet '{packet_id}'.")
            run_id = f"run-1-{uuid.uuid4().hex[:6]}"
            docs_copy = copy.deepcopy(dict(extracted_docs))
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
                summary_counts=copy.deepcopy(dict(public_dict.get("summary_counts", {}))),
                document_slots=self._snapshot_slots(docs_copy),
                findings_snapshot=_redact_findings_snapshot(public_dict.get("findings", [])),
            )
            self._runs_by_packet[packet_id] = [record]
            self._docs_by_packet[packet_id] = docs_copy
            return copy.deepcopy(record)

    def get_latest_docs(self, packet_id: str) -> Optional[Dict[DocumentType, ExtractedDocument]]:
        with self._lock:
            docs = self._docs_by_packet.get(packet_id)
            return copy.deepcopy(docs) if docs is not None else None

    def get_history(self, packet_id: str) -> List[Dict[str, Any]]:
        with self._lock:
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
        with self._lock:
            runs = self._runs_by_packet.get(packet_id, [])
            if not runs:
                raise ValueError(f"Cannot record replacement: no initial audit run exists for packet '{packet_id}'.")
            parent_run = runs[-1]
            if parent_run.status != "ACTIVE" or parent_run.superseded_by_run_id is not None:
                raise ValueError(f"Cannot supersede non-active run '{parent_run.run_id}'.")

            slot_key = slot.value if hasattr(slot, "value") else str(slot)
            new_doc_keys = {k.value if hasattr(k, "value") else str(k) for k in new_docs.keys()}
            if slot_key not in new_doc_keys:
                raise ValueError(f"Cannot record replacement: slot '{slot_key}' is missing from new_docs.")

            run_id = f"run-{len(runs) + 1}-{uuid.uuid4().hex[:6]}"
            old_doc_id: Optional[str] = parent_run.document_slots.get(slot_key, {}).get("doc_id")
            docs_copy = copy.deepcopy(dict(new_docs))
            new_slots = self._snapshot_slots(
                docs_copy,
                prev_slots=parent_run.document_slots,
                replaced_slot=slot_key,
                old_doc_id=old_doc_id,
            )
            new_doc_id = new_slots.get(slot_key, {}).get("doc_id", f"doc-{slot_key}-new")

            event = DocumentReplacementEvent(
                event_id=f"rep-{uuid.uuid4().hex[:8]}",
                packet_id=packet_id,
                run_id=run_id,
                parent_run_id=parent_run.run_id,
                slot=slot_key,
                old_doc_id=old_doc_id,
                new_doc_id=new_doc_id,
                old_file_name=redact_noncanonical_filenames(redact_text_pii(old_file_name)),
                new_file_name=redact_noncanonical_filenames(redact_text_pii(new_file_name)),
                reason=redact_text_pii(reason),
                timestamp=datetime.now(timezone.utc).isoformat(),
            )

            curr_record = AuditRunRecord(
                run_id=run_id,
                packet_id=packet_id,
                parent_run_id=parent_run.run_id,
                created_at=datetime.now(timezone.utc).isoformat(),
                as_of=as_of,
                scheme_id=scheme_id,
                status="ACTIVE",
                readiness_score=audit_result.readiness_score,
                overall_status=audit_result.overall_status.value,
                summary_counts=copy.deepcopy(dict(public_dict.get("summary_counts", {}))),
                document_slots=new_slots,
                findings_snapshot=_redact_findings_snapshot(public_dict.get("findings", [])),
                replacement_event=event,
            )
            comparison = compare_audit_runs(parent_run, curr_record)

            # Build response snapshots before mutating parent_run status
            curr_dict = curr_record.to_dict()
            prev_history = [r.to_dict() for r in runs]
            prev_history[-1]["status"] = "SUPERSEDED"
            prev_history[-1]["superseded_by_run_id"] = run_id
            full_history = prev_history + [copy.deepcopy(curr_dict)]

            parent_run.status = "SUPERSEDED"
            parent_run.superseded_by_run_id = run_id
            runs.append(curr_record)
            self._runs_by_packet[packet_id] = runs
            self._docs_by_packet[packet_id] = docs_copy

            return {
                "run": curr_dict,
                "comparison": comparison,
                "history": full_history,
            }

    def clear_packet(self, packet_id: str) -> None:
        with self._lock:
            self._runs_by_packet.pop(packet_id, None)
            self._docs_by_packet.pop(packet_id, None)

    def clear_all(self) -> int:
        with self._lock:
            count = len(self._runs_by_packet)
            self._runs_by_packet.clear()
            self._docs_by_packet.clear()
            return count
