# DocuReady — B4 / B6 / B7 Selective Backend Intelligence Salvage Report

**Repository:** `Algoryxz/DocuReady`  
**Branch:** `feat/backend-intelligence-salvage`  
**Base (`origin/main`):** `865e03c9d0e15eb8e4d7b6acaad26fddd770b8e1`  
**Source PR:** #103 (`feat/backend-intel-and-a7-lifecycle` @ `0efb8d12419c17027e2c63e520a55ebe9cb856ff`)  

---

## 1. Features Recovered

1. **B4 — Ephemeral Duplicate Detection (`src/docuready/evidence/duplicate_detector.py`):**
   - 5-stage privacy-preserving duplicate file/page detector (`EXACT_BINARY`, `PAGE_TEXT`, `VISUAL_SIMILAR` dHash across 0/90/180/270 rotations, and `SHARED_TEMPLATE` false-positive distinction using entity anchors).
   - Uses a fresh per-audit 256-bit `os.urandom(32)` HMAC key so tokens match within a single packet audit without enabling cross-packet correlation.
   - Emits `Status.REVIEW` findings (`penalty=0`) with `file_name=""` (never automated fraud verdicts or raw filename leaks).
2. **B6 — Deterministic Evidence Graph (`src/docuready/evidence/graph.py`):**
   - In-memory deterministic `EvidenceGraph` (`NodeType`, `EdgeType`, `build_evidence_graph`) modeling `APPLICANT`, `DOCUMENT`, `PAGE`, `EXTRACTED_FIELD`, `CLAIM`, `EVIDENCE_ITEM`, `FINDING`, and `AUDIT_RUN` with `DERIVED_FROM`, `SUPPORTS`, `CONTRADICTS`, `DUPLICATES`, `CORROBORATES`, and `REQUIRES_REVIEW` edges.
   - Populates `AuditPipeline.last_duplicate_report` and `AuditPipeline.last_evidence_graph` in `src/docuready/pipeline.py`.
3. **B7 — Immutable Audit History & Run Diffing (`src/docuready/evidence/audit_history.py`):**
   - Standalone `AuditHistoryStore`, `AuditRunRecord`, `DocumentReplacementEvent`, and `compare_audit_runs()` for immutable session-scoped audit snapshots and score/finding deltas across document replacements.

---

## 2. Features Intentionally Excluded & Why

- **PR #104 Three-Mode UI & Scheme Catalogue (`f962591`, `0efb8d1`):** Large incompatible UI redesign (`1,630`-line `main.tsx` diff + 13 new TSX/TS files) that conflicts with `main`'s hardened `EVIDENCE WORKSPACE` and A7/A8 desktop flows.
- **Sidecar, IPC, Workspace, Extractor, Normalizer, Exporter (`1924663`, `c88dbbc`, `a11c566`):** Already integrated and hardened in `main` via PR #105 (P0–P8.3).
- **`sidecar/tessdata_extra/*.traineddata` binary blobs:** `main` provisions pinned `hin`/`ori` `traineddata` via `DOCUREADY_TESSERACT_DIR` / CI workflow rather than committing binary language models to Git.

---

## 3. Source PR Commits & Files Changed

- **Source Commit Selectively Ported:** `26bcefa3bfe77fd0bce741d2ef9bc573d94044a4` (only `duplicate_detector.py`, `graph.py`, `audit_history.py`, and minimal `pipeline.py` wiring).
- **Files Changed on `feat/backend-intelligence-salvage`:**
  - `src/docuready/evidence/duplicate_detector.py` *(added)*
  - `src/docuready/evidence/graph.py` *(added)*
  - `src/docuready/evidence/audit_history.py` *(added)*
  - `src/docuready/pipeline.py` *(modified — `_attach_evidence_intelligence`, `last_duplicate_report`, `last_evidence_graph`; `legacy` mode skips adding `RULE-DUP-*` findings to preserve golden baseline)*
  - `tests/test_b4_b6_b7_salvage.py` *(added — 4 focused tests)*
  - `docs/governance/PR103_AND_BRANCH_HYGIENE_AUDIT.md` *(added + arithmetic corrected: Category B = 34)*
  - `docs/governance/B4_B6_B7_SALVAGE_REPORT.md` *(added)*

---

## 4. Verification Results

- **Focused Salvage + Golden Baseline (`pytest tests/test_b4_b6_b7_salvage.py tests/test_golden_baseline.py -v`):**
  - **`17 passed, 1 warning in 4.24s`** (0 failed, 0 skipped).
- **Complete Python Suite (`%TEMP%\docuready-pkg-venv\Scripts\python.exe -m pytest -q` with `TESSDATA_PREFIX=%TEMP%\docuready-tessdata`):**
  - **`1117 passed, 0 failed, 0 skipped, 1 warning in 336.64s (0:05:36)`**.
- **Legacy Golden Baseline (`tests/golden/legacy_v0/GOLDEN_BASELINE.json`):**
  - SHA-256: `E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9` (unchanged).

---

## 5. Security, Privacy, Compatibility & Remaining Risks

- **Security / Privacy:** B4 HMAC tokens are ephemeral per packet audit; `EvidenceGraph.to_dict()` emits structural/provenance metadata without raw PII values; `AuditHistoryStore` applies `redact_text_pii()` to replacement reasons.
- **Backwards Compatibility:** Existing `AuditPipeline` return tuple `(AuditResult, Dict[DocumentType, ExtractedDocument])` is unchanged; `use_legacy_validator=True` (`execution_mode == "legacy"`) does not emit `RULE-DUP-*` findings.
- **Remaining Risks:** B4/B6/B7 outputs (`last_duplicate_report`, `last_evidence_graph`, `AuditHistoryStore`) are backend-only and not yet exposed in the Electron UI or sidecar JSON-RPC DTOs.

---

## 6. PR #103 Disposition

Keep PR #103 open as a draft until this salvage PR is reviewed and merged, then close PR #103 as superseded with a comment linking this PR.
