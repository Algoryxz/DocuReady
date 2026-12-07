# DocuReady — 24-Document Paired OCR Accuracy Benchmark Intake Specification

**Gate Status:** `OWNER_DEFERRED_FOR_INITIAL_RELEASE` (`NOT_RUN` / `BLOCKED_EXTERNAL` for real-world accuracy claims)  
**Repository Baseline:** `main` @ `2e57496409b915037b62f2f030849a84526c5a99`

> [!NOTE]
> The project owner explicitly deferred the 24-document paired real-world OCR benchmark and numerical threshold ratification from blocking the initial release (`OWNER_DEFERRED_FOR_INITIAL_RELEASE`). This deferral does **not** establish real-world OCR accuracy; synthetic multilingual OCR tests remain evidence of their own scope only.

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
| **Ground-Truth Structure** | Per-document UTF-8 JSON array entries containing `document_id`, `relative_path`, `language` (`eng`\|`hin`\|`ori`), `doc_type`, `expected_text`, `expected_fields` (JSON object), `source`, and `license` |
| **Provenance & Integrity Manifest** | Generated via `scripts/generate_real_ocr_provenance.py` (`provenance_kind: "EXTERNAL_REAL_CORPUS"`), recording `document_id`, `relative_path`, `source`, `license`, `file_size_bytes`, `sha256`, and `ground_truth_record` — kept strictly separate from synthetic `research/loop12_audit/loop12_dataset_provenance.json` |
| **Consent, Licensing & PII** | Documented contributor/institution consent or open dataset license; zero unconsented real applicant PII; stored locally only (never committed to public Git if restricted) |
| **Metrics & Thresholds (Not Yet Ratified)** | The runner computes CER, WER, and field accuracy (`thresholds_ratified: false`). **No CER, WER, or field-accuracy thresholds are currently ratified** in the repository (`docs/RELEASE_VERSION_STRATEGY.md`); the project owner must define and ratify numerical pass/fail thresholds before this benchmark can be evaluated as a release gate. |

## 3. Exact Provenance & Benchmark Invocation
```powershell
$env:TESSDATA_PREFIX = "<path-to-tessdata-with-eng-hin-ori-osd>"
python scripts/generate_real_ocr_provenance.py `
  --corpus-dir <path-to-24-doc-corpus> `
  --ground-truth <path-to-ground-truth.json> `
  --output <path-to-real-provenance.json>

python scripts/run_real_ocr_benchmark.py `
  --corpus-dir <path-to-24-doc-corpus> `
  --ground-truth <path-to-ground-truth.json> `
  --provenance-output <path-to-real-provenance.json> `
  --output <path-to-real-benchmark-results.json>
```

> [!NOTE]
> `research/loop12_audit/generate_dataset_provenance.py` and `research/loop12_audit/corrected_benchmark_runner.py` operate strictly on fixed synthetic Loop 11 manifests and must **not** be used to represent external real-world corpus provenance or accuracy.
