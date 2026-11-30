# DocuReady — AGPLv3 / PyMuPDF Licensing Review Report

**Date:** 2026-11-30  
**Repository:** `Algoryxz/DocuReady` (`integration/nirman-docuready-consolidation`)  
**Gate Status:** **OPEN — REQUIRES QUALIFIED LEGAL / MAINTAINER REVIEW BEFORE PUBLIC DISTRIBUTION**

---

## 1. Evidence & Dependency Provenance

| Attribute | Observed Fact (from Repository & `.venv`) |
|---|---|
| **Project License (`pyproject.toml`, `LICENSE`)** | `Apache-2.0` for DocuReady-authored source code |
| **Pinned PyMuPDF Version (`pyproject.toml`, `requirements.txt`, `.venv`)** | `pymupdf==2.1` (installed in `.venv`: `pymupdf 2.1`, `pymupdf_layout 2.1`, `pymupdf4llm 2.1`) |
| **PyMuPDF / MuPDF Upstream License (`NOTICE`, `THIRD_PARTY_LICENSES.md`, `LICENSING_DECISION.md`)** | GNU Affero General Public License v3.0 (**AGPLv3**) / commercial OEM license from Artifex Software, Inc. |
| **PyInstaller Bootloader (`THIRD_PARTY_LICENSES.md`)** | GPLv2 with Bootloader Exception (`docuready_sidecar.exe`) |
| **Mandatory vs Optional** | **Mandatory** runtime dependency in `pyproject.toml` (`dependencies = [..., "pymupdf==2.1", ...]`) and `sidecar/docuready_sidecar.spec` (`hiddenimports` + `collect_data_files("pymupdf")`) |
| **Distribution Model** | Desktop Electron application bundling a PyInstaller-packaged Python sidecar (`docuready_sidecar.exe`) that embeds `pymupdf` directly, plus Python CLI/library wheel |

---

## 2. Technical Feasibility of Alternative (`pypdfium2` / PDFium)

Per `LICENSING_DECISION.md` and `src/docuready/ingest/pdf_backend/pdfium_backend.py`:
- `PdfiumPageBackend.get_words()` currently raises `NotImplementedError`.
- DocuReady's anchor-proximity field extractor (`_find_field_in_page_words`) depends on PyMuPDF's native word/block/line tuple hierarchy `(x0, y0, x1, y1, word, block_no, line_no, word_no)` and rotation-normalized coordinates.
- Replacing PyMuPDF is **not** a drop-in swap today; doing so without golden-corpus regressions requires implementing native-equivalent word/line/block clustering and rotation normalization in `pdfium_backend.py` and re-qualifying against `GOLDEN_BASELINE.json`.

---

## 3. Identified Obligations & Unresolved Legal Questions

1. **Copyleft Scope (AGPLv3 Sections 5, 6, 13):**
   - `docuready_sidecar.exe` links/bundles `pymupdf==2.1` directly; Electron communicates with `docuready_sidecar.exe` over `stdio` JSON-RPC.
   - As `LICENSING_DECISION.md` notes, a separate process boundary (`stdio` JSON-RPC) is **not** automatically a legal safe harbor under AGPLv3.
   - `Apache-2.0` on DocuReady-authored code does not relicense bundled AGPLv3 components; distributing the packaged desktop installer/ZIP triggers AGPLv3 source-offer, notice, and license-compatibility questions for the combined distribution.
2. **Unresolved Questions for Qualified Legal Counsel:**
   - Whether distributing the Electron shell + `docuready_sidecar.exe` together constitutes a single combined work under AGPLv3, and whether Apache-2.0 + AGPLv3 notices/corresponding-source offers in the installer satisfy compliance for open-source distribution.
   - Whether commercial/proprietary downstream deployments require either an Artifex OEM commercial MuPDF license or completing `pdfium_backend.py`.

---

## 4. Recommendation & Gate Determination

1. **Do NOT alter `LICENSE` or remove `pymupdf==2.1`** without completing the PDFium backend or obtaining a commercial MuPDF license.
2. **Preserve all existing disclosures** in `NOTICE`, `THIRD_PARTY_LICENSES.md`, and `LICENSING_DECISION.md`.
3. **Gate Status:** Remains **`OPEN`** (`REVIEW REQUIRED` by project maintainers / qualified legal counsel prior to public binary release).
