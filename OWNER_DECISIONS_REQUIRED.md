# DocuReady — Owner Decisions & External Approvals Required

**Repository:** `Algoryxz/DocuReady`  
**Authoritative `main` HEAD:** `2e57496409b915037b62f2f030849a84526c5a99` (PR #108 merged; PR #109 closeout)  
**Final Gate Report:** [docs/release-evidence/FINAL_RELEASE_GATE_REPORT.md](docs/release-evidence/FINAL_RELEASE_GATE_REPORT.md)

---

## 1. PyMuPDF / AGPLv3 Legal Approval (`LEGAL APPROVAL REQUIRED` / `BLOCKED_EXTERNAL`)

- **Facts:** `pyproject.toml` pins mandatory `pymupdf==2.1` (AGPLv3 / Artifex commercial dual-license). `docuready_sidecar.exe` bundles PyMuPDF directly. Root source code is `Apache-2.0`. Neither `stdio` process isolation nor public `Apache-2.0` hosting automatically resolves AGPLv3 obligations. `PdfiumPageBackend.get_words()` raises `NotImplementedError` and is **not** a production drop-in replacement today.
- **Required Owner + Legal Counsel Choice:**
  - **Option A — Commercial License:** Purchase an Artifex OEM/commercial MuPDF license covering the distributed desktop/sidecar binaries.
  - **Option B — AGPLv3 Combined Distribution:** Obtain qualified legal counsel approval on licensing/conveying the combined distributed work under AGPLv3 (corresponding-source offers, notices, and Section 13 network-service obligations).
  - **Option C — PDFium Parity Migration:** Defer binary distribution until word-level bounding boxes, reading order, rotation normalization, and golden-baseline parity are implemented and qualified in `src/docuready/ingest/pdf_backend/pdfium_backend.py`.
- **Missing Evidence:** Executed Artifex OEM commercial license or written legal counsel approval.

---

## 2. Authenticated Release Artifact Inspection & Checksums (`BLOCKED_EXTERNAL`)

- **Limitation:** `gh` CLI is unauthenticated in the agent environment, so CI artifact `docuready-windows-qualification-105` (`800 MB`, run [47188378399](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399)) could not be downloaded locally. Packaging configuration (`apps/desktop/forge.config.ts` and `sidecar/docuready_sidecar.spec`) was reviewed, but actual `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip` contents were not independently inspected.
- **Required Owner Action Before Public Binary Release:**
  1. Download `docuready-windows-qualification-105` to `D:` using authenticated GitHub access (`gh run download 47188378399 -n docuready-windows-qualification-105 -D D:\DocuReady-Release`), or — if the 14-day CI artifact has expired or Option C removes PyMuPDF and rebuilds packages — rerun `Windows desktop release qualification` on a `main` commit whose `CI Tests` (Python `3.11`–`3.14`) have also passed, and download the newly qualified artifact.
  2. Inspect both `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip` to confirm `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md` are present and accessible.
  3. Generate `SHA256SUMS.txt` from the actual verified files (`Get-FileHash ... -Algorithm SHA256`).

---

## 3. Owner-Authorized Initial-Release Exceptions (Non-Blocking for Initial Release)

- **A7 Interactive Windows Acceptance — `OWNER_WAIVED_FOR_INITIAL_RELEASE`:**
  - Project owner waived interactive GUI acceptance from blocking the initial release. A7 remains `NOT_RUN` (not `PASS`). When executed later in a logged-in Windows session, follow [docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md](docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md) and validate with `python scripts/verify_a7_evidence.py`.
- **24-Document Paired Real-World OCR Benchmark & Thresholds — `OWNER_DEFERRED_FOR_INITIAL_RELEASE`:**
  - Project owner deferred the 24-document paired corpus and numerical CER/WER/field-accuracy threshold ratification from the initial release. When executed later, follow [docs/release-evidence/OCR_BENCHMARK_DATASET_SPEC.md](docs/release-evidence/OCR_BENCHMARK_DATASET_SPEC.md), ratify thresholds (`docs/RELEASE_VERSION_STRATEGY.md`), and run `scripts/generate_real_ocr_provenance.py` + `scripts/run_real_ocr_benchmark.py`.
