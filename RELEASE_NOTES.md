# DocuReady `0.1.0` — Release Notes (Engineering Qualification Baseline)

**Baseline Commit (`main`):** `2e57496409b915037b62f2f030849a84526c5a99` (PR #108 merged; PR #109 final closeout)  
**Release Status:** **ENGINEERING QUALIFIED — PUBLIC DISTRIBUTION BLOCKED**

> [!WARNING]
> **Not a Public Binary Release:** Public distribution of packaged Windows binaries remains **BLOCKED** pending (1) qualified legal/owner resolution of PyMuPDF (`pymupdf==2.1`, AGPLv3) obligations (`LEGAL APPROVAL REQUIRED`), and (2) authenticated download & independent inspection of `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip` notices and SHA-256 checksums (`BLOCKED_EXTERNAL`).
>
> **Owner-Authorized Initial-Release Exceptions:** A7 live interactive Windows acceptance is `OWNER_WAIVED_FOR_INITIAL_RELEASE` (`NOT_RUN`, not a test pass), and the 24-document paired real-world OCR accuracy benchmark + threshold ratification is `OWNER_DEFERRED_FOR_INITIAL_RELEASE` (`NOT_RUN`).

## What Changed in PRs #105–#108
- **PR #105 (`865e03c`):** Consolidated DocuReady 2.0 desktop/sidecar/backend (A1–A7 Phases 1–3, A8 formal contracts, Indic extraction/normalization, PyInstaller Windows sidecar & Squirrel/ZIP qualification).
- **PR #106 (`30d2cd5`):** Selectively salvaged B4 ephemeral duplicate detection, B6 evidence graph, B7 immutable audit history with structured PII redaction, and pre-allocation PDF render pixel budget.
- **PR #107 (`5e13a60`):** Implemented maintainer-approved `generic.demo` explicit opt-in policy (`AuditPipeline()`, CLI, sidecar retain legacy/default validation unless explicitly opted in), restored lightweight `RULE-SLOT-DUP` manual review in legacy mode (with `_last_duplicate_slots` retention across replacements), redacted category/exact-marks disclosures from `RULE-MRK-RELAX-PASS`, enforced manifest `pack_id` verification, and tightened CLI `--pack` dot-directory/bare-ID selector handling.
- **PR #108 (`2e57496`):** Added `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md` to `apps/desktop/forge.config.ts` `extraResource` and `sidecar/docuready_sidecar.spec` `datas`; reconciled `NOTICE`, `THIRD_PARTY_LICENSES.md`, `STATUS.md`, and `A7_ACCEPTANCE_REPORT.md`; added `INSTALLATION.md`, `TROUBLESHOOTING.md`, `RELEASE_NOTES.md`, `OWNER_DECISIONS_REQUIRED.md`, and `FINAL_RELEASE_GATE_REPORT.md`.

## Verification Summary (`2e57496`)
- **CI Tests (`47188378562`):** `test (3.11)`, `test (3.12)`, `test (3.13)`, `test (3.14)` — **PASSED**.
- **Windows Desktop Release Qualification (`47188378399`):** `build-and-qualify` — **PASSED** (`DocuReady-0.1.0-Setup.exe`, `DocuReady-win32-x64-0.1.0.zip`, `docuready-windows-qualification-105`, `800 MB`, temporary CI artifact).
- **Golden Baseline Integrity:** Preserved (`E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9`).
