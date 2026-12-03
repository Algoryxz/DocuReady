# DocuReady — Owner Decisions & External Approvals Required

**Repository:** `Algoryxz/DocuReady`  
**Authoritative `main` HEAD:** `5e13a606de7cd771636076eda5ff116951e6ee27`  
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
- **Required Owner Action:**
  1. Download the post-merge Windows CI artifact (`docuready-windows-qualification-102` from run [47177942347](https://github.com/Algoryxz/DocuReady/actions/runs/47177942347)) or build from `main` on a machine with sufficient disk space.
  2. Execute all 8 steps in [docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md](docs/release-evidence/A7/A7_ACCEPTANCE_REPORT.md) using **synthetic PDFs only**.
  3. Save screenshots `01_launch.png` through `07_restart_clean.png` (and `08_` if needed) in `docs/release-evidence/A7/`, and export `docs/release-evidence/A7/exports/report_a7.json` and `report_a7.md`.

---

## 3. 24-Document Paired Real-World OCR Accuracy Benchmark (`BLOCKED_EXTERNAL` / `NOT_RUN`)

- **Blocker:** While synthetic multilingual OCR (`eng`, `hin`, `ori`) passes in CI and locally with bundled `tessdata`, the **24-document paired real-world OCR accuracy benchmark** (`docs/07-DOCUREADY-2.0/STATUS.md`, Testing & Quality workstream) is not present in the repository (no 24-document paired corpus or ground-truth manifest exists in `synthetic_data/` or `tests/`).
- **Required Owner Action:** Provide the authorized 24-document paired corpus, ground truth, and license provenance, and run the benchmark harness before claiming real-world OCR accuracy validation.

---

## 4. Public Binary Distribution & Checksums (`BLOCKED_EXTERNAL`)

- **Blocker:** Public download links on `site/index.html` and permanent `SHA256SUMS.txt` publication must remain withheld until Items 1, 2, and 3 above are resolved.
