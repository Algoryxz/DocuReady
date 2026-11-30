# Post-Hackathon Odia Failure Forensics

**Date:** 2026-11-30
**Diagnostic Cohort:** `onath/indicdlp-eval-set-22-sample` (Odia, `n=10`) — diagnostic/external comparison only (NOT an untouched blind test set)
**Tesseract:** `5.4.0.20240606` | **`ori.traineddata` SHA-256:** `36f3135e61d501a38...` (recorded in `research/ocr_research_refresh/odia_failure_analysis.json`)

---

## 1. Per-Sample Forensic Summary (`n=10`)

- **Direct `ori` (`PSM 3`):** Mean CER `0.1206`
- **Direct `ori` (`PSM 6`):** Mean CER **`0.1163`** (PSM 6 improved or tied `ori` on **10/10** samples — PSM 6 itself did NOT regress Odia!)
- **Pipeline (`execute_adaptive_ocr()`):** Mean CER `0.2394`, Median CER `0.1167`

### Why Pipeline Mean CER (`0.2394`) Exceeded Direct `ori` (`0.1163`)

Two small-crop routing failures accounted for the entire gap:
1. **`indicdlp_ocr_or_004` (`63x34`, `"ପରନ୍ତୁ,"`):** Direct `ori` CER is `0.1429`. The `eng+hin+ori` probe returned `"dag,"` (4 Latin chars), causing `select_ocr_strategy()` to route to `FAST_PATH_ENG` (`eng`), yielding CER **`0.8571`**.
   - **Remediation:** Restored `len >= 5` guard for non-Indic probe results in `adaptive_ocr.py` so noisy `< 5` char Latin outputs cannot trigger `FAST_PATH_ENG`.
2. **`indicdlp_ocr_or_009` (`108x110`):** Direct `ori` CER is `0.2683`. The `eng+hin+ori` probe returned mixed Latin/Odia characters, routing to `GLOBAL_MULTILINGUAL` (`eng+hin+ori`), yielding CER **`0.7317`**.
3. **Remaining 8/10 Odia samples (`or_000`..`or_008` except `or_004`, `or_007`):** Routed to `ori` with CERs `0.0485`–`0.1510` (category: `8_matra_diacritic_confusion`).

## 2. Qualification Status for Odia Tuning

- **Status:** **`NOT QUALIFIED`** for Odia-specific rule tuning (`n=10` is too small and already inspected; `Iftesha/odia-ocr-benchmark` remains `HOLD` due to unverified upstream licenses).
- Current `PSM 6` for short regions is retained as provisional for Odia (verified non-harmful when `ori` is selected: `0.1206 -> 0.1163`).
