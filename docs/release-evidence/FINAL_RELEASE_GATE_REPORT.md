# DocuReady — Final Release Gate Report

**Repository:** `Algoryxz/DocuReady`  
**Authoritative Branch / Baseline `main`:** `main` @ `2e57496409b915037b62f2f030849a84526c5a99` (PR #108 merged `2026-12-03T19:44:46Z`)  
**Closeout Branch / PR:** `chore/final-release-completion` ([PR #109](https://github.com/Algoryxz/DocuReady/pull/109))  
**Report Date:** 7 December 2026  

---

## Overall Release Verdict

> **`ENGINEERING QUALIFIED — PUBLIC DISTRIBUTION BLOCKED`**

All automated engineering gates — Python (`3.11`–`3.14`), desktop TypeScript/fast tests, packaged-sidecar integration, Loop 09 release-integrity, Loop 10 demo-reliability, Windows installer/portable-ZIP CI build, clean-VM install/launch/smoke/uninstall, multilingual synthetic OCR (`eng`, `hin`, `ori`, `osd`), golden-baseline integrity, and security/privacy regression checks — **PASS**.

For the initial release scope, the project owner explicitly authorized:
- **A7 Interactive Windows Acceptance:** `OWNER_WAIVED_FOR_INITIAL_RELEASE` (not run; runbook and validator preserved for future acceptance).
- **24-Document Paired Real-World OCR Benchmark & Thresholds:** `OWNER_DEFERRED_FOR_INITIAL_RELEASE` (not run; intake spec, provenance generator, and OCR-route benchmark runner preserved).

Public binary distribution remains **BLOCKED** until **both** remaining external release conditions are satisfied:
1. **PyMuPDF / AGPLv3 Legal Approval (`LEGAL APPROVAL REQUIRED` / `BLOCKED_EXTERNAL`):** Owner and qualified legal counsel must select and document Option A (Artifex OEM license), Option B (AGPLv3 combined distribution), or Option C (PDFium parity migration).
2. **Authenticated Artifact & Notice Inspection (`BLOCKED_EXTERNAL`):** Actual `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip` packages (from CI artifact `docuready-windows-qualification-105`, or from a fresh `Windows desktop release qualification` run if expired or if Option C removes PyMuPDF and rebuilds packages) must be downloaded via authenticated GitHub access, inspected to verify bundled `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md`, and hashed into `SHA256SUMS.txt`.

---

## 1. Final Release Gate Matrix

Status legend: `PASS` | `OWNER-WAIVED` | `DEFERRED` | `LEGAL APPROVAL REQUIRED` | `BLOCKED_EXTERNAL`

| # | Gate | Status | Evidence / Workflow / File | Tested Commit / Artifact / Result | Limitation / Next Action |
|---|---|---|---|---|---|
| 1 | **Main merge and CI** | `PASS` | [CI Tests (`47188378562`)](https://github.com/Algoryxz/DocuReady/actions/runs/47188378562), [Windows Qualification (`47188378399`)](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399), [PR #108](https://github.com/Algoryxz/DocuReady/pull/108) | `main` @ `2e57496409b915037b62f2f030849a84526c5a99`; Python `3.11`–`3.14` `success`; Windows `build-and-qualify` `success` | PR #109 CI & `build-and-qualify` verified on closeout branch |
| 2 | **Python and desktop tests** | `PASS` | CI runs `47188378562` & `47188378399`; PR #109 focused runs (`C:\Python314\python.exe`) | Full Python suite + `npm run lint:types` + `npm run test:fast` + `tests/packaged_sidecar.test.ts` passed in CI | None |
| 3 | **Windows build and packaging** | `PASS` | [Windows Qualification (`47188378399`)](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399) | Artifact `docuready-windows-qualification-105` (`800 MB`, temporary CI artifact) containing `DocuReady-0.1.0-Setup.exe` & `DocuReady-win32-x64-0.1.0.zip` | Temporary CI artifact only; authenticated download required for local inspection |
| 4 | **Clean install, launch and uninstall** | `PASS` | `scripts/verify_clean_windows_runtime.ps1`, Loop 09 & Loop 10 in CI run `47188378399` | Installer install, app launch, bundled sidecar `health` + 3 synthetic audits, and clean uninstall verified on `windows-2022` | Automated clean-VM verification only (not interactive GUI acceptance) |
| 5 | **A7 interactive acceptance** | `OWNER-WAIVED` (`OWNER_WAIVED_FOR_INITIAL_RELEASE`) | [A7_ACCEPTANCE_REPORT.md](A7/A7_ACCEPTANCE_REPORT.md), `scripts/verify_a7_evidence.py` | **NOT RUN** (0 screenshots, 0 exported reports); explicitly waived by project owner for initial release scope | Waiver is **not** a test pass; runbook & validator preserved for future interactive acceptance |
| 6 | **Multilingual OCR smoke tests** | `PASS` | CI `47188378399` + local `tests/test_loop14_multilingual_ocr.py` (`TESSDATA_PREFIX` -> bundled `tessdata`) | `eng`, `hin`, `ori`, `osd` verified; `10 passed in 1.41s` locally with bundled tessdata | Synthetic OCR verification only; does not establish real-world OCR accuracy |
| 7 | **24-document paired OCR benchmark** | `DEFERRED` (`OWNER_DEFERRED_FOR_INITIAL_RELEASE`) | [OCR_BENCHMARK_DATASET_SPEC.md](OCR_BENCHMARK_DATASET_SPEC.md), `scripts/generate_real_ocr_provenance.py`, `scripts/run_real_ocr_benchmark.py` | **NOT RUN** — corpus & ratified thresholds (`docs/RELEASE_VERSION_STRATEGY.md`) deferred by project owner from initial release | Supply 24-doc corpus, ratify thresholds, and run benchmark tooling post-initial-release |
| 8 | **Security and privacy** | `PASS` | `tests/contract/test_no_network.py`, `tests/test_pr105_p5_hardening.py`, `tests/test_a4_pack_default_pipeline.py` | Local-first execution, PII redaction (`RULE-SLOT-DUP`, `RULE-MRK-RELAX-PASS`), strict bare `--pack` ID check, manifest `pack_id` verification | None |
| 9 | **Golden baseline** | `PASS` | `tests/test_golden_baseline.py`, `tests/golden/legacy_v0/GOLDEN_BASELINE.json` | SHA-256 `E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9` preserved bit-for-bit | None |
| 10 | **PyMuPDF legal clearance** | `LEGAL APPROVAL REQUIRED` (`BLOCKED_EXTERNAL`) | `pyproject.toml`, `LICENSE`, `NOTICE`, `THIRD_PARTY_LICENSES.md`, `LICENSING_DECISION.md`, `OWNER_DECISIONS_REQUIRED.md` | `pymupdf==2.1` (AGPLv3 / Artifex commercial) mandatory; `PdfiumPageBackend.get_words()` raises `NotImplementedError`; no Artifex OEM license or legal counsel sign-off exists | Owner + qualified legal counsel must select Option A (Artifex OEM), Option B (AGPLv3 combined distribution), or Option C (PDFium parity) |
| 11 | **Third-party notices and package contents** | `BLOCKED_EXTERNAL` | `NOTICE`, `THIRD_PARTY_LICENSES.md`, `apps/desktop/forge.config.ts`, `sidecar/docuready_sidecar.spec` | Disclosures reconciled; packaging config reviewed (`extraResource` & `datas` stage `LICENSE`, `NOTICE`, `THIRD_PARTY_LICENSES.md`) | Actual `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip` contents were **not independently inspected** (`gh` unauthenticated) |
| 12 | **Installation documentation** | `PASS` | `INSTALLATION.md`, `TROUBLESHOOTING.md`, `RELEASE_NOTES.md`, `README.md` | Created/updated using verified post-merge facts with explicit AGPLv3/CI-artifact notices | None |
| 13 | **Checksums and artifact provenance** | `BLOCKED_EXTERNAL` | [Windows Qualification (`47188378399`)](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399) | CI logs compute per-run hashes for `Setup.exe` & `.zip` (`docuready-windows-qualification-105`, `800 MB`); no permanent `SHA256SUMS.txt` generated | Permanent `SHA256SUMS.txt` withheld until PyMuPDF legal approval (Gate 10) and authenticated artifact/notice inspection (Gate 11) are complete |
| 14 | **Website and public distribution** | `BLOCKED_EXTERNAL` | `site/index.html` | Informational showcase only; links to GitHub source & setup docs; zero permanent binary download links exposed | Keep binary downloads withheld until PyMuPDF legal approval (Gate 10) and authenticated artifact/notice inspection (Gate 11) are complete |

---

## 2. PyMuPDF Licensing Determination (`LEGAL APPROVAL REQUIRED`)

- **Verified Technical Facts:** `pyproject.toml` pins mandatory `pymupdf==2.1` (AGPLv3 / Artifex commercial dual-license). `sidecar/docuready_sidecar.spec` bundles `pymupdf` into `docuready_sidecar.exe`. Root project source is `Apache-2.0`. `PdfiumPageBackend.get_words()` raises `NotImplementedError`, so PDFium is **not** a production drop-in replacement. Neither stdio process isolation nor public GitHub hosting automatically satisfies AGPLv3 obligations.
- **Evaluated Options (No Route Chosen Automatically):**
  - **Option A — Artifex Commercial OEM License:** Obtain an Artifex OEM/commercial license covering the distributed Windows desktop/sidecar binaries.
  - **Option B — AGPLv3-Compliant Combined Distribution:** Obtain qualified legal counsel approval for licensing/conveying the combined distributed work under AGPLv3 (corresponding-source offer, notices, and Section 13 network-service obligations).
  - **Option C — PDFium Parity Migration:** Defer binary distribution until word-level bounding boxes, reading order, rotation normalization, extractor integration, and golden-baseline parity are implemented and qualified.
- **Missing External Evidence:** Written legal counsel opinion or executed Artifex OEM commercial license.

---

## 3. Remaining External Decisions & Artifact Inspection

Consolidated in [OWNER_DECISIONS_REQUIRED.md](../../OWNER_DECISIONS_REQUIRED.md):
1. **Complete PyMuPDF / AGPLv3 legal approval** (Option A, B, or C).
2. **Download and inspect authenticated CI artifact `docuready-windows-qualification-105`** (run `47188378399`) on `D:` to verify bundled `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md` inside `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip`, and generate permanent `SHA256SUMS.txt` before any public release.
3. **Post-initial-release follow-ups (owner-waived/deferred for initial release):** Execute A7 interactive acceptance (`A7_ACCEPTANCE_REPORT.md` + `scripts/verify_a7_evidence.py`) and the 24-document paired real-world OCR benchmark (`OCR_BENCHMARK_DATASET_SPEC.md` + `scripts/generate_real_ocr_provenance.py` + `scripts/run_real_ocr_benchmark.py`) with ratified thresholds.
