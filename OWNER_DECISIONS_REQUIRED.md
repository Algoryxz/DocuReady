# DocuReady — Owner Decisions & External Approvals Required

**Repository:** `Algoryxz/DocuReady`  
**Authoritative `main` HEAD:** `2e57496409b915037b62f2f030849a84526c5a99` (PR #108 merged)  
**Final Gate Report:** [docs/release-evidence/FINAL_RELEASE_GATE_REPORT.md](docs/release-evidence/FINAL_RELEASE_GATE_REPORT.md)

This document consolidates every remaining gate that cannot be completed autonomously by an engineering agent and requires project-owner action, interactive human execution, or qualified legal approval.

---

## 1. PyMuPDF / AGPLv3 Legal & Distribution Decision (`BLOCKED_EXTERNAL`)

- **Facts:** `pyproject.toml` pins mandatory `pymupdf==2.1` (AGPLv3 / Artifex commercial dual-license). `docuready_sidecar.exe` bundles PyMuPDF directly. Root source code is `Apache-2.0`. Neither process-boundary isolation (`stdio` JSON-RPC) nor public `Apache-2.0` hosting automatically resolves AGPLv3 obligations. `PdfiumPageBackend.get_words()` raises `NotImplementedError` and is **not** a production drop-in replacement today.
- **Required Owner + Legal Counsel Choice:**
  - **Option A — Commercial License:** Purchase an Artifex OEM/commercial MuPDF license covering the distributed desktop/sidecar binaries.
  - **Option B — AGPLv3 Combined Distribution:** Obtain qualified legal advice on relicensing/conveying the combined distributed work under AGPLv3, including corresponding-source offers, notices, and Section 13 network-service obligations.
  - **Option C — PDFium Parity Migration:** Defer binary distribution until word-level bounding boxes, reading order, rotation normalization, and golden-baseline parity are implemented and qualified in `src/docuready/ingest/pdf_backend/pdfium_backend.py`.

---

## 2. A7 Live Interactive Windows Desktop Acceptance (`NOT_RUN — MANUAL WINDOWS SESSION REQUIRED`)

- **Blocker:** The agent has no interactive Windows desktop UI session (`BrowserWindow` is inaccessible to non-interactive background runners).
- **Required Owner Action (One Uninterrupted Session):**
  1. Download and extract/install the post-merge Windows CI artifact `docuready-windows-qualification-105` (`800 MB`, run [47188378399](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399)) onto `D:` (record `Get-FileHash DocuReady-0.1.0-Setup.exe -Algorithm SHA256` and `Get-FileHash DocuReady-win32-x64-0.1.0.zip -Algorithm SHA256`).
  2. Execute all 8 steps in [docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md](docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md) using **synthetic PDFs only** (e.g. `synthetic_data/pkt_01_clean/`).
  3. Save screenshots `01_launch.png` through `07_restart_clean.png` in `docs/release-evidence/A7/`, and export `docs/release-evidence/A7/exports/report_a7.json` and `report_a7.md`.
  4. Validate completeness with: `python scripts/verify_a7_evidence.py` (must exit `0`).

---

## 3. 24-Document Paired Real-World OCR Accuracy Benchmark & Threshold Ratification (`BLOCKED_EXTERNAL`)

- **Blocker:** While synthetic multilingual OCR (`eng`, `hin`, `ori`) passes in CI and locally with bundled `tessdata`, the **24-document paired real-world OCR accuracy benchmark** (`docs/07-DOCUREADY-2.0/STATUS.md`) is not present in the repository, and **no CER, WER, or field-accuracy release thresholds have been ratified** (`docs/RELEASE_VERSION_STRATEGY.md`).
- **Required Owner Action:** Provide the authorized 24-document paired corpus, ground truth, and provenance per [docs/release-evidence/OCR_BENCHMARK_DATASET_SPEC.md](docs/release-evidence/OCR_BENCHMARK_DATASET_SPEC.md), ratify numerical CER/WER/field-accuracy thresholds, and execute `scripts/generate_real_ocr_provenance.py` and `scripts/run_real_ocr_benchmark.py` before claiming real-world OCR accuracy validation.

---

## 4. Public Binary Distribution, Artifact Inspection & Checksums (`BLOCKED_EXTERNAL`)

- **Blocker:** Actual `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip` contents (including bundled `LICENSE`, `NOTICE`, and `THIRD_PARTY_LICENSES.md`) have not been independently inspected outside CI configuration review (`docuready-windows-qualification-105` requires authenticated GitHub download). Public download links on `site/index.html` and permanent `SHA256SUMS.txt` publication must remain withheld until Items 1, 2, 3, and artifact inspection are resolved.
