# DocuReady Dependency and Distribution Licence Review

**Status:** DRAFT — LEGAL DISTRIBUTION GATE OPEN  
**Owner:** Smarak  
**Checked:** 29 November 2026

## 1. Decision summary

The repository currently pins `pymupdf==2.1` in `pyproject.toml` and in the Python 3.13 CI lockfile. The root project metadata says Apache-2.0, while the third-party inventory and licensing decision disclose PyMuPDF/MuPDF under AGPLv3 or a commercial Artifex licence. These statements must be read together; the root project licence does not relicense third-party dependencies.

The `DEPENDENCY_INVENTORY.md` entry for PyMuPDF lists `pymupdf==2.1` but resolved versions `1.24.1 / 1.24.10`. This does not reconcile with the current pin and lockfile. Regenerate the inventory from the exact environment and actual packaged sidecar.

PyPI showed PyMuPDF 2.2 released 25 November 2026 when checked on 29 November. The current project pin at 2.1 may be intentional. Do not upgrade in the release sprint without regression, lock, package and provenance review.

## 2. Primary sources

- PyMuPDF licensing: https://pymupdf.io/licensing
- PyMuPDF PyPI releases and metadata: https://pypi.org/project/pymupdf/
- PyMuPDF documentation: https://pymupdf.readthedocs.io/en/latest/about.html
- GNU AGPLv3 full text: https://www.gnu.org/licenses/agpl-3.0.en.html
- Repository records: `LICENSING_DECISION.md`, `DEPENDENCY_INVENTORY.md`, `THIRD_PARTY_LICENSES.md`, `NOTICE`, `pyproject.toml`, `requirements/ci-lock-*.txt`.

## 3. AGPLv3 issues requiring counsel

- AGPLv3 section 5 covers conveying modified source versions and includes whole-work licensing conditions for a covered work based on the Program.
- Section 6 covers conveying object-code forms and corresponding-source obligations for covered works.
- Section 13 concerns modified programs that support remote network interaction and source offers for remote users.
- Whether the exact DocuReady application and PyMuPDF sidecar form one covered work or an aggregate requires fact-specific legal analysis. A separate process and stdio protocol do not, by themselves, settle that question.
- Do not state that section 13 necessarily applies to a local desktop application; assess the actual networked functionality and whether the Program was modified.
- Do not state that the entire DocuReady project is automatically AGPL, nor that the sidecar boundary guarantees exemption.

## 4. Distribution paths

1. **Compliant AGPL route:** use the component under AGPLv3 and satisfy all applicable source, notice, modification, interface and corresponding-source obligations for the actual distribution model, as confirmed by counsel.
2. **Commercial route:** obtain a suitable Artifex commercial licence that expressly covers the intended build, binary redistribution, OEM/embedded use and downstream recipients.
3. **Permissive backend route:** complete and qualify an alternative backend. The current repository's `PdfiumPageBackend.get_words()` raises `NotImplementedError`; therefore it is not a drop-in release substitute. Verify pypdfium2 and the bundled PDFium native binaries/licences independently.

## 5. Release decision

**No legal distribution clearance is granted by this document.** Keep the public binary release gate OPEN until qualified legal review or a valid commercial licence covers the actual source and packaged binaries. Internal CI packaging for engineering qualification does not equal legal clearance for public distribution.

## 6. Required release inventory

For the exact candidate SHA, produce an SBOM and a bundled-component inventory covering direct/transitive Python and Node packages, native DLLs, Tesseract engine and language data, PyInstaller bootloader exception, Electron/Chromium, Electron Forge makers, fonts, icons, PDF.js and all notices. Record package name, exact version, licence expression, source URL, hash, bundled/runtime/build-only status, modifications, notice location and review status.
