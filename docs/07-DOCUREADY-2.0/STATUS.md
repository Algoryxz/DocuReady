# DocuReady 2.0 — Status Tracker

**Last Updated:** 7 December 2026
**Previous Baseline SHA:** `5e13a606de7cd771636076eda5ff116951e6ee27` (PR #107)
**Updated `origin/main` SHA:** `2e57496409b915037b62f2f030849a84526c5a99` (PR #108)
**Historical Gate Status:** See [../STATUS.md](../STATUS.md) for Loop 1–47 / Gate G0–G5 records.

---

## Active Workstreams

| Workstream | Owner | Branch (Proposed if not yet created) | PR / Historical Ref | State | Blockers / Notes |
|---|---|---|---|---|---|
| **Docs & Baseline** | Team | `docs/docuready-2.0-kickoff-baseline` | [PR #99](https://github.com/Algoryxz/DocuReady/pull/99) (`merged`, `9e2b4cf`) | `merged` | Merged to `main` (`9e2b4cf`) as shared DocuReady 2.0 baseline. |
| **CI Memory Stability** | Antigravity | `fix/ci-memory-stability-docuready-2` | [PR #100](https://github.com/Algoryxz/DocuReady/pull/100) (`merged`, `c3d48ab`, head `bf045e2`) | `merged` | Stabilized Loop 03/04 memory tests and PIL lifecycle cleanup. Passed `CI Tests` ([46151091128](https://github.com/Algoryxz/DocuReady/actions/runs/46151091128), Python 3.11–3.14) and `Windows desktop release qualification` ([46151091118](https://github.com/Algoryxz/DocuReady/actions/runs/46151091118)). Follow-up Loop 03 test-validity hardening on `fix/loop03-memory-test-validity`. |
| **CI/CD → Frontend & QA** | Deepti | `fix/ci-cd-deepti` *(proposed)* | [PR #94](https://github.com/Algoryxz/DocuReady/pull/94) (`merged`, `b66b82b`) | `active` | Phase 1: CI/CD & Windows release pipeline (PR #94 merged). Phase 2: pair with Frontend owner on integration & QA. |
| **Testing & Quality** | Akriti | `feat/t4-2-indic-ocr-evaluation-corpus` | [PR #101](https://github.com/Algoryxz/DocuReady/pull/101) (`merged`, `f85e46a`) | `active` | PR #95 Indic dedup & PR #101 T4.2 Indic OCR evaluation corpus merged; Akriti's full 24-document paired OCR accuracy benchmark remains pending. |
| **Backend & Doc Intelligence** | Susmita | `feat/backend-susmita` *(proposed)* | — | `ready` | Own `src/docuready/**`, `sidecar/`, `packs/**`, API contracts, extraction/normalization/validation & regression compatibility. |
| **Frontend & Electron** | Project frontend owner | `feat/frontend-electron` *(proposed)* | — | `ready` | Own `apps/desktop/**`, Evidence Review Workspace, doc nav & finding-panel workflows, backend integration, Windows installer & `site/` download section. |
| **NIRMAN 6.0 Consolidation (A1–A7)** | Antigravity | `integration/nirman-docuready-consolidation` | [PR #105](https://github.com/Algoryxz/DocuReady/pull/105) (`merged`, `865e03c`) | `merged` | Merged to `main` (`865e03c`). Consolidated A1–A6, A7 Phases 1–3, A8 formal contracts & E2E acceptance, Indic extraction/normalization, and PyInstaller sidecar qualification. **A7 live interactive Electron GUI acceptance remains `NOT RUN — MANUAL WINDOWS SESSION REQUIRED`** (`docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md`); **Licensing Gate** (`RELEASE_DECISIONS_REQUIRED.md`) remains `PENDING EXTERNAL APPROVAL`. |
| **B4/B6/B7 Selective Salvage** | Antigravity | `feat/backend-intelligence-salvage` | [PR #106](https://github.com/Algoryxz/DocuReady/pull/106) (`merged`, `30d2cd5`) | `merged` | Merged to `main` (`30d2cd5`). Added B4 ephemeral duplicate detection, B6 evidence graph, B7 immutable audit history with structured PII redaction, and pre-allocation PDF render pixel budget (`1,123` Python tests passed on `ed3d262`; `23` smoke tests passed on `30d2cd5`). PR #103 closed as superseded. |
| **`generic.demo` Explicit Opt-In** | Antigravity | `feat/generic-demo-explicit-opt-in` | [PR #107](https://github.com/Algoryxz/DocuReady/pull/107) (`merged`, `5e13a60`) | `merged` | **Decision: APPROVED & IMPLEMENTED.** Merged to `main` (`5e13a60`). Ordinary callers (`AuditPipeline()`, CLI `docuready audit`, sidecar `audit_packet`) retain legacy/default `DocuReadyValidator` plus lightweight `RULE-SLOT-DUP` review; `generic.demo` requires explicit opt-in (`--pack generic.demo`, `scheme_id="generic.demo"`, or `pack_dir` + `allow_draft=True`). Post-merge `CI Tests` ([47177942327](https://github.com/Algoryxz/DocuReady/actions/runs/47177942327)) and `Windows desktop release qualification` ([47177942347](https://github.com/Algoryxz/DocuReady/actions/runs/47177942347)) passed. |

---

## Merged Upstream PRs (`9717ae5..f85e46a`)

- **PR #94 (`b66b82b`, `fix/ci-verification-stabilisation`):** **Merged.** Stabilized cross-platform OCR, POSIX `adaptive_ocr.py` tessdata resolution, probe diagnostics, and `.github/workflows/windows-release-qualification.yml`.
- **PR #95 (`1eca2a5`, `fix/T4.2-indic-candidate-dedup`):** **Merged.** Normalized Indic digits in OCR candidate deduplication (`src/docuready/ingest/extractor.py`, `tests/test_extractor.py`).
- **PR #96 (`0e14a6e`, `fix/ocr-tessdata-and-benchmark-integrity`):** **Merged.** Resolved system tessdata, verified loaded languages/symbols, and enforced dataset provenance hashes (`adaptive_ocr.py`, `tesseract_discovery.py`, `generate_dataset_provenance.py`).
- **PR #97 (`70b7ea5`, `fix/final-ocr-benchmark-review`):** **Merged.** Completed extra tessdata discovery, enforced audit manifest checks, and added unavailable probe spy tests (`tesseract_discovery.py`, `tests/test_tesseract_discovery.py`).
- **PR #98 (`aa29d07`, `fix/ocr-cache-identity-and-manifest-type`):** **Merged.** Verified cached `.traineddata` identity by size and SHA-256 (`_files_match` in `tesseract_discovery.py`) and rejected boolean `file_size_bytes` in benchmark provenance checks (`tests/test_loop12_benchmark_integrity.py`). Passed `CI Tests` ([46147105166](https://github.com/Algoryxz/DocuReady/actions/runs/46147105166)) and `Windows desktop release qualification` ([46147105057](https://github.com/Algoryxz/DocuReady/actions/runs/46147105057)).
- **PR #99 (`9e2b4cf`, `docs/docuready-2.0-kickoff-baseline`):** **Merged.** Established `docs/07-DOCUREADY-2.0/` baseline documentation. `CI Tests` ([46148680787](https://github.com/Algoryxz/DocuReady/actions/runs/46148680787)) on `9e2b4cf` failed on Python 3.11 & 3.12 due to Loop 03/04 RSS memory test methodology (`test_repeated_deskew_memory_stability` and `test_memory_stability_across_repeated_deskew_ingestion`).
- **PR #100 (`c3d48ab`, `fix/ci-memory-stability-docuready-2`, head `bf045e2`):** **Merged.** Fixed Loop 03/04 memory measurement methodology, closed temporary PIL image buffers in `deskew.py` and `extractor.py`, and reconciled `docs/07-DOCUREADY-2.0/`. Verified on PR head `bf045e2` by `CI Tests` ([46151091128](https://github.com/Algoryxz/DocuReady/actions/runs/46151091128), Python 3.11–3.14) and `Windows desktop release qualification` ([46151091118](https://github.com/Algoryxz/DocuReady/actions/runs/46151091118)).
- **PR #101 (`f85e46a`, `feat/t4-2-indic-ocr-evaluation-corpus`):** **Merged.** Added the T4.2 Indic OCR evaluation corpus (synthetic-only; does not constitute real-world OCR accuracy validation). Akriti's full 24-document paired OCR accuracy benchmark remains pending.

## Release & Licensing Gates

- **Windows Qualification Artifacts:** Existing GitHub Actions qualification artifacts (`docuready-windows-qualification-105`, `800 MB`, run `47188378399`) are temporary CI outputs, not a permanent public release; actual installer/ZIP contents require authenticated inspection before publishing `SHA256SUMS.txt`.
- **A7 Interactive Acceptance:** **`OWNER_WAIVED_FOR_INITIAL_RELEASE`** (`NOT_RUN` — waived by project owner from blocking initial release; runbook & `scripts/verify_a7_evidence.py` preserved).
- **24-Document Paired OCR Benchmark:** **`OWNER_DEFERRED_FOR_INITIAL_RELEASE`** (`NOT_RUN` — deferred by project owner from initial release; `OCR_BENCHMARK_DATASET_SPEC.md`, `scripts/generate_real_ocr_provenance.py`, and `scripts/run_real_ocr_benchmark.py` preserved).
- **Distribution & Licensing Gate:** **`LEGAL APPROVAL REQUIRED`** (`BLOCKED_EXTERNAL`) — AGPLv3/PyMuPDF/MuPDF (`pymupdf==2.1`) distribution clearance (`LICENSING_DECISION.md`, `OWNER_DECISIONS_REQUIRED.md`) requires qualified legal review and owner selection of Option A, B, or C before public distribution. No legal clearance is claimed.