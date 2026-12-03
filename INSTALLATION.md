# DocuReady — Installation Guide

> [!IMPORTANT]
> **Distribution Notice:** DocuReady (`0.1.0`) bundles `pymupdf==2.1` (AGPLv3 / Artifex commercial dual-license). Public binary distribution is currently **BLOCKED** pending external legal clearance (`LICENSING_DECISION.md`, `OWNER_DECISIONS_REQUIRED.md`). Windows CI qualification artifacts (`DocuReady-0.1.0-Setup.exe`, `DocuReady-win32-x64-0.1.0.zip`) are temporary CI test outputs, not permanent public releases.

## 1. Python CLI & Library (Local Development / Source Install)

### Prerequisites
- Python `3.11`–`3.14`
- Optional OCR: Tesseract OCR (`5.4+`) with `eng`, `hin`, and `ori` traineddata (`TESSDATA_PREFIX` configured when using non-default tessdata paths)

### Install from Source
```bash
git clone https://github.com/Algoryxz/DocuReady.git
cd DocuReady
python -m pip install -e ".[all]"
```

### Verify Installation
```bash
docuready --help
python -m pytest tests/test_golden_baseline.py -q
```

### Usage & Pack Selection
- **Default (legacy/default validation):**
  ```bash
  docuready audit <packet_dir>
  ```
- **Explicit draft demo opt-in:**
  ```bash
  docuready audit <packet_dir> --pack generic.demo
  ```
- **Filesystem pack directory:**
  ```bash
  docuready audit <packet_dir> --pack ./path/to/pack
  # or legacy alias:
  docuready audit <packet_dir> --ocr-pack ./path/to/pack
  ```

## 2. Desktop Application (Development Mode)

### Prerequisites
- Node.js `22.x` (`npm ci` in `apps/desktop/`)
- Python `3.11`–`3.14` with `docuready` installed

### Run Desktop Shell in Dev Mode
```bash
cd apps/desktop
npm ci
npm run lint:types
npm run test:fast
npm start
```

## 3. Windows Packaged Qualification Artifacts (CI Only)

The `.github/workflows/windows-release-qualification.yml` workflow builds and qualifies:
- `DocuReady-0.1.0-Setup.exe` (Squirrel Windows installer)
- `DocuReady-win32-x64-0.1.0.zip` (Portable Windows x64 archive)

Both artifacts bundle the standalone `docuready_sidecar.exe`, Tesseract OCR runtime (`eng`, `osd`, `hin`, `ori`), and scheme packs (`packs/`). Clean-machine install/launch/smoke/uninstall is verified by `scripts/verify_clean_windows_runtime.ps1`. Permanent public distribution links remain withheld until the PyMuPDF/AGPLv3, A7 manual acceptance, and 24-document OCR benchmark gates are closed.
