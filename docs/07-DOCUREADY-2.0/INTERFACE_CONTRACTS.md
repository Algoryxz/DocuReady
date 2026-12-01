# DocuReady 2.0 — Formal Interface Contracts (Work Package A8)

**Status:** Active Engineering Contract  
**Scope:** Python Backend (`src/docuready/`), JSON-RPC Sidecar (`sidecar/docuready_sidecar.py`), Electron Main/Preload (`apps/desktop/src/main/`, `preload.ts`), Shared TypeScript DTOs (`apps/desktop/src/shared/types.ts`).

---

## 1. Canonical Sidecar JSON-RPC Methods (`protocol: 1`)

Transport: UTF-8 JSON Lines over `stdin`/`stdout` (`MAX_REQUEST_BYTES = 1_048_576`). Diagnostics go exclusively to `stderr`.

| Method | Request `params` | Success `result` | Timeout (SidecarManager) |
|---|---|---|---|
| `health` | `{}` | `{ sidecar, protocol, engine_version, python, pdf_backend, ocr_available, ocr_languages, ocr_source, is_bundled, ocr_error, tesseract_version, tesseract_path }` | 5,000 ms |
| `cancel_audit` | `{ target_id: string, request_id?: string }` | `{ status: "cancelled", cancelled: true, target_id: string }` (target-bound cooperative cancellation; returns `NO_ACTIVE_AUDIT` if no matching active/queued operation exists; preserves persistent sidecar and `app-*` sessions) | 3,000 ms |
| `shutdown` | `{}` | `{ status: "shutting_down" }` (validates envelope before stopping reader, cancels queued/active operations, and logs any `cleanup_owned_workspace()` errors to `stderr` without failing the response) | 2,000 ms |
| `list_schemes` | `{}` | `{ schemes: SchemeMetadata[] }` | 15,000 ms |
| `get_scheme` | `{ scheme_id: string }` | `{ scheme: SchemeMetadata }` | 15,000 ms |
| `workflow_start` | `{ scheme_id: string, as_of?: string }` | `{ session: ApplicantSessionState }` | 15,000 ms |
| `workflow_select_scheme` | `{ app_id: string, scheme_id: string }` | `{ session: ApplicantSessionState }` | 15,000 ms |
| `workflow_add_documents` | `{ app_id: string, file_paths: string[] }` | `{ session: ApplicantSessionState, upload: UploadResult }` | 30,000 ms |
| `workflow_validate` | `{ app_id: string, as_of?: string }` | `{ session: ApplicantSessionState }` | 60,000 ms |
| `workflow_execute` | `{ app_id: string, as_of?: string }` | `{ session: ApplicantSessionState }` | 120,000 ms |
| `workflow_replace_document` | `{ app_id: string, file_path: string, target_doc_id?: string, slot_id?: string, reaudit?: boolean }` | `{ session: ApplicantSessionState }` | 120,000 ms |
| `workflow_get_session` | `{ app_id: string }` | `{ session: ApplicantSessionState }` | 15,000 ms |
| `audit_packet` | `{ packet_dir: string, packet_id?: string, as_of: string, scheme_id?: string, pack_dir?: string, allow_draft?: boolean, use_legacy_validator?: boolean }` | `{ audit: RedactedAuditResult, documents: ExtractedDocumentSummary[] }` | 120,000 ms |

---

## 2. Electron IPC Channels & Preload Bridge (`window.docureadyDesktop`)

Every IPC channel validates `validateIpcSender()` before executing business logic. Preload (`apps/desktop/src/preload.ts`) exposes a frozen `DocuReadyBridge` via `contextBridge.exposeInMainWorld` with zero unrestricted Node/filesystem access.

| Preload Method | IPC Channel | Payload / Validation |
|---|---|---|
| `getEngineHealth()` | `engine:get-health` | — |
| `listSchemes()` | `schemes:list` | — |
| `startApplication(schemeId, asOf?)` | `workflow:start` | Non-empty `schemeId` |
| `selectScheme(appId, schemeId)` | `workflow:select-scheme` | Non-empty `appId`, `schemeId` |
| `addWorkflowDocuments(appId, documentIds)` | `workflow:add-documents` | Non-empty `appId`, non-empty `documentIds[]`; staged in `WorkspaceManager.stageWorkflowDocuments` with `finally` cleanup |
| `validateWorkflowDocuments(appId, asOf?)` | `workflow:validate` | Non-empty `appId`, optional ISO `asOf` (`YYYY-MM-DD`) |
| `executeWorkflowScheme(appId, asOf?)` | `workflow:execute` | Non-empty `appId`, optional ISO `asOf` (`YYYY-MM-DD`); caches validated `RedactedAuditResult` for `report:export` |
| `replaceWorkflowDocument(options)` | `workflow:replace-document` | `appId` (`^app-[a-f0-9]{12}$`), `documentId` (`doc-*`), **mutually exclusive** `targetDocId` or `slotId`, strict `boolean` `reaudit`; staged with `finally` cleanup |
| `getWorkflowSession(appId)` | `workflow:get-session` | Non-empty `appId` |
| `selectDocuments()` | `documents:select` | OS file dialog (`pdf`, `png`, `jpg`, `jpeg`), size/signature validated |
| `getDocumentBinary(documentId)` | `documents:get-binary` | Opaque `documentId`, traversal rejected |
| `createPacket(options)` | `packet:create` | Non-empty `doc-*` IDs, optional `schemeId`, `asOf` (`YYYY-MM-DD`) |
| `startAudit(packetId)` / `cancelAudit` / `getAuditStatus` | `audit:start` / `audit:cancel` / `audit:get-status` | `pkt-*` or `app-*` ID |
| `exportReport(options)` | `report:export` | `pkt-*` or `app-*` ID; `format` strictly `"json" \| "markdown"`; `assertRedactedAuditResult()` required |
| `getDiagnosticReport()` | `diagnostics:get-report` | Zero-PII runtime metadata |
| `clearSession()` | `session:clear` | Cancels in-flight jobs & purges workspaces |

---

## 3. Field Types, Nullability & Canonical Enums

- **`Readiness`:** `"NOT_READY" | "NEEDS_CHECKS" | "NO_ISSUES_FOUND"`
- **`CanonicalFindingStatus` (`domain.enums.Status`):** `"FAIL" | "WARN" | "REVIEW" | "PASS" | "MISSING" | "NOT_APPLICABLE"`
- **`FindingSeverity` (`domain.models.Severity`):** `"FATAL" | "CRITICAL" | "REVIEW" | "WARNING" | "INFO"`
- **`MatchGrade` (`domain.enums.MatchGrade`):** `"EXACT" | "COMPATIBLE" | "CONFLICT" | "AMBIGUOUS"`
- **`SlotState` (`domain.enums.SlotState`):** `"VALID" | "MISSING" | "OPTIONAL_ABSENT" | "MISMATCHED" | "UNCERTAIN" | "DUPLICATE" | "UNSUPPORTED"`
- **`DocumentLifecycleState`:** `"ACTIVE" | "SUPERSEDED"`
- **`WorkflowStage`:** `"NO_APPLICATION" | "APPLICATION_INITIALIZED" | "SCHEME_SELECTED" | "DOCUMENTS_BEING_ADDED" | "READY_FOR_VALIDATION" | "VALIDATED" | "EXECUTING_SCHEME" | "RESULTS_AVAILABLE" | "REVIEW_REQUIRED" | "RECOVERABLE_ERROR"`

### `RedactedAuditResult` (`AuditResult.to_public_dict()` → `redact_audit_result_dict()`)
- **Required:** `packet_id: string`, `scheme_name: string`, `readiness_score: number`, `overall_status: Readiness`, `readiness: Readiness` (must equal `overall_status`), `findings: RedactedFinding[]`, `summary_counts: Record<CanonicalFindingStatus, number>` (exact 6 keys, non-negative integers).
- **Conditional:** `execution_time_ms?: number` & `timestamp?: string` (omitted when `canonical=True`), `as_of?: string`, `demo_snapshot_disclaimer?: { title: string, body: string }`, `slot_statuses?: SlotStatusSummary[]`.
- **Forbidden at Boundary:** `documents` (returned separately by `audit_packet`), `pack_status`, `legacy_overall_status_snapshot`, `legacy_readiness_score_snapshot`, `legacy_status_snapshot`, `legacy_penalty_snapshot`.

### `SlotStatusSummary`
- Required: `slot_id`, `display_name`, `scheme_id`, `required: boolean`, `state: SlotState`, `satisfied: boolean`, `assigned_document: string | null`, `detected_type: string | null`, `duplicate_documents: string[]`, `reason_code: string | null`, `reason: string`, `needs_review: boolean`, `action_required: boolean`.

### `EvidenceProvenanceDTO`
- Required: `document_type: string`, `file_name: string`, `page_number: number | null`, `bounding_box: number[] | null`, `raw_snippet: "" | "[REDACTED EVIDENCE SNIPPET]"`, `extracted_field: string`, `extraction_method: string`, `ocr_confidence: number | null`.
- Optional: `ocr_lang?: string`.

---

## 4. Request & Response Validation

- **Sidecar Boundary (`SidecarManager`):**
  - `executeAudit()` validates `response.result?.audit` via `assertRedactedAuditResult()`.
  - `validateWorkflowSession()` validates every session-returning workflow RPC (`startApplication`, `selectScheme`, `addWorkflowDocuments`, `validateWorkflowDocuments`, `executeWorkflowScheme`, `replaceWorkflowDocument`, `getWorkflowSession`) and runs `assertRedactedAuditResult()` whenever `audit_result` is non-null.
- **Workspace Containment:** `_workspace_path()` and `_workspace_file_path()` in `sidecar/docuready_sidecar.py` resolve paths strictly (`strict=True`) and reject paths/symlinks outside `DOCUREADY_WORKSPACE_ROOT`.

---

## 5. Error Codes

- `REQUEST_TOO_LARGE`, `INVALID_ENCODING`, `INVALID_REQUEST`, `INVALID_PROTOCOL_VERSION`, `WORKSPACE_VIOLATION`, `UNSUPPORTED_METHOD`, `SESSION_EXPIRED` (`KeyError` on unknown `app_id`), `REQUEST_FAILED` (generic sanitized message; raw exception text logged to `stderr` only).

---

## 6. Session, Document & Replacement Lifecycles

1. **Session Lifecycle:** In-memory, workspace-isolated sessions (`app-<12-hex>`) in `ApplicantWorkflowManager`; lost on sidecar restart (`SESSION_EXPIRED`).
2. **Document Lifecycle:** `add_documents()` creates `DocumentVersionRecord` (`version=1`, `state=ACTIVE`, `sha256`, `size_bytes`).
3. **Replacement Lifecycle (`replace_document()`):**
   - Verifies target active document exists on disk (`old_active_path.is_file()`) before any move.
   - Stages new file in `.staging/` with `finally` cleanup, validates extension/size/magic bytes, uses collision-safe `stored_name`, archives prior file in `.superseded/<doc_id>_<file_name>`, marks old record `SUPERSEDED` (`replaced_by_doc_id`, `superseded_at`, `archived_path`), creates new `ACTIVE` record (`version + 1`, `replaces_doc_id`), appends `ReplacementEvent`, invalidates stale `audit_result = None` / `slot_statuses = []` / `audit_stale = True`, and optionally re-audits via `PackExecutionEngine`.
   - Reconciles `requested_slot_id`, `assigned_slot_id`, and `slot_assignment_status` (`MATCHED`, `DISAGREES`, `UNRESOLVED`) against actual `PackExecutionEngine` `slot_statuses`.

---

## 7. Report Export, Redaction Boundaries & Versioning

- **Redaction Boundaries:** `redact_audit_result_dict()` deep-copies and masks PII in `message`, `remediation`, `evidence[].file_name`, and sets `evidence[].raw_snippet = "[REDACTED EVIDENCE SNIPPET]"`. `generate_readiness_summary_markdown(..., redact=True)` applies `redact_text_pii` to both `f.message` and `f.remediation`.
- **Report Export (`report:export`):** Accepts only `"json" | "markdown"`, validates payload via `assertRedactedAuditResult()`, and preserves the offline pre-flight disclaimer.
- **Versioning & Compatibility:** `PROTOCOL_VERSION = 1`. Breaking DTO or RPC changes require incrementing `PROTOCOL_VERSION` or preserving backward-compatible optional fields and updating `types.ts` + this document together.
