"""Deterministic in-memory Evidence Relationship Graph (B6).

Models Applicant, Document, Page, ExtractedField, Claim, EvidenceItem,
Finding, and AuditRun nodes connected by SUPPORTS, CONTRADICTS, DUPLICATES,
DERIVED_FROM, CORROBORATES, and REQUIRES_REVIEW edges with full provenance.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

from docuready.domain.enums import Status
from docuready.domain.models import AuditResult, ExtractedDocument
from docuready.evidence.duplicate_detector import DuplicateReport


class NodeType(str, Enum):
    APPLICANT = "APPLICANT"
    DOCUMENT = "DOCUMENT"
    PAGE = "PAGE"
    EXTRACTED_FIELD = "EXTRACTED_FIELD"
    CLAIM = "CLAIM"
    EVIDENCE_ITEM = "EVIDENCE_ITEM"
    FINDING = "FINDING"
    AUDIT_RUN = "AUDIT_RUN"


class EdgeType(str, Enum):
    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    DUPLICATES = "DUPLICATES"
    DERIVED_FROM = "DERIVED_FROM"
    CORROBORATES = "CORROBORATES"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"


@dataclass(frozen=True)
class GraphNode:
    node_id: str
    node_type: NodeType
    label: str
    document_type: Optional[str] = None
    page_number: Optional[int] = None
    field_name: Optional[str] = None
    status: Optional[str] = None
    confidence: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.node_id,
            "type": self.node_type.value,
            "label": self.label,
            "document_type": self.document_type,
            "page_number": self.page_number,
            "field_name": self.field_name,
            "status": self.status,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class GraphEdge:
    edge_id: str
    edge_type: EdgeType
    source_id: str
    target_id: str
    document_type: Optional[str] = None
    page_number: Optional[int] = None
    field_name: Optional[str] = None
    confidence: Optional[float] = None
    uncertainty_reason: Optional[str] = None
    basis: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.edge_id,
            "type": self.edge_type.value,
            "source": self.source_id,
            "target": self.target_id,
            "document_type": self.document_type,
            "page_number": self.page_number,
            "field_name": self.field_name,
            "confidence": self.confidence,
            "uncertainty_reason": self.uncertainty_reason,
            "basis": self.basis,
        }


@dataclass
class EvidenceGraph:
    run_id: str
    nodes: Dict[str, GraphNode] = field(default_factory=dict)
    edges: List[GraphEdge] = field(default_factory=list)

    def add_node(self, node: GraphNode) -> None:
        self.nodes.setdefault(node.node_id, node)

    def add_edge(self, edge: GraphEdge) -> None:
        self.edges.append(edge)

    def to_dict(self) -> Dict[str, Any]:
        node_counts: Dict[str, int] = {}
        for n in self.nodes.values():
            node_counts[n.node_type.value] = node_counts.get(n.node_type.value, 0) + 1
        edge_counts: Dict[str, int] = {}
        for e in self.edges:
            edge_counts[e.edge_type.value] = edge_counts.get(e.edge_type.value, 0) + 1
        return {
            "run_id": self.run_id,
            "node_counts": node_counts,
            "edge_counts": edge_counts,
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
        }


_OPAQUE_ID_RE = re.compile(r"^(?:pkt|app)-[a-f0-9]{8,32}$")
_OPAQUE_RUN_ID_RE = re.compile(r"^run-(?:\d{1,8}|[a-f0-9]{8,32})$")


def _opaque_packet_id(raw_id: str) -> str:
    """Return an opaque packet identifier so directory/person names never leak into graph nodes."""
    clean = (raw_id or "").strip()
    if _OPAQUE_ID_RE.match(clean):
        return clean
    return f"pkt-{hashlib.sha256(clean.encode('utf-8')).hexdigest()[:12]}"


def _opaque_run_id(raw_run_id: str) -> str:
    """Return an opaque run identifier so caller-supplied run IDs never leak PII."""
    clean = (raw_run_id or "").strip()
    if _OPAQUE_RUN_ID_RE.match(clean):
        return clean
    return f"run-{hashlib.sha256(clean.encode('utf-8')).hexdigest()[:12]}"


def build_evidence_graph(
    audit_result: AuditResult,
    extracted_docs: Dict[Any, ExtractedDocument],
    duplicate_report: Optional[DuplicateReport] = None,
    run_id: str = "run-1",
    ingested_docs: Optional[List[ExtractedDocument]] = None,
) -> EvidenceGraph:
    """Build a deterministic, privacy-safe evidence relationship graph from an audit."""
    safe_pid = _opaque_packet_id(audit_result.packet_id)
    safe_run_id = _opaque_run_id(run_id)
    graph = EvidenceGraph(run_id=safe_run_id)
    edge_seq = 0

    def next_edge_id() -> str:
        nonlocal edge_seq
        edge_seq += 1
        return f"edge-{edge_seq:04d}"

    run_node_id = f"run:{safe_run_id}"
    applicant_id = f"applicant:{safe_pid}"
    graph.add_node(GraphNode(run_node_id, NodeType.AUDIT_RUN, f"Audit Run {safe_run_id}", status=audit_result.overall_status.value))
    graph.add_node(GraphNode(applicant_id, NodeType.APPLICANT, f"Packet {safe_pid}"))

    docs_to_graph: List[ExtractedDocument] = list(ingested_docs) if ingested_docs else list(extracted_docs.values())
    uid_map = duplicate_report.doc_uids if duplicate_report is not None else {}
    used_report_uids = set(uid_map.values())
    fallback_seq = 0
    node_id_by_label: Dict[str, str] = {}

    # Document, Page, ExtractedField nodes
    for doc in docs_to_graph:
        dt = doc.doc_type.value if hasattr(doc.doc_type, "value") else str(doc.doc_type)
        if id(doc) in uid_map:
            uid = uid_map[id(doc)]
        else:
            uid = f"doc-extra-{fallback_seq:03d}"
            while uid in used_report_uids:
                fallback_seq += 1
                uid = f"doc-extra-{fallback_seq:03d}"
            fallback_seq += 1
        doc_id = f"doc:{uid}"
        node_id_by_label.setdefault(dt, doc_id)
        graph.add_node(
            GraphNode(
                doc_id,
                NodeType.DOCUMENT,
                dt,
                document_type=dt,
                status=doc.status,
                confidence=doc.mean_ocr_confidence,
            )
        )
        graph.add_edge(
            GraphEdge(
                next_edge_id(),
                EdgeType.DERIVED_FROM,
                doc_id,
                run_node_id,
                document_type=dt,
                basis="Document ingested into audit run.",
            )
        )

        pages_seen: set[int] = set()
        for f in doc.fields.values():
            p_no = f.provenance.page_number if f.provenance else None
            if p_no is not None and p_no not in pages_seen:
                pages_seen.add(p_no)
                page_id = f"page:{uid}:{p_no}"
                graph.add_node(GraphNode(page_id, NodeType.PAGE, f"{dt} p.{p_no}", document_type=dt, page_number=p_no))
                graph.add_edge(
                    GraphEdge(
                        next_edge_id(),
                        EdgeType.DERIVED_FROM,
                        page_id,
                        doc_id,
                        document_type=dt,
                        page_number=p_no,
                        basis="Page belongs to document.",
                    )
                )

            fld_id = f"field:{uid}:{f.field_name}"
            graph.add_node(
                GraphNode(
                    fld_id,
                    NodeType.EXTRACTED_FIELD,
                    f.field_name,
                    document_type=dt,
                    page_number=p_no,
                    field_name=f.field_name,
                    status=f.evidence_state.value if hasattr(f.evidence_state, "value") else str(f.evidence_state),
                    confidence=f.calibrated_confidence,
                )
            )
            parent_id = f"page:{uid}:{p_no}" if p_no is not None else doc_id
            graph.add_edge(
                GraphEdge(
                    next_edge_id(),
                    EdgeType.DERIVED_FROM,
                    fld_id,
                    parent_id,
                    document_type=dt,
                    page_number=p_no,
                    field_name=f.field_name,
                    confidence=f.calibrated_confidence,
                    uncertainty_reason=f.uncertainty_reason,
                    basis=f"Field extracted via {f.extraction_method}.",
                )
            )

    # Finding, Claim, EvidenceItem nodes and semantic edges
    for f_idx, finding in enumerate(audit_result.findings):
        f_node_id = f"finding:{finding.rule_id}:{f_idx}"
        claim_id = f"claim:{finding.field}:{f_idx}"
        f_status = finding.resolved_status.value
        graph.add_node(GraphNode(f_node_id, NodeType.FINDING, finding.rule_id, field_name=finding.field, status=f_status))
        graph.add_node(GraphNode(claim_id, NodeType.CLAIM, finding.field, field_name=finding.field, status=f_status))
        graph.add_edge(
            GraphEdge(
                next_edge_id(),
                EdgeType.DERIVED_FROM,
                f_node_id,
                claim_id,
                field_name=finding.field,
                basis=f"Finding generated by {finding.rule_id}.",
            )
        )

        if finding.resolved_status in (Status.REVIEW, Status.WARN):
            graph.add_edge(
                GraphEdge(
                    next_edge_id(),
                    EdgeType.REQUIRES_REVIEW,
                    f_node_id,
                    applicant_id,
                    field_name=finding.field,
                    uncertainty_reason=finding.reason_code,
                    basis=f"Finding {finding.rule_id} requires human review ({finding.reason_code}).",
                )
            )

        ev_edge_type = (
            EdgeType.CONTRADICTS
            if finding.resolved_status is Status.FAIL
            else EdgeType.REQUIRES_REVIEW
            if finding.resolved_status in (Status.REVIEW, Status.WARN)
            else EdgeType.CORROBORATES
            if len(finding.evidence) >= 2
            else EdgeType.SUPPORTS
        )

        for e_idx, ev in enumerate(finding.evidence):
            ev_id = f"evidence:{finding.rule_id}:{f_idx}:{e_idx}"
            graph.add_node(
                GraphNode(
                    ev_id,
                    NodeType.EVIDENCE_ITEM,
                    f"{ev.document_type}:{ev.extracted_field}",
                    document_type=ev.document_type,
                    page_number=ev.page_number,
                    field_name=ev.extracted_field,
                    confidence=ev.ocr_confidence,
                )
            )
            graph.add_edge(
                GraphEdge(
                    next_edge_id(),
                    ev_edge_type,
                    ev_id,
                    claim_id,
                    document_type=ev.document_type,
                    page_number=ev.page_number,
                    field_name=ev.extracted_field,
                    confidence=ev.ocr_confidence,
                    basis=f"Evidence item from {ev.document_type} linked to {finding.rule_id}.",
                )
            )

    # Duplicate edges from B4 (only when both document nodes exist in the graph)
    if duplicate_report is not None:
        for m in duplicate_report.matches:
            if m.is_duplicate:
                src_id = f"doc:{m.doc_uid_a}" if m.doc_uid_a else node_id_by_label.get(m.doc_a)
                dst_id = f"doc:{m.doc_uid_b}" if m.doc_uid_b else node_id_by_label.get(m.doc_b)
                src_node = graph.nodes.get(src_id) if src_id else None
                dst_node = graph.nodes.get(dst_id) if dst_id else None
                if (
                    not src_node
                    or not dst_node
                    or src_node.node_type != NodeType.DOCUMENT
                    or dst_node.node_type != NodeType.DOCUMENT
                ):
                    continue
                graph.add_edge(
                    GraphEdge(
                        next_edge_id(),
                        EdgeType.DUPLICATES,
                        src_id,
                        dst_id,
                        document_type=m.doc_a,
                        page_number=m.page_a,
                        confidence=m.similarity,
                        basis=m.basis,
                    )
                )

    return graph
