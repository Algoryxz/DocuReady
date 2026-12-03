# DocuReady — Troubleshooting Guide

## 1. OCR Language Packs (`hin` / `ori`) Not Discovered
**Symptom:** `TesseractError: Error opening data file ... hin.traineddata` or `ori.traineddata`, or `get_ocr_runtime_info()["languages"]` only lists `["eng"]`.

**Resolution:**
- Ensure `hin.traineddata` and `ori.traineddata` exist in your Tesseract `tessdata` directory (`C:\Program Files\Tesseract-OCR\tessdata` on Windows) or set `TESSDATA_PREFIX` to a directory containing `eng.traineddata`, `hin.traineddata`, `ori.traineddata`, and `osd.traineddata`.
- In packaged desktop builds, `docuready_sidecar.exe` bundles `tesseract/` and sets `TESSDATA_PREFIX` to `resources/docuready_sidecar/tesseract/tessdata`.

## 2. CLI `--pack` Selector Errors
- **`Unknown scheme` / `USAGE_ERROR`:** Bare `--pack <name>` selectors resolve strictly against installed scheme IDs (e.g. `generic.demo`) and verify `manifest.pack_id == <name>`. To load a local directory instead, use `.`, `..`, or a path with `/` or `\` (e.g. `--pack ./my-pack`) or `--ocr-pack <path>`.
- **Draft pack rejected:** Draft packs (`status: draft`) are rejected unless explicitly opting in via `--pack generic.demo` (or `AuditPipeline(scheme_id="generic.demo")` / `allow_draft=True`).

## 3. Sidecar Startup or Workspace Errors
- **`The desktop workspace root was not configured`:** `sidecar/docuready_sidecar.py` requires `DOCUREADY_WORKSPACE_ROOT` to be set to the staged temporary workspace directory before handling `audit_packet`.
- **Orphaned sidecar process:** On normal Electron exit, `SidecarManager` terminates `docuready_sidecar.exe`. If an abnormal crash leaves a process behind, end `docuready_sidecar.exe` in Task Manager before deleting temporary workspace files.

## 4. `PdfiumPageBackend.get_words()` `NotImplementedError`
- `pymupdf==2.1` is the sole production-qualified PDF backend. `PdfiumPageBackend.get_words()` intentionally raises `NotImplementedError` because word-level block/line coordinates are not yet implemented for PDFium (`LICENSING_DECISION.md`).
