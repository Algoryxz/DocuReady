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
