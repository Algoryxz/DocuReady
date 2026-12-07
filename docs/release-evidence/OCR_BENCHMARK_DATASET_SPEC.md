# DocuReady — 24-Document Paired OCR Accuracy Benchmark Intake Specification

**Gate Status:** `BLOCKED_EXTERNAL` (`NOT RUN`)  
**Repository Baseline:** `main` @ `2e57496409b915037b62f2f030849a84526c5a99`

## 1. Current Verification Summary
- **Multilingual OCR Smoke & Synthetic Verification (`PASS`):**
  - Windows CI (`47188378399` / `47177942347`) verified bundled `eng`, `hin`, `ori`, and `osd` `traineddata` and `tests/test_loop14_multilingual_ocr.py`.
  - Locally (`C:\Python314\python.exe`), `tests/test_loop14_multilingual_ocr.py` passed (`10 passed in 1.41s`) with `TESSDATA_PREFIX` pointing to bundled `tessdata`, and `tests/test_t4_2_indic_ocr_corpus.py` + `tests/test_loop12_benchmark_integrity.py` passed (`25 passed` in the combined run).
  - Synthetic T4.2 corpus (`eval/t4_2_indic_ocr/v1.0.0`) and `research/loop11_benchmark` / `research/loop12_audit` are **synthetic-only** and do not establish real-world OCR accuracy.
- **Missing External Asset:** No 24-document paired real-world OCR corpus or ground-truth manifest exists in `synthetic_data/`, `eval/`, `research/`, or `tests/`.

## 2. Dataset Intake Requirements (To Unblock Gate 3)

| Requirement | Specification |
|---|---|
| **Document Count & Language Coverage** | 24 paired documents total: 8 English (`eng`), 8 Hindi (`hin`), 8 Odia (`ori`), pairing degraded real-world scans/camera captures with clean reference text/scans |
| **Accepted Formats** | `PDF` (rasterized/scanned), `PNG`, or `TIFF` at >= 150 DPI |
| **Ground-Truth Structure** | Per-document UTF-8 JSON containing `document_id`, `language` (`eng`\|`hin`\|`ori`), `doc_type`, `expected_text`, `expected_fields` (`applicant_name`, `dob`, `certificate_no`, `annual_income`, `caste_category`, `percentage`), and `sha256` |
| **Provenance & Integrity Manifest** | Generated via `research/loop12_audit/generate_dataset_provenance.py` recording `file_size_bytes` (strict integer) and `sha256` for every input |
| **Consent, Licensing & PII** | Documented contributor/institution consent or open dataset license; zero unconsented real applicant PII; stored locally only (never committed to public Git if restricted) |
| **Metrics & Thresholds** | Established CER, WER, and field-extraction accuracy computed without lowering thresholds |

## 3. Exact Benchmark Invocation
```powershell
$env:TESSDATA_PREFIX = "<path-to-tessdata-with-eng-hin-ori-osd>"
python research/loop12_audit/generate_dataset_provenance.py
python research/loop12_audit/corrected_benchmark_runner.py
python -m pytest tests/test_loop12_benchmark_integrity.py tests/test_loop14_multilingual_ocr.py tests/test_t4_2_indic_ocr_corpus.py -q
```
