# NIRMAN 6.0 → Canonical DocuReady Feature Migration Report

**Integration Branch:** `integration/nirman-docuready-consolidation`  
**Destination Baseline (`origin/main`):** `8a4caac54e258c2bbf7170759da154cbcad4e174` (PR #102)  
**Source Repository (`Smarak-padhi/Nirman_6.0`):**  
- `Deeptiman`: `4a1905455bd46ee86ae200e315c1802597b1a3f6`  
- `algoryxz`: `abc95e3bcd089ab37adfbc52ddd0611e54efff47`  
- `integration/algoryxz-docs-20261129`: `1f618f414718c9be4627424d9a31efa703abc28a`  

---

## 1. Summary of Consolidated Work

All completed and compatible DocuReady engineering work from NIRMAN 6.0 has been consolidated onto `integration/nirman-docuready-consolidation` without overwriting `origin/main` improvements (PRs #100, #101, #102) and without importing NIRMAN-specific competition/submission files.

### Preserved (Already Present on `origin/main`)
- **A1 (Loop 03 Memory Stability < 10 MB)** and **A2 (Loop 04 Deskew Memory Stability < 50 MB)**: Already integrated via PR #100 (`c3d48ab`) and PR #102 (`8a4caac`); preserved intact with zero regression.
- **Golden Baseline (`tests/golden/legacy_v0/GOLDEN_BASELINE.json`)**: Preserved bit-for-bit (`SHA-256: E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9`).

### Newly Integrated into Canonical `DocuReady`
- **A3 (CI Reproducibility & Python 3.11–3.14 Matrix):** Updated `.github/workflows/tests.yml` CLI audit verification to handle `PackExecutionEngine` exit codes (`0` or `1`) and JSON output validation; updated `.github/workflows/windows-release-qualification.yml` to trigger on `packs/**` and run `npm run test:fast` + `tests/packaged_sidecar.test.ts`.
- **A4 (`PackExecutionEngine` Default & Frozen Packs Bundling):** Ported default `PackExecutionEngine` wiring across `src/docuready/pipeline.py`, `src/docuready/interfaces/cli.py`, `sidecar/docuready_sidecar.py`, and `sidecar/docuready_sidecar.spec` (from `algoryxz` `abc95e3`, bundling `packs/` for PyInstaller frozen runtime), preserving explicit `use_legacy_validator=True` / `--legacy-validator` compatibility and adding `test_a4_pack_default_pipeline.py` & `test_package_contract.py`.
- **A5 (Document Slot Classification, Eligibility & Desktop UI):** Ported `SlotState`, `SlotStatusSummary`, `PackExecutionEngine` slot validation, `DocumentNav.tsx` slot checklist & `.slot-*` CSS, `test_a5_document_slots.py`, and `document_nav.test.ts`.
- **A6 (Complete Applicant Workflow):** Ported `ApplicantWorkflowManager` (`src/docuready/workflow.py`), sidecar `workflow_*` handlers, `WorkspaceManager.stageWorkflowDocuments()`, `SidecarManager` workflow methods, Electron `workflow:*` IPC, preload bridge, renderer integration (`main.tsx`), `test_a6_applicant_workflow.py`, `a6_ipc_preload.test.ts`, and `a6_workflow_e2e.test.ts`.
- **A7 (Phases 1–3: Document Replacement, Desktop UI/IPC, Export Redaction & DTO Hardening — `IN PROGRESS`):**
  - Phase 1: `DocumentLifecycleState.SUPERSEDED`, `DocumentVersionRecord`, `ReplacementEvent`, `replace_document()`, `.superseded/` archiving, stale-result invalidation, missing-original-file check, and slot-assignment reconciliation (`test_a7_phase1_document_replacement.py`).
  - Phase 2: `workflow:replace-document` IPC, preload bridge, `DocumentReplacementPanel.tsx`, `a7_replacement_ipc_preload.test.ts`, `document_replacement.test.ts`, and `packaged_sidecar.test.ts` replacement coverage.
  - Phase 3: `src/docuready/report/exporter.py` `f.remediation` Markdown redaction fix, exact Python-to-TypeScript enum/DTO alignment (`CanonicalFindingStatus`, `FindingSeverity`, `MatchGrade`, `SlotStatusSummary` nullability, `SummaryCounts` exactness), `isRedactedAuditResult()` / `assertRedactedAuditResult()`, `SidecarManager.validateWorkflowSession()` across all workflow methods, `report:export` strict validation, `test_a7_phase3_report_redaction.py`, and `a7_report_export_dto.test.ts`.
- **Additional Fixes (`algoryxz` `1d0199c`):** Ported source-mode `sys.path` guard in `sidecar/docuready_sidecar.py` and Indic applicant name extraction/cross-script normalization (`extractor.py`, `normalizer.py`, `test_indic_applicant_extraction.py`, `test_normalizer.py`).

### Excluded
- NIRMAN-only branch workflows (`deeptiman-fast-ci.yml`), NIRMAN progress/submission docs (`DEEPTIMAN_*.md`, `algoryxz.txt`), binary `sidecar/tessdata_extra/*.traineddata`, and unimplemented `DI-01`–`DI-11` roadmap proposals (preserved as deferred roadmap items only).

---

## 2. Verification Summary

- **Pack Linter:** `docuready packs lint packs --allow-draft` — 2 packs inspected, 0 errors.
- **Python Suites (`test_loop03_skew_recovery.py`, `test_loop04_deskew_reliability.py`, `test_a4_*`, `test_a5_*`, `test_a6_*`, `test_a7_*`, `test_redaction_safe_logging.py`, `test_golden_baseline.py`, `test_indic_applicant_extraction.py`, `test_normalizer.py`, `test_package_contract.py`):** **99 passed, 1 skipped** in `56.76s` (1 local Tesseract skip).
- **Desktop (`lint:types`, `test:fast`, `npm test`, Vite renderer build):**
  - `npm run lint:types`: `0` errors.
  - `npm test`: **47 passed, 0 failed** in `33.08s` (including `a8_e2e_acceptance.test.ts`).
  - `npx vite build --config vite.renderer.config.ts`: built in `548ms`.
- **PyInstaller Packaged Sidecar Qualification (`PyInstaller 6.22.3`):**
  - Built `sidecar/docuready_sidecar.spec` -> `docuready_sidecar.exe` (`18,028,981` bytes) with bundled `packs/generic.demo`, `packs/odisha.subhadra`, and `tesseract/tesseract.exe` (`5.4.0.20240606`).
  - `packaged_sidecar.test.ts`: **1 passed, 0 failed** (`10.64s`, including `workflow_replace_document` success + recoverable failure).
  - Isolated clean-temp-dir run (`cwd=%TEMP%`, `PYTHONPATH=""`): `health`, `list_schemes`, `get_scheme("odisha.subhadra")`, and `shutdown` all succeeded with exit code `0`.
- **A8 Formal Contracts & E2E Acceptance:**
  - Created `docs/07-DOCUREADY-2.0/INTERFACE_CONTRACTS.md`, `tests/test_a8_contract_and_e2e.py` (**2 passed**), and `apps/desktop/tests/a8_e2e_acceptance.test.ts`.
- **Licensing Gate (`LICENSING_REVIEW_REPORT.md`):**
  - Documented `pymupdf==2.1` (AGPLv3) provenance and obligations; gate remains **`OPEN`**.

---

## 3. Remaining Limitations & Deferred Work

- **A7 Status:** Remains **`IN PROGRESS`** pending final integrated review and live Electron `BrowserWindow` interactive click-through verification (component/IPC/sidecar/Python chains are tested; live GUI window click-through was not run).
- **DI-01–DI-11:** Deferred intelligence expansion roadmap items; not implemented in this consolidation.
- **AGPLv3 / PyMuPDF Licensing Gate:** Remains `OPEN` (`LICENSING_DECISION.md`).

---

## 4. PR #105 CodeRabbit Review Disposition (19/19 Threads)

| # | Finding | Valid? | Fix / Disposition | Regression Test | Evidence |
|---|---|---|---|---|---|
| 1 | Case-only Windows filename collisions during workflow staging/upload | Yes | Normalized case-insensitive collision checks in `WorkspaceManager.stageWorkflowDocuments` (`workspace.ts`) & `ApplicantWorkflowManager.add_documents` (`workflow.py`) | `workspace.test.ts`, `test_pr105_coderabbit_remediation.py` | `npm test` (49/49), `pytest` (10/10) |
| 2 | Workflow `asOf` / `as_of` not propagated through `validate` / `execute` | Yes | Added optional `as_of` / `asOf` to `workflow.py`, `docuready_sidecar.py`, `types.ts`, `preload.ts`, `sidecar.ts`, `ipc.ts`, `main.tsx` | `a7_report_export_dto.test.ts`, `test_pr105_coderabbit_remediation.py` | `npm test` (49/49), `pytest` (10/10) |
| 3 | `audit:cancel` & `report:export` failed for `app-*` workflow sessions | Yes | Cached validated `RedactedAuditResult` for `app-*` in `ipc.ts`; updated `audit:cancel` & `renderer/main.tsx` | `a7_report_export_dto.test.ts` | `npm test` (49/49) |
| 4 | Sidecar `shutdown` leaked internally-created temp `ApplicantWorkflowManager` workspace | Yes | Added `_owns_base_workspace` & `cleanup_owned_workspace()` in `workflow.py`, invoked on sidecar `shutdown` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 5 | `redact_audit_result_dict` left `slot_statuses[].assigned_document`, `duplicate_documents`, `reason` & applicant filenames unmasked | Yes | Added `_redact_evidence_filename()` and masked `slot_statuses` fields in `src/docuready/report/redact.py` | `tests/test_a7_phase3_report_redaction.py` | `pytest` (26/26 privacy suite) |
| 6 | Incomplete `RedactedFinding` fixture in `finding_panel.test.ts` | Yes | Completed required `message`, `evidence`, `remediation`, `statutory_reference`, `reason_code` fields | `apps/desktop/tests/finding_panel.test.ts` | `npm run lint:types` (0 errors), `npm test` |
| 7 | Bare `नाम`/`ନାମ` regex matched parent-name lines before applicant name | Yes | Anchored bare generic labels to line start (`^\s*(?:नाम\|ନାମ)\s*[:\|\-]\s*([^\n,;]+)`) in `extractor.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 8 | CLI `--pack` passed `pack=loaded_pack`, dropping `sources.yaml` | Yes | Passed `pack_dir=ocr_pack_path` to `AuditPipeline` in `src/docuready/interfaces/cli.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 9 | `_script_set()` grouped Bengali/Gujarati/etc. into `INDIC_OTHER` | Yes | Separated Unicode Indic script blocks (`BENGALI`, `GURMUKHI`, `GUJARATI`, `TAMIL`, `TELUGU`, `KANNADA`, `MALAYALAM`) in `normalizer.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 10 | `normalize_name()` split Indic words on internal ZWNJ/ZWJ | Yes | Ignored `\u200c` / `\u200d` inside `normalize_name()` in `src/docuready/normalize/normalizer.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 11 | Wheel installation lacked bundled `generic.demo` default pack | Yes | Bundled `src/docuready/_bundled_packs/generic.demo`, updated `pyproject.toml`, `MANIFEST.in`, `pipeline.py`, `workflow.py` | Isolated wheel install + `docuready audit --json` | Wheel CLI exited `1` (`NEEDS_CHECKS`) with `PYTHONPATH=""` |
| 12 | `replace_document_and_reaudit()` dropped `duplicate_slots` | Yes | Tracked `_last_duplicate_slots` and added `duplicate_slots` param in `src/docuready/pipeline.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 13 | `.jpeg` files skipped in `load_and_audit_packet()` scan | Yes | Added `".jpeg"` to `load_and_audit_packet()` in `src/docuready/pipeline.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 14 | `list_available_schemes()` failed entirely if one pack directory was incomplete | Yes | Added per-pack `(PackLoadError, ValueError, OSError)` guard with warning log in `workflow.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 15 | `select_scheme()` retained stale slot bindings (`requested_slot_id`, etc.) | Yes | Cleared `requested_slot_id`, `assigned_slot_id`, `slot_assignment_status` on active docs in `workflow.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 16 | Partial batch failure in `add_documents()` left stale `audit_result` | Yes | Committed each accepted file atomically and invalidated `audit_result` per accepted file in `workflow.py` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 17 | Duplicate collision check & `.staging/` cleanup in `add_documents()` | Yes | Checked `active_lower_names` / `dest.exists()` before copying and wrapped `.staging/` cleanup in `finally` | `test_pr105_coderabbit_remediation.py` | `pytest` (10/10) |
| 18 | `handleInspectEvidence` / `handleSelectFinding` kept stale `targetPage` when `pageNumber` was `null` | Yes | Reset `setTargetPage(1)` when `pageNumber` is null/absent in `apps/desktop/src/renderer/main.tsx` | Typecheck + Vite build | `npm run lint:types`, `vite build` |
| 19 | Silent `return;` on missing synthetic fixtures in `a8_e2e_acceptance.test.ts` | Yes | Replaced silent skip with explicit `assert.ok(existsSync.existsSync(...))` | `apps/desktop/tests/a8_e2e_acceptance.test.ts` | `npm test` (49/49) |

---

## 5. Final Review Inventory (21 Active Threads on `d813357`)

| # | Thread ID | File & Line | Finding | Disposition | Regression Test |
|---|---|---|---|---|---|
| 1 | `PRRT_kwDOVtR1gc69dKBh` | `apps/desktop/src/main/ipc.ts:121` | Stale export cache on failed `workflow:replace-document` / `workflow:execute` / date-changing `workflow:validate` | Fixed (delete `auditResults` before dispatch) | `a7_report_export_dto.test.ts` |
| 2 | `PRRT_kwDOVtR1gc69dKBt` | `apps/desktop/src/main/ipc.ts:380` | `audit:cancel` killed persistent sidecar | Already fixed in `d813357`; hardened in this pass | `workflow_lifecycle.test.ts` |
| 3 | `PRRT_kwDOVtR1gc69dKB3` | `apps/desktop/src/renderer/main.tsx:477` | `Refresh Session` could leave `currentPacket` owning workflow export | Fixed (`auditSourceId` + clearing `currentPacket`) | `npm run lint:types` + `vite build` |
| 4 | `PRRT_kwDOVtR1gc69dKCC` | `sidecar/docuready_sidecar.py:206` | `cleanup_owned_workspace()` `PermissionError` broke `shutdown` | Fixed (`try/except` logging to `stderr`) | `test_sidecar_shutdown_survives_cleanup_permission_error` |
| 5 | `PRRT_kwDOVtR1gc69dKC0` | `src/docuready/_bundled_packs/generic.demo/pack.yaml:283` | `RULE-MRK-01` cited `"Clause 5.2"` vs `SRC-MRK-01` `"Section 4.2"` | Fixed in both `packs/` and `_bundled_packs/` | `test_generic_demo_pack_and_bundled_pack_are_identical_and_mrk01_consistent` |
| 6 | `PRRT_kwDOVtR1gc69dKDA` | `src/docuready/ingest/extractor.py:958` | Table borders `\| नाम: ... \|` & empty-label fallback | Fixed regex (`(?:\|\s*)?...([^\n,;\|]*)`) | `test_indic_table_and_empty_label_extraction` |
| 7 | `PRRT_kwDOVtR1gc69dKDN` | `src/docuready/normalize/normalizer.py:192` | Cross-script comparison emitted `status: "FAIL"` | Fixed (`status: "REVIEW"`) + updated `test_normalizer.py` | `test_cross_script_returns_review_not_fail` |
| 8 | `PRRT_kwDOVtR1gc69dKDZ` | `src/docuready/pipeline.py:42` | Drift risk between `packs/generic.demo` and `_bundled_packs/generic.demo` | Added byte-for-byte sync test | `test_generic_demo_pack_and_bundled_pack_are_identical_and_mrk01_consistent` |
| 9 | `PRRT_kwDOVtR1gc69dKDf` | `src/docuready/pipeline.py:178` | `replace_document_and_reaudit` lost `duplicate_slots` on new `packet_id` | Fixed (`_latest_duplicate_slots` fallback) | `test_replace_document_and_reaudit_preserves_duplicate_slots_across_new_packet_id` |
| 10 | `PRRT_kwDOVtR1gc69dKDq` | `src/docuready/report/redact.py:203` | Generic `[REDACTED DOCUMENT]` broke multi-doc linking | Added opaque `document_ref` / `docRef` + `findMatchingDocumentForEvidence` | `test_redacted_evidence_emits_distinct_opaque_document_refs`, `evidence.test.ts` |
| 11 | `PRRT_kwDOVtR1gc69dKD2` | `src/docuready/workflow.py:513` | `validate_documents` with new `as_of` left prior `audit_result` valid | Fixed (invalidate `audit_result` & set `audit_stale=True`) | `test_workflow_cancellation_preserves_date_error_and_replacement_reaudit` |
| 12 | `PRRT_kwDOVtR1gc69fMzt` | `apps/desktop/src/main/sidecar.ts:639` | `rejectAllPending()` aborted unrelated concurrent requests | Fixed (`activeAuditRequests` + `rejectPendingRequest`) | `workflow_lifecycle.test.ts` (`A1 + A6`) |
| 13 | `PRRT_kwDOVtR1gc69fMzy` | `apps/desktop/tests/workflow_lifecycle.test.ts:390` | Test didn't assert `stage === READY_FOR_VALIDATION` & `audit_result === null` | Fixed assertions in `workflow_lifecycle.test.ts` | `workflow_lifecycle.test.ts` |
| 14 | `PRRT_kwDOVtR1gc69fMz2` | `apps/desktop/tests/workflow_lifecycle.test.ts:420` | `os.tmpdir()` diff could see concurrent test dirs | Scoped & documented in `workflow_lifecycle.test.ts` | `workflow_lifecycle.test.ts` |
| 15 | `PRRT_kwDOVtR1gc69fMz8` | `sidecar/docuready_sidecar.py:193` | `cancel_audit` didn't verify `target_id` | Fixed (`_signal_target_cancel` + `NO_ACTIVE_AUDIT`) | `test_sidecar_cancel_target_binding_and_edge_cases` |
| 16 | `PRRT_kwDOVtR1gc69fMz_` | `sidecar/docuready_sidecar.py:458` | Queued audit lacked registered `cancel_event` before worker start | Fixed (`_register_operation` before `work_queue.put`) | `test_sidecar_queued_cancellation_and_shutdown_matrix` |
| 17 | `PRRT_kwDOVtR1gc69fM0F` | `sidecar/docuready_sidecar.py:606` | Invalid `shutdown` frame stopped reader before validation | Fixed (`_validate_envelope_for_reader` before shutdown) | `test_sidecar_queued_cancellation_and_shutdown_matrix` |
| 18 | `PRRT_kwDOVtR1gc69fM0L` | `sidecar/docuready_sidecar.py:605` | `shutdown` only signalled active audit, not queued ones | Fixed (`_SHUTDOWN_EVENT` + `_signal_all_active_cancel`) | `test_sidecar_queued_cancellation_and_shutdown_matrix` |
| 19 | `PRRT_kwDOVtR1gc69fM0S` | `src/docuready/pipeline.py:172` | Cancellation during `validate_packet()` still returned result | Fixed post-validation `cancel_check` in `pipeline.py` | `test_pipeline_cancellation_after_final_validation_commits_nothing` |
| 20 | `PRRT_kwDOVtR1gc69fM0f` | `src/docuready/workflow.py:525` | Cancelled audit overwrote `rec.state.as_of` | Fixed attempt-local `effective_as_of` | `test_workflow_cancellation_preserves_date_error_and_replacement_reaudit` |
| 21 | `PRRT_kwDOVtR1gc69fM0n` | `src/docuready/workflow.py:524` | Cancelled retry cleared `last_error` | Fixed (`rec.state.last_error = prev_last_error`) | `test_workflow_cancellation_preserves_date_error_and_replacement_reaudit` |
