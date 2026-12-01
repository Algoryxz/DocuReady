"""Applicant Workflow & Session Management for DocuReady 2.0 (Work Packages A6 & A7 Phase 1).

Provides an explicit, backend-authoritative workflow state machine:
  NO_APPLICATION -> APPLICATION_INITIALIZED -> SCHEME_SELECTED
  -> DOCUMENTS_BEING_ADDED -> READY_FOR_VALIDATION -> VALIDATED
  -> EXECUTING_SCHEME -> RESULTS_AVAILABLE / REVIEW_REQUIRED / RECOVERABLE_ERROR

Uses existing scheme packs (packs/), PackExecutionEngine, and AuditPipeline.
Includes A7 Phase 1 versioned document replacement, SUPERSEDED lifecycle tracking,
stale-result invalidation, and re-audit execution.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import uuid
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

from docuready.domain.enums import DocumentLifecycleState, Readiness, SlotState, Status
from docuready.domain.models import DOC_TYPE_LABELS, DocumentType, SlotStatusSummary
from docuready.pipeline import AuditCancelledError, AuditPipeline
from docuready.report.redact import get_safe_logger, redact_audit_result_dict
from docuready.rules.loader import PackLoadError, load_pack
from docuready.rules.primitives import resolve_doc_type


logger = get_safe_logger("docuready.workflow")


def _resolve_default_packs_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass_packs = Path(sys._MEIPASS) / "packs"
        if meipass_packs.is_dir():
            return meipass_packs
    repo_packs = Path(__file__).resolve().parents[2] / "packs"
    if repo_packs.is_dir():
        return repo_packs
    bundled_packs = Path(__file__).resolve().parent / "_bundled_packs"
    if bundled_packs.is_dir():
        return bundled_packs
    return repo_packs


_DEFAULT_PACKS_ROOT = _resolve_default_packs_root()
_SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
_MAX_FILE_BYTES = 50 * 1024 * 1024


class WorkflowStage(str, Enum):
    NO_APPLICATION = "NO_APPLICATION"
    APPLICATION_INITIALIZED = "APPLICATION_INITIALIZED"
    SCHEME_SELECTED = "SCHEME_SELECTED"
    DOCUMENTS_BEING_ADDED = "DOCUMENTS_BEING_ADDED"
    READY_FOR_VALIDATION = "READY_FOR_VALIDATION"
    VALIDATED = "VALIDATED"
    EXECUTING_SCHEME = "EXECUTING_SCHEME"
    RESULTS_AVAILABLE = "RESULTS_AVAILABLE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    RECOVERABLE_ERROR = "RECOVERABLE_ERROR"


class SchemeSlotInfo(BaseModel):
    slot_id: str
    display_name: str
    required: bool
    ocr_langs: List[str] = Field(default_factory=lambda: ["eng"])
    supported_doc_type: Optional[str] = None


class SchemeMetadata(BaseModel):
    scheme_id: str
    version: str
    status: str
    display_name: str
    as_of_required: bool = False
    slots: List[SchemeSlotInfo] = Field(default_factory=list)


class RejectedFileInfo(BaseModel):
    file_name: str
    reason: str


class UploadResult(BaseModel):
    accepted: List[str] = Field(default_factory=list)
    rejected: List[RejectedFileInfo] = Field(default_factory=list)


class DocumentVersionRecord(BaseModel):
    doc_id: str
    file_name: str
    stored_name: str
    slot_id: Optional[str] = None
    requested_slot_id: Optional[str] = None
    assigned_slot_id: Optional[str] = None
    slot_assignment_status: Optional[str] = None
    version: int = 1
    state: DocumentLifecycleState = DocumentLifecycleState.ACTIVE
    sha256: str
    size_bytes: int
    staged_at: str
    superseded_at: Optional[str] = None
    replaces_doc_id: Optional[str] = None
    replaced_by_doc_id: Optional[str] = None
    archived_path: Optional[str] = None


class ReplacementEvent(BaseModel):
    event_id: str
    slot_id: Optional[str] = None
    replaced_doc_id: str
    replacement_doc_id: str
    replaced_file_name: str
    replacement_file_name: str
    timestamp: str
    reaudited: bool = False


class ApplicantSessionState(BaseModel):
    app_id: str
    scheme_id: str
    as_of: str
    stage: WorkflowStage
    scheme_metadata: SchemeMetadata
    staged_documents: List[str] = Field(default_factory=list)
    documents: List[DocumentVersionRecord] = Field(default_factory=list)
    replacement_history: List[ReplacementEvent] = Field(default_factory=list)
    slot_statuses: List[SlotStatusSummary] = Field(default_factory=list)
    audit_result: Optional[Dict[str, Any]] = None
    audit_stale: bool = False
    last_error: Optional[str] = None


def _display_name_for_pack(pack_id: str) -> str:
    labels = {
        "generic.demo": "Post-Matric Scholarship (Generic Demo)",
        "odisha.subhadra": "Odisha Subhadra Yojana (Demo Snapshot)",
    }
    return labels.get(pack_id, pack_id)


def resolve_scheme_pack_dir(scheme_id: str, packs_root: Optional[Path] = None) -> Path:
    """Resolve scheme_id to an existing pack directory, failing closed if unknown."""
    if not isinstance(scheme_id, str) or not scheme_id.strip():
        raise ValueError("scheme_id must be a non-empty string.")
    root = (packs_root or _DEFAULT_PACKS_ROOT).resolve()
    if not root.is_dir():
        raise ValueError(f"Packs root directory not found: {root}")

    candidate = (root / scheme_id.strip()).resolve()
    if candidate.parent != root or not (candidate / "pack.yaml").is_file():
        raise ValueError(f"Unsupported or unknown scheme_id '{scheme_id}'.")
    return candidate


def get_scheme_metadata(scheme_id: str, packs_root: Optional[Path] = None) -> SchemeMetadata:
    """Load authoritative SchemeMetadata from a pack directory."""
    pack_dir = resolve_scheme_pack_dir(scheme_id, packs_root=packs_root)
    pack, _ = load_pack(pack_dir)
    slots: List[SchemeSlotInfo] = []
    for s_name, s_def in (pack.doc_slots or {}).items():
        dt = resolve_doc_type(s_name)
        display_name = (
            DOC_TYPE_LABELS.get(dt, s_name.replace("_", " ").title())
            if dt is not None
            else s_name.replace("_", " ").title()
        )
        slots.append(
            SchemeSlotInfo(
                slot_id=s_name,
                display_name=display_name,
                required=bool(s_def.required),
                ocr_langs=list(s_def.ocr_langs),
                supported_doc_type=dt.value if dt is not None else None,
            )
        )
    return SchemeMetadata(
        scheme_id=pack.pack_id,
        version=pack.version,
        status=pack.status.value,
        display_name=_display_name_for_pack(pack.pack_id),
        as_of_required=bool(pack.as_of_required),
        slots=slots,
    )


def list_available_schemes(packs_root: Optional[Path] = None) -> List[SchemeMetadata]:
    """Enumerate all valid scheme packs from packs_root deterministically."""
    root = (packs_root or _DEFAULT_PACKS_ROOT).resolve()
    if not root.is_dir():
        return []
    schemes: List[SchemeMetadata] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if entry.is_dir() and (entry / "pack.yaml").is_file():
            try:
                schemes.append(get_scheme_metadata(entry.name, packs_root=root))
            except (PackLoadError, ValueError, OSError) as exc:
                logger.warning("Skipping incomplete or invalid pack '%s': %s", entry.name, exc)
    return schemes


class _SessionRecord:
    def __init__(self, state: ApplicantSessionState, workspace_dir: Path, packs_root: Path):
        self.state = state
        self.workspace_dir = workspace_dir
        self.packs_root = packs_root
        self.repair_required = False


_STEM_TO_DOC_TYPE: Dict[str, DocumentType] = {
    "income_cert": DocumentType.INCOME_CERT,
    "caste_cert": DocumentType.CASTE_CERT,
    "residence_cert": DocumentType.RESIDENCE_CERT,
    "marksheet": DocumentType.MARKSHEET,
    "bank_passbook": DocumentType.BANK_PASSBOOK,
    "application_form": DocumentType.APPLICATION_FORM,
    "aadhaar": DocumentType.AADHAAR,
}


def _compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _has_valid_file_signature(path: Path) -> bool:
    ext = path.suffix.lower()
    with path.open("rb") as handle:
        header = handle.read(16)
    if ext == ".pdf":
        return header.startswith(b"%PDF-")
    if ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    return False


def _infer_slot_id(file_name: str, scheme_metadata: SchemeMetadata) -> Optional[str]:
    stem = Path(file_name).stem.lower()
    for slot in scheme_metadata.slots:
        if slot.slot_id.lower() == stem:
            return slot.slot_id
    dt = _STEM_TO_DOC_TYPE.get(stem)
    if dt is not None:
        for slot in scheme_metadata.slots:
            if slot.supported_doc_type == dt.value:
                return slot.slot_id
    return None


def _sync_slot_bindings_from_audit(rec: _SessionRecord, audit_res: Any) -> bool:
    """Reconcile DocumentVersionRecord slot assignments against actual engine slot_statuses.

    Returns True if any active document's requested slot disagrees with or is unresolved
    by the engine's actual slot assignment.
    """
    assigned_map: Dict[str, tuple[str, SlotState]] = {}
    for slot_status in getattr(audit_res, "slot_statuses", []) or []:
        assigned = getattr(slot_status, "assigned_document", None)
        if assigned:
            assigned_map[assigned] = (slot_status.slot_id, slot_status.state)
        for dup_name in getattr(slot_status, "duplicate_documents", []) or []:
            if dup_name not in assigned_map:
                assigned_map[dup_name] = (slot_status.slot_id, slot_status.state)

    has_unresolved_or_disagreement = False
    for doc in rec.state.documents:
        if doc.state != DocumentLifecycleState.ACTIVE:
            continue
        match = assigned_map.get(doc.stored_name)
        if match is not None:
            actual_slot_id, actual_state = match
            doc.assigned_slot_id = actual_slot_id
            doc.slot_id = actual_slot_id
            if doc.requested_slot_id is not None:
                if actual_slot_id == doc.requested_slot_id and actual_state == SlotState.VALID:
                    doc.slot_assignment_status = "MATCHED"
                elif actual_slot_id != doc.requested_slot_id:
                    doc.slot_assignment_status = "DISAGREES"
                    has_unresolved_or_disagreement = True
                else:
                    doc.slot_assignment_status = "UNRESOLVED"
                    has_unresolved_or_disagreement = True
            else:
                doc.slot_assignment_status = (
                    "MATCHED" if actual_state == SlotState.VALID else "UNRESOLVED"
                )
        else:
            doc.assigned_slot_id = None
            if doc.requested_slot_id is not None:
                doc.slot_id = None
                doc.slot_assignment_status = "UNRESOLVED"
                has_unresolved_or_disagreement = True
            else:
                doc.slot_assignment_status = "UNRESOLVED"

    return has_unresolved_or_disagreement


def _refresh_staged_documents(rec: _SessionRecord) -> None:
    rec.state.staged_documents = [
        doc.stored_name
        for doc in rec.state.documents
        if doc.state == DocumentLifecycleState.ACTIVE
    ]


class ApplicantWorkflowManager:
    """In-memory, workspace-backed manager for isolated applicant workflow sessions."""

    def __init__(self, base_workspace: Optional[Path] = None, packs_root: Optional[Path] = None):
        self.packs_root = (packs_root or _DEFAULT_PACKS_ROOT).resolve()
        self._owns_base_workspace = base_workspace is None
        self.base_workspace = (
            Path(base_workspace)
            if base_workspace is not None
            else Path(tempfile.mkdtemp(prefix="docuready-wf-"))
        )
        self.base_workspace.mkdir(parents=True, exist_ok=True)
        if self._owns_base_workspace:
            marker = self.base_workspace / ".docuready-sidecar-owner.json"
            marker.write_text(
                json.dumps({"pid": os.getpid(), "managed": True}),
                encoding="utf-8",
            )
        self._sessions: Dict[str, _SessionRecord] = {}
        self._disposal_quarantine: Dict[str, _SessionRecord] = {}

    def cleanup_owned_workspace(self) -> bool:
        """Remove internal mkdtemp workspace on orderly shutdown; never delete caller-owned paths."""
        self._sessions.clear()
        self._disposal_quarantine.clear()
        if not self._owns_base_workspace:
            return False
        if self.base_workspace.exists():
            _remove_owned_workspace_dir(self.base_workspace)
        return True

    def clear_sessions(self) -> int:
        """Dispose all in-memory applicant sessions, quarantining any partially failed deletions."""
        cleared = 0
        failed: list[str] = []
        pending: list[tuple[str, _SessionRecord]] = []
        for app_id, rec in list(self._sessions.items()):
            del self._sessions[app_id]
            self._disposal_quarantine[app_id] = rec
            pending.append((app_id, rec))
        for app_id, rec in list(self._disposal_quarantine.items()):
            if all(existing_id != app_id for existing_id, _ in pending):
                pending.append((app_id, rec))

        for app_id, rec in pending:
            if rec.workspace_dir.exists():
                try:
                    shutil.rmtree(rec.workspace_dir)
                except OSError as exc:
                    failed.append(f"{app_id}: {exc}")
                    continue
            self._disposal_quarantine.pop(app_id, None)
            cleared += 1
        if failed:
            raise RuntimeError(
                f"Incomplete session disposal for {len(failed)} session(s): {'; '.join(failed)}"
            )
        return cleared

    def _require_session(self, app_id: str) -> _SessionRecord:
        if not isinstance(app_id, str) or app_id not in self._sessions:
            raise KeyError(f"Application session '{app_id}' not found.")
        return self._sessions[app_id]

    def _require_usable_session(self, app_id: str) -> _SessionRecord:
        rec = self._require_session(app_id)
        if rec.repair_required:
            raise RuntimeError(
                rec.state.last_error
                or "Session workspace is in a repair-required state and must be reset."
            )
        return rec

    def get_session(self, app_id: str) -> ApplicantSessionState:
        return self._require_session(app_id).state.model_copy(deep=True)

    def start_application(
        self,
        scheme_id: str,
        as_of: Optional[str] = None,
    ) -> ApplicantSessionState:
        meta = get_scheme_metadata(scheme_id, packs_root=self.packs_root)
        effective_as_of = as_of or date.today().isoformat()
        date.fromisoformat(effective_as_of)

        app_id = f"app-{uuid.uuid4().hex[:12]}"
        ws_dir = self.base_workspace / app_id
        ws_dir.mkdir(parents=True, exist_ok=True)

        state = ApplicantSessionState(
            app_id=app_id,
            scheme_id=meta.scheme_id,
            as_of=effective_as_of,
            stage=WorkflowStage.SCHEME_SELECTED,
            scheme_metadata=meta,
        )
        self._sessions[app_id] = _SessionRecord(state=state, workspace_dir=ws_dir, packs_root=self.packs_root)
        return state.model_copy(deep=True)

    def select_scheme(self, app_id: str, scheme_id: str) -> ApplicantSessionState:
        rec = self._require_usable_session(app_id)
        meta = get_scheme_metadata(scheme_id, packs_root=rec.packs_root)
        rec.state.scheme_id = meta.scheme_id
        rec.state.scheme_metadata = meta
        rec.state.slot_statuses = []
        rec.state.audit_result = None
        rec.state.audit_stale = False
        rec.state.last_error = None
        for doc in rec.state.documents:
            if doc.state == DocumentLifecycleState.ACTIVE:
                doc.requested_slot_id = None
                doc.assigned_slot_id = None
                doc.slot_assignment_status = None
                doc.slot_id = _infer_slot_id(doc.file_name, meta)
        rec.state.stage = (
            WorkflowStage.READY_FOR_VALIDATION
            if rec.state.staged_documents
            else WorkflowStage.SCHEME_SELECTED
        )
        return rec.state.model_copy(deep=True)

    def add_documents(
        self, app_id: str, file_paths: List[str]
    ) -> tuple[ApplicantSessionState, UploadResult]:
        rec = self._require_usable_session(app_id)
        prev_stage = rec.state.stage
        prev_last_error = rec.state.last_error
        rec.state.stage = WorkflowStage.DOCUMENTS_BEING_ADDED
        accepted: List[str] = []
        rejected: List[RejectedFileInfo] = []

        active_lower_names = {
            d.stored_name.lower()
            for d in rec.state.documents
            if d.state == DocumentLifecycleState.ACTIVE
        }
        staging_dir = rec.workspace_dir / ".staging" / uuid.uuid4().hex[:12]
        batch_lower_names = set(active_lower_names)
        prepared: List[tuple[Path, Path, Path, str, int]] = []
        committed_dests: List[Path] = []
        files_committed = False

        try:
            staging_dir.mkdir(parents=True, exist_ok=True)
            # Phase 1: Validate and stage all accepted files before mutating workspace or session state
            for raw_path in file_paths:
                p = Path(raw_path)
                name = p.name or str(raw_path)
                if not p.is_file():
                    rejected.append(RejectedFileInfo(file_name=name, reason="File does not exist."))
                    continue
                if p.suffix.lower() not in _SUPPORTED_EXTENSIONS:
                    rejected.append(
                        RejectedFileInfo(
                            file_name=name,
                            reason=f"Unsupported file format '{p.suffix}'. Supported: PDF, PNG, JPG.",
                        )
                    )
                    continue
                size = p.stat().st_size
                if size == 0:
                    rejected.append(RejectedFileInfo(file_name=name, reason="File is empty (0 bytes)."))
                    continue
                if size > _MAX_FILE_BYTES:
                    rejected.append(RejectedFileInfo(file_name=name, reason="File exceeds 50MB limit."))
                    continue

                dest = rec.workspace_dir / p.name
                if p.name.lower() in batch_lower_names or dest.exists():
                    rejected.append(
                        RejectedFileInfo(
                            file_name=name,
                            reason=f"Document '{p.name}' already exists in active session; use replace_document to update it.",
                        )
                    )
                    continue

                temp_staged = staging_dir / f"{uuid.uuid4().hex}_{p.name}"
                shutil.copy2(p, temp_staged)
                file_hash = _compute_sha256(temp_staged)
                batch_lower_names.add(p.name.lower())
                prepared.append((p, temp_staged, dest, file_hash, size))

            # Phase 2: Controlled same-filesystem atomic commit with full rollback on error
            for p, temp_staged, dest, file_hash, size in prepared:
                committed_dests.append(dest)
                os.replace(str(temp_staged), str(dest))

            now_iso = datetime.now(timezone.utc).isoformat()
            for p, _temp_staged, _dest, file_hash, size in prepared:
                rec.state.documents.append(
                    DocumentVersionRecord(
                        doc_id=f"doc-{uuid.uuid4().hex[:12]}",
                        file_name=p.name,
                        stored_name=p.name,
                        slot_id=_infer_slot_id(p.name, rec.state.scheme_metadata),
                        version=1,
                        state=DocumentLifecycleState.ACTIVE,
                        sha256=file_hash,
                        size_bytes=size,
                        staged_at=now_iso,
                    )
                )
                active_lower_names.add(p.name.lower())
                accepted.append(p.name)

            if accepted:
                files_committed = True
                _refresh_staged_documents(rec)
                rec.state.audit_result = None
                rec.state.slot_statuses = []
                rec.state.audit_stale = False
        except Exception as upload_exc:
            rollback_failed = False
            for dest in committed_dests:
                if dest.exists():
                    try:
                        dest.unlink(missing_ok=True)
                    except OSError as unlink_exc:
                        rollback_failed = True
                        logger.warning("Failed to roll back committed file %s: %s", dest.name, unlink_exc)
            if rollback_failed:
                rec.repair_required = True
                rec.state.audit_result = None
                rec.state.slot_statuses = []
                rec.state.audit_stale = True
                rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
                rec.state.last_error = f"Upload rollback failed; session requires reset: {upload_exc}"
            else:
                rec.state.stage = prev_stage
                rec.state.last_error = prev_last_error
            raise
        finally:
            for _p, temp_staged, _dest, _h, _s in prepared:
                if temp_staged.exists():
                    try:
                        temp_staged.unlink(missing_ok=True)
                    except OSError as exc:
                        if not files_committed:
                            raise
                        logger.warning("Best-effort staging file cleanup failed for %s: %s", temp_staged.name, exc)
            if staging_dir.exists():
                try:
                    shutil.rmtree(staging_dir)
                except OSError as exc:
                    if not files_committed:
                        raise
                    logger.warning("Best-effort staging dir cleanup failed for %s: %s", staging_dir.name, exc)

        _refresh_staged_documents(rec)
        if rec.state.staged_documents:
            rec.state.stage = WorkflowStage.READY_FOR_VALIDATION
            rec.state.last_error = None if not rejected else "; ".join(f"{r.file_name}: {r.reason}" for r in rejected)
        else:
            rec.state.stage = WorkflowStage.RECOVERABLE_ERROR if rejected else WorkflowStage.SCHEME_SELECTED
            if rejected:
                rec.state.last_error = "; ".join(f"{r.file_name}: {r.reason}" for r in rejected)

        return rec.state.model_copy(deep=True), UploadResult(accepted=accepted, rejected=rejected)

    def _run_pipeline(
        self,
        rec: _SessionRecord,
        as_of_override: Optional[str] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> tuple[Any, Dict[Any, Any]]:
        pack_dir = resolve_scheme_pack_dir(rec.state.scheme_id, packs_root=rec.packs_root)
        allow_draft = rec.state.scheme_id == "generic.demo"
        effective_as_of = as_of_override or rec.state.as_of
        pipeline = AuditPipeline(
            as_of=date.fromisoformat(effective_as_of),
            pack_dir=pack_dir,
            allow_draft=allow_draft,
        )
        return pipeline.load_and_audit_packet(
            str(rec.workspace_dir),
            packet_id=rec.state.app_id,
            as_of=date.fromisoformat(effective_as_of),
            cancel_check=cancel_check,
        )

    def validate_documents(
        self,
        app_id: str,
        as_of: Optional[str] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> ApplicantSessionState:
        rec = self._require_usable_session(app_id)
        prev_as_of = rec.state.as_of
        prev_stage = rec.state.stage
        prev_last_error = rec.state.last_error
        prev_audit_result = rec.state.audit_result
        prev_slot_statuses = list(rec.state.slot_statuses)
        prev_audit_stale = rec.state.audit_stale

        if as_of is not None:
            date.fromisoformat(as_of)
        effective_as_of = as_of if as_of is not None else prev_as_of

        if not rec.state.staged_documents:
            rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
            rec.state.last_error = "No documents staged for validation."
            raise ValueError(rec.state.last_error)

        try:
            audit_res, _ = self._run_pipeline(
                rec, as_of_override=effective_as_of, cancel_check=cancel_check
            )
        except AuditCancelledError:
            rec.state.as_of = prev_as_of
            rec.state.stage = prev_stage
            rec.state.last_error = prev_last_error
            rec.state.audit_result = prev_audit_result
            rec.state.slot_statuses = prev_slot_statuses
            rec.state.audit_stale = prev_audit_stale
            raise
        except Exception as exc:
            rec.state.as_of = prev_as_of
            rec.state.audit_result = prev_audit_result
            rec.state.slot_statuses = prev_slot_statuses
            rec.state.audit_stale = prev_audit_stale
            rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
            rec.state.last_error = str(exc)
            raise

        rec.state.as_of = effective_as_of
        if effective_as_of != prev_as_of and rec.state.audit_result is not None:
            rec.state.audit_result = None
            rec.state.audit_stale = True
        rec.state.slot_statuses = list(audit_res.slot_statuses)
        has_slot_mismatch = _sync_slot_bindings_from_audit(rec, audit_res)
        needs_review = has_slot_mismatch or any(
            s.needs_review or s.action_required for s in audit_res.slot_statuses
        )
        rec.state.stage = WorkflowStage.REVIEW_REQUIRED if needs_review else WorkflowStage.VALIDATED
        rec.state.last_error = None
        return rec.state.model_copy(deep=True)

    def execute_scheme(
        self,
        app_id: str,
        as_of: Optional[str] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> ApplicantSessionState:
        rec = self._require_usable_session(app_id)
        prev_as_of = rec.state.as_of
        prev_stage = rec.state.stage
        prev_last_error = rec.state.last_error
        prev_audit_result = rec.state.audit_result
        prev_slot_statuses = list(rec.state.slot_statuses)
        prev_audit_stale = rec.state.audit_stale

        if as_of is not None:
            date.fromisoformat(as_of)
        effective_as_of = as_of if as_of is not None else prev_as_of

        if not rec.state.staged_documents:
            rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
            rec.state.last_error = "No documents staged for scheme execution."
            raise ValueError(rec.state.last_error)

        rec.state.stage = WorkflowStage.EXECUTING_SCHEME
        try:
            audit_res, _ = self._run_pipeline(
                rec, as_of_override=effective_as_of, cancel_check=cancel_check
            )
        except AuditCancelledError:
            rec.state.as_of = prev_as_of
            rec.state.stage = prev_stage
            rec.state.last_error = prev_last_error
            rec.state.audit_result = prev_audit_result
            rec.state.slot_statuses = prev_slot_statuses
            rec.state.audit_stale = prev_audit_stale
            raise
        except Exception as exc:
            rec.state.as_of = prev_as_of
            rec.state.audit_result = None
            rec.state.slot_statuses = []
            rec.state.audit_stale = True
            rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
            rec.state.last_error = str(exc)
            raise

        rec.state.as_of = effective_as_of

        public_dict = redact_audit_result_dict(audit_res.to_public_dict(canonical=True))
        rec.state.audit_result = public_dict
        rec.state.slot_statuses = list(audit_res.slot_statuses)
        rec.state.audit_stale = False
        has_slot_mismatch = _sync_slot_bindings_from_audit(rec, audit_res)
        has_review = (
            has_slot_mismatch
            or audit_res.overall_status != Readiness.NO_ISSUES_FOUND
            or any(
                f.resolved_status in (Status.REVIEW, Status.FAIL, Status.MISSING)
                for f in audit_res.findings
            )
        )
        rec.state.stage = WorkflowStage.REVIEW_REQUIRED if has_review else WorkflowStage.RESULTS_AVAILABLE
        rec.state.last_error = None
        return rec.state.model_copy(deep=True)

    def replace_document(
        self,
        app_id: str,
        new_file_path: str,
        target_doc_id: Optional[str] = None,
        slot_id: Optional[str] = None,
        reaudit: bool = True,
        allowed_source_root: Optional[Path] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> ApplicantSessionState:
        """Replace an active document with a new version, preserve history, and optionally re-audit."""
        rec = self._require_usable_session(app_id)
        if not target_doc_id and not slot_id:
            raise ValueError("Either target_doc_id or slot_id must be provided.")

        valid_slot_ids = {s.slot_id for s in rec.state.scheme_metadata.slots}
        if slot_id is not None and slot_id not in valid_slot_ids:
            raise ValueError(f"Unknown slot_id '{slot_id}' for scheme '{rec.state.scheme_id}'.")

        target_doc: Optional[DocumentVersionRecord] = None
        if target_doc_id is not None:
            matched = next((d for d in rec.state.documents if d.doc_id == target_doc_id), None)
            if matched is None:
                raise ValueError(f"Document '{target_doc_id}' not found in application '{app_id}'.")
            if matched.state != DocumentLifecycleState.ACTIVE:
                raise ValueError(
                    f"Document '{target_doc_id}' is already superseded and cannot be replaced."
                )
            if slot_id is not None and matched.slot_id is not None and matched.slot_id != slot_id:
                raise ValueError(
                    f"Document '{target_doc_id}' belongs to slot '{matched.slot_id}', not '{slot_id}'."
                )
            target_doc = matched
        else:
            candidates = [
                d
                for d in rec.state.documents
                if d.state == DocumentLifecycleState.ACTIVE and d.slot_id == slot_id
            ]
            if not candidates:
                raise ValueError(f"No active document is assigned to slot '{slot_id}'.")
            if len(candidates) > 1:
                raise ValueError(
                    f"Multiple active documents exist in slot '{slot_id}'; specify target_doc_id."
                )
            target_doc = candidates[0]

        if not isinstance(new_file_path, str) or not new_file_path.strip():
            raise ValueError("A replacement file path is required.")

        raw_path = Path(new_file_path)
        if allowed_source_root is not None:
            root = Path(allowed_source_root).resolve(strict=True)
            resolved_src = raw_path.resolve(strict=True)
            if resolved_src == root or not resolved_src.is_file() or not resolved_src.is_relative_to(root):
                raise ValueError("Replacement file is outside the managed workspace.")
        else:
            if not raw_path.is_file():
                raise ValueError(f"Replacement file does not exist: '{new_file_path}'.")
            resolved_src = raw_path.resolve(strict=True)

        if resolved_src.suffix.lower() not in _SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file format '{resolved_src.suffix}'. Supported: PDF, PNG, JPG."
            )
        size = resolved_src.stat().st_size
        if size == 0:
            raise ValueError("Replacement file is empty (0 bytes).")
        if size > _MAX_FILE_BYTES:
            raise ValueError("Replacement file exceeds 50MB limit.")
        if not _has_valid_file_signature(resolved_src):
            raise ValueError(
                f"Replacement file '{resolved_src.name}' failed file-signature validation."
            )

        staging_dir = rec.workspace_dir / ".staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        temp_staged = staging_dir / f"{uuid.uuid4().hex}_{resolved_src.name}"

        new_doc_id = f"doc-{uuid.uuid4().hex[:12]}"
        other_active_lower_names = {
            d.stored_name.lower()
            for d in rec.state.documents
            if d.state == DocumentLifecycleState.ACTIVE and d.doc_id != target_doc.doc_id
        }
        new_stored_name = (
            resolved_src.name
            if resolved_src.name.lower() not in other_active_lower_names
            else f"{new_doc_id}_{resolved_src.name}"
        )

        superseded_dir = rec.workspace_dir / ".superseded"
        superseded_dir.mkdir(parents=True, exist_ok=True)
        old_active_path = rec.workspace_dir / target_doc.stored_name
        if not old_active_path.is_file():
            raise ValueError(
                f"Original active file '{target_doc.stored_name}' is missing from the session workspace and cannot be archived."
            )
        archived_rel = f".superseded/{target_doc.doc_id}_{target_doc.file_name}"
        archived_abs = rec.workspace_dir / archived_rel
        new_active_path = rec.workspace_dir / new_stored_name

        try:
            shutil.copy2(resolved_src, temp_staged)
            file_hash = _compute_sha256(temp_staged)

            moved_old = False
            try:
                os.replace(str(old_active_path), str(archived_abs))
                moved_old = True
                os.replace(str(temp_staged), str(new_active_path))
            except Exception as move_exc:
                if moved_old and archived_abs.exists() and not old_active_path.exists():
                    try:
                        os.replace(str(archived_abs), str(old_active_path))
                    except Exception as restore_exc:
                        rec.repair_required = True
                        target_doc.state = DocumentLifecycleState.SUPERSEDED
                        target_doc.superseded_at = datetime.now(timezone.utc).isoformat()
                        target_doc.archived_path = archived_rel
                        _refresh_staged_documents(rec)
                        rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
                        rec.state.audit_result = None
                        rec.state.slot_statuses = []
                        rec.state.audit_stale = True
                        rec.state.last_error = (
                            f"Replacement failed and original file restoration failed; session requires reset: {restore_exc}"
                        )
                        raise RuntimeError(
                            f"Replacement failed ({move_exc}) and original file restoration failed ({restore_exc}); "
                            "session requires repair or reset."
                        ) from restore_exc
                raise
        finally:
            if temp_staged.exists():
                temp_staged.unlink(missing_ok=True)

        now_iso = datetime.now(timezone.utc).isoformat()
        requested_slot_id = (
            slot_id
            or target_doc.requested_slot_id
            or target_doc.slot_id
            or _infer_slot_id(resolved_src.name, rec.state.scheme_metadata)
        )

        target_doc.state = DocumentLifecycleState.SUPERSEDED
        target_doc.superseded_at = now_iso
        target_doc.replaced_by_doc_id = new_doc_id
        target_doc.archived_path = archived_rel

        new_doc = DocumentVersionRecord(
            doc_id=new_doc_id,
            file_name=resolved_src.name,
            stored_name=new_stored_name,
            slot_id=requested_slot_id,
            requested_slot_id=requested_slot_id,
            assigned_slot_id=None,
            slot_assignment_status="PENDING",
            version=target_doc.version + 1,
            state=DocumentLifecycleState.ACTIVE,
            sha256=file_hash,
            size_bytes=size,
            staged_at=now_iso,
            replaces_doc_id=target_doc.doc_id,
        )
        rec.state.documents.append(new_doc)
        _refresh_staged_documents(rec)

        # Invalidate stale audit & slot results immediately upon replacement
        rec.state.audit_result = None
        rec.state.slot_statuses = []
        rec.state.audit_stale = True
        rec.state.last_error = None
        rec.state.stage = WorkflowStage.READY_FOR_VALIDATION

        event = ReplacementEvent(
            event_id=f"rep-{uuid.uuid4().hex[:12]}",
            slot_id=requested_slot_id,
            replaced_doc_id=target_doc.doc_id,
            replacement_doc_id=new_doc.doc_id,
            replaced_file_name=target_doc.file_name,
            replacement_file_name=new_doc.file_name,
            timestamp=now_iso,
            reaudited=False,
        )
        rec.state.replacement_history.append(event)

        if not reaudit:
            return rec.state.model_copy(deep=True)

        rec.state.stage = WorkflowStage.EXECUTING_SCHEME
        try:
            audit_res, _ = (
                self._run_pipeline(rec, cancel_check=cancel_check)
                if cancel_check is not None
                else self._run_pipeline(rec)
            )
        except AuditCancelledError:
            rec.state.audit_result = None
            rec.state.slot_statuses = []
            rec.state.audit_stale = True
            rec.state.stage = WorkflowStage.READY_FOR_VALIDATION
            rec.state.last_error = None
            raise
        except Exception as exc:
            rec.state.audit_result = None
            rec.state.slot_statuses = []
            rec.state.audit_stale = True
            rec.state.stage = WorkflowStage.RECOVERABLE_ERROR
            rec.state.last_error = f"Replacement committed, but re-audit failed: {exc}"
            raise

        public_dict = redact_audit_result_dict(audit_res.to_public_dict(canonical=True))
        rec.state.audit_result = public_dict
        rec.state.slot_statuses = list(audit_res.slot_statuses)
        rec.state.audit_stale = False
        event.reaudited = True
        has_slot_mismatch = _sync_slot_bindings_from_audit(rec, audit_res)
        has_review = (
            has_slot_mismatch
            or audit_res.overall_status != Readiness.NO_ISSUES_FOUND
            or any(
                f.resolved_status in (Status.REVIEW, Status.FAIL, Status.MISSING)
                for f in audit_res.findings
            )
        )
        rec.state.stage = WorkflowStage.REVIEW_REQUIRED if has_review else WorkflowStage.RESULTS_AVAILABLE
        rec.state.last_error = None
        return rec.state.model_copy(deep=True)


def _is_pid_alive(pid: int) -> Optional[bool]:
    """Return True if alive, False if confirmed dead, or None if liveness is indeterminate."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    if sys.platform == "win32":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        ERROR_INVALID_PARAMETER = 87
        STILL_ACTIVE = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ctypes.set_last_error(0)
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            if err == ERROR_INVALID_PARAMETER:
                return False
            return None
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return None
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


def _remove_owned_workspace_dir(ws_dir: Path) -> None:
    """Remove applicant files before the owner marker so partial failures remain discoverable."""
    if ws_dir.is_symlink():
        ws_dir.unlink()
        return
    marker = ws_dir / ".docuready-sidecar-owner.json"
    for child in list(ws_dir.iterdir()):
        if child == marker:
            continue
        if child.is_symlink() or not child.is_dir():
            child.unlink()
        else:
            shutil.rmtree(child)
    if marker.exists() or marker.is_symlink():
        marker.unlink()
    ws_dir.rmdir()


def cleanup_orphaned_owned_workspaces(temp_root: Optional[Path] = None) -> int:
    """Remove orphaned manager-owned docuready-wf-* temp workspaces from confirmed-dead processes."""
    root = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir())
    if not root.is_dir():
        return 0
    removed = 0
    for candidate in root.iterdir():
        if candidate.is_symlink() or not candidate.is_dir() or not candidate.name.startswith("docuready-wf-"):
            continue
        marker = candidate / ".docuready-sidecar-owner.json"
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            meta = json.loads(marker.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(meta, dict) or meta.get("managed") is not True:
            continue
        pid = meta.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            logger.warning("Ignoring malformed owner PID %r in %s", pid, candidate.name)
            continue
        alive = _is_pid_alive(pid)
        if alive is not False:
            if alive is None:
                logger.warning("Preserving workspace %s because owner PID %s liveness is unknown", candidate.name, pid)
            continue
        try:
            _remove_owned_workspace_dir(candidate)
            removed += 1
        except OSError as exc:
            logger.warning("Failed to remove orphaned workflow workspace %s: %s", candidate.name, exc)
    return removed
