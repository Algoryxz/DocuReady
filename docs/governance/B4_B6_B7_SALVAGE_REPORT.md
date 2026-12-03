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
  - **`19 passed, 1 warning in 5.69s`** (0 failed, 0 skipped).
- **Complete Python Suite (`%TEMP%\docuready-pkg-venv\Scripts\python.exe -m pytest -q` with `TESSDATA_PREFIX=%TEMP%\docuready-tessdata`):**
  - **`1119 passed, 0 failed, 0 skipped, 1 warning in 295.03s (0:04:55)`**.
- **Legacy Golden Baseline (`tests/golden/legacy_v0/GOLDEN_BASELINE.json`):**
  - SHA-256: `E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9` (unchanged).

---

## 5. Security, Privacy, Compatibility & Remaining Risks

- **Security / Privacy:** B4 HMAC tokens are ephemeral per packet audit; `EvidenceGraph.to_dict()` emits structural/provenance metadata without raw PII values and sanitizes non-opaque `packet_id` / directory basenames (`_opaque_packet_id`); `AuditHistoryStore` applies `redact_text_pii()` to replacement reasons and filenames.
- **Backwards Compatibility:** Existing `AuditPipeline` return tuple `(AuditResult, Dict[DocumentType, ExtractedDocument])` is unchanged; `use_legacy_validator=True` (`execution_mode == "legacy"`) skips evidence-stage overhead and does not emit `RULE-DUP-*` findings.
- **Remaining Risks:** B4/B6/B7 outputs (`last_duplicate_report`, `last_evidence_graph`, `last_evidence_bundle`, `AuditHistoryStore`) are backend-only and not yet exposed in the Electron UI or sidecar JSON-RPC DTOs.

---

## 6. CodeRabbit Review Remediation & Dispositions (PR #106)

| Thread / Finding | Classification | Remediation & Evidence |
|---|---|---|
| `PRRT_kwDOVtR1gc6-mAVg` (`PR103_AND_BRANCH_HYGIENE_AUDIT.md:161`) | **Valid** | Updated PR #103 disposition to wait for PR #106 merge before closing as superseded with a link to PR #106. |
| `PRRT_kwDOVtR1gc6-mAVk` (`audit_history.py:78`) | **Valid** | `to_dict()` now returns `copy.deepcopy` of `summary_counts`, `document_slots`, and `findings_snapshot`. |
| `PRRT_kwDOVtR1gc6-mAVt` (`audit_history.py:86`) | **Valid** | `compare_audit_runs()` keys findings by `(rule_id, field, sorted(documents_involved), occ_idx)` instead of `rule_id` alone. |
| `PRRT_kwDOVtR1gc6-mAVz` (`audit_history.py:182`) | **Valid** | Both `record_initial_run()` and `record_replacement_run()` `copy.deepcopy` `summary_counts` and `findings_snapshot`. |
| `PRRT_kwDOVtR1gc6-mAV7` (`audit_history.py:217`) | **Valid** | `_snapshot_slots()` retains existing `doc_id` and `replaces` for unchanged slots across replacements. |
| `PRRT_kwDOVtR1gc6-mAWD` (`duplicate_detector.py:181`) | **Valid** | Skips page opening/rendering for `status != "VALID"` or `page_count > MAX_PDF_PAGES` (`len(pdf_doc) > MAX_PDF_PAGES`). |
| `PRRT_kwDOVtR1gc6-mAWK` (`duplicate_detector.py:188`) | **Valid** | Carries packet-local `doc_uid` (`doc-000`, ...) through page text & dHash indexes; skips only `uid_a == uid_b and pa == pb`. |
| `PRRT_kwDOVtR1gc6-mAWP` (`duplicate_detector.py:331`) | **Valid** | Derives `RULE-DUP-<8HEX>` deterministically from SHA-256 of `(kind, uid_a:pa, uid_b:pb)`. |
| `PRRT_kwDOVtR1gc6-mAWT` (`graph.py:137` + `pipeline.py:157`) | **Valid (CWE-359)** | `pipeline.py` generates opaque `pkt-<12hex>` when `packet_id` is omitted; `graph.py` applies `_opaque_packet_id()` consistently. |
| `PRRT_kwDOVtR1gc6-mAWZ` (`graph.py:142`) | **Valid** | Each uploaded document receives a unique `doc:{uid}` node and `DUPLICATES` edges link `doc_uid_a` -> `doc_uid_b` without self-loops. |
| `PRRT_kwDOVtR1gc6-mAWe` (`pipeline.py:352`) | **Valid** | `_AuditedDocuments` & `_last_ingested_docs` retain all ingested files; `replace_document_and_reaudit` updates only the replaced file. |
| Arch Minor #2 (Evidence workload budget) | **Valid** | Bounded `MAX_DUPLICATE_DOCS=25`, `MAX_PDF_PAGES=50`, `MAX_TOTAL_PAGE_HASHES=250`, `cancel_check` checkpoints, `legacy` skip, and exception isolation. |
| Arch Trivial #1 (Atomic run-owned publication) | **Valid** | Resets evidence attributes at attempt start, generates unique per-attempt `run_id`, and publishes `last_evidence_bundle` atomically. |
| Arch Trivial #2 (History lineage contract) | **Valid** | `record_initial_run()` rejects overwrite (`ValueError`); `record_replacement_run()` mutates `parent_run` only after successor & diff succeed. |

### 6.1 Second CodeRabbit Pass Remediation (`9540045`)

| Finding | Classification | Remediation & Verification |
|---|---|---|
| `pipeline.py:391` (Reconcile retained uploads with `current_docs`) | **Valid (Major)** | Reconciles caller-added/updated `current_docs` slots with retained `_ingested_docs` while preserving extra uploads. |
| `pipeline.py:273` (Atomic evidence enrichment) | **Valid (Major)** | Stages duplicate findings & readiness in a copy before `build_evidence_graph`; resets `last_*` on failure/cancellation. |
| `duplicate_detector.py:146` (Stable upload identity) | **Valid (Major)** | Separates positional `doc_uid` (for graph) from packet-scoped content/path `stable_id` (`up-<16hex>`) for `RULE-DUP-*` IDs. |
| `graph.py:141` (Full `run_id` sanitization) | **Valid (Major)** | Normalizes entire caller-provided `run_id` via `_opaque_run_id()` across graph `run_id`, node ID, and node label. |
| `pipeline.py:166` (Legacy default `packet_id`) | **Valid (Major)** | Preserves `os.path.basename(packet_dir)` when `packet_id=None` in `legacy` mode; keeps opaque `pkt-<12hex>` in `pack` mode. |
| `duplicate_detector.py:281` + `tests` (Visual text guard & page test) | **Valid (Minor)** | Guard compares `ua != ub` (doc UIDs); test asserts `PAGE_TEXT` match with `page_a == 1`, `page_b == 1`. |
| `tests/test_b4_b6_b7_salvage.py:107` (Positional ID stability test) | **Valid (Minor)** | Removes first binary duplicate pair so remaining pair shifts positional indices while retaining identical `rule_id`s. |
| `tests/test_b4_b6_b7_salvage.py:222` (External replacement test) | **Valid (Minor)** | Replacement PDF created outside packet dir; asserts original `INCOME_CERT` duplicate finding survives `RESIDENCE_CERT` replacement. |
| `pipeline.py:401` (Promote already-ingested replacement) | **Valid (Minor)** | Matches `replacement_file_path` by normalized path (not bytes) and promotes existing upload without duplicating records. |
| `graph.py:306` (Omit dangling `DUPLICATES` edges) | **Valid (Minor)** | Emits `DUPLICATES` edges only when both `src_id` and `dst_id` exist as `DOCUMENT` nodes in `graph.nodes`. |
| Arch Minor #1–#4 (Workload, Streamlit basenames, bounded cache, bundle lifecycle) | **Valid (Minor)** | Streaming 64 KB hashing, 4M-pixel render thumbnail cap, pairing-loop `cancel_check`, `_is_explicit_file_path()` ignores bare basenames, LRU `_MAX_CACHED_PACKETS=16` + `clear_packet_cache()` + legacy bypass, pre-cancel bundle reset. |
| Arch Trivial (`audit_history.py` thread-safety & isolation) | **Valid (Trivial)** | Added `threading.RLock`, `copy.deepcopy` on stored/returned `ExtractedDocument` snapshots, and rejection of missing parent/slot or non-active supersession. |

**Final Qualification after Second Remediation:**
- Focused tests (`tests/test_b4_b6_b7_salvage.py`, `tests/test_golden_baseline.py`): **20 passed, 1 warning in 5.70s**
- Complete Python suite (`pytest -q` with `TESSDATA_PREFIX=%TEMP%\docuready-tessdata`): **1,120 passed, 0 failed, 0 skipped, 1 warning in 250.85s**
- `tests/golden/legacy_v0/GOLDEN_BASELINE.json` SHA-256: `E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9` (unchanged)

### 6.2 Final Outstanding Review Findings (`9cc0157`)

| Finding | Classification | Remediation & Verification |
|---|---|---|
| `duplicate_detector.py:274` + PDF backends (Pre-allocation pixel budget) | **Valid (Major)** | Added `compute_safe_render_scale()` (`MAX_RENDER_PIXELS = 4_000_000`) in `pdf_backend/base.py`; enforced pre-allocation scale in `PyMuPDFPageBackend.render_to_image()` and `PdfiumPageBackend.render_to_image()` without raising DPI above requested; rejects invalid/non-finite dimensions with `ValueError`. |
| `audit_history.py:257` (Missing predecessor slot) | **Valid (Minor)** | Absent predecessor slots now set `old_doc_id = None` and `replaces = None` instead of synthesizing a fake predecessor ID; existing slots preserve their actual `doc_id`. |
| `pipeline.py:452` (Replacement-first ordering) | **Valid (Minor)** | `replace_document_and_reaudit()` always omits `norm_replaced`, promotes `norm_replacement` once regardless of iteration order, and preserves unrelated uploads. |
| `pipeline.py:459` (Duplicate-slot bookkeeping) | **Valid (Minor)** | When `replacement_name` is already in `duplicate_slots[doc_type]`, removes `replaced_name` instead of renaming it to `replacement_name` and drops singletons, preventing false `RULE-SLOT-DUP`. |
| `graph.py:171` (Fallback UID namespace) | **Valid (Minor)** | Unmapped documents receive `doc-extra-{seq:03d}` (disjoint from `doc-{idx:03d}`), preventing collisions with absent report UIDs. |
| Arch Minor #2 (Streamlit coverage degradation) | **Confirmed / Mitigated** | Added `DuplicateReport.skipped_unavailable_files` (exposed in `to_summary_dict()`) so callers can observe when unavailable/basename-only files bypass binary/PDF checks. |
| Arch Minor #1 & Trivial #1–#2 (Second PDF pass, cache count bound, in-memory history atomicity) | **Dispositioned** | Pre-allocation pixel cap bounds render memory; `_MAX_CACHED_PACKETS = 16` + `clear_packet_cache()` + `legacy` skip bound instance cache; `threading.RLock` + `ACTIVE` parent check + pre-built snapshots keep in-memory history consistent. |

**Final Qualification after Third Remediation:**
- Focused tests (`tests/test_b4_b6_b7_salvage.py`, `tests/test_golden_baseline.py`, `tests/test_pdf_backend.py`): **28 passed, 1 warning in 3.92s**
- Complete Python suite (`pytest -q` with `TESSDATA_PREFIX=%TEMP%\docuready-tessdata`): **1,122 passed, 0 failed, 0 skipped, 1 warning in 244.96s (0:04:04)**
- `tests/golden/legacy_v0/GOLDEN_BASELINE.json` SHA-256: `E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9` (unchanged)

### 6.3 Final Status Verification (`c0ed24773b97317ea0a82d98a37e32c959315a26`)

- **PR #106 State:** Open, `mergeable_state: clean`, HEAD `c0ed24773b97317ea0a82d98a37e32c959315a26` on `feat/backend-intelligence-salvage`.
- **GitHub Actions & Checks (`11/11 success`):**
  - `build-and-qualify`: `success`
  - `test (3.11)`, `test (3.12)`, `test (3.13)`, `test (3.14)` (both runs): `success`
  - `CodeRabbit`: `success`
  - `Vercel Preview Comments`: `success`
- **Newest CodeRabbit Review (`6155495791`, `2026-12-02T17:05:16Z`):** Explicitly reviewed `9cc0157` -> `c0ed247`: **0 Major**, **4 Minor** (1 new inline + 3 architectural), **1 Trivial** (architectural).
  - **New Inline Finding (`discussion_r4773206433` — Minor):** `src/docuready/evidence/audit_history.py:213-215` — *Redact finding text before it enters audit history* (`findings_snapshot` in `record_initial_run` / `record_replacement_run`).
- **Review Threads (28 total: 24 resolved, 4 unresolved):**
  - **3 older outdated unresolved threads (`is_outdated: true`):**
    1. `discussion_r4769300266` (`duplicate_detector.py`, `2026-12-02T12:11:57Z`) — stable duplicate finding IDs; fixed in `9cc0157`, not re-flagged in `c0ed247` review.
    2. `discussion_r4769300274` (`graph.py`, `2026-12-02T12:11:57Z`) — packet/run ID privacy; fixed in `9540045`/`9cc0157`, not re-flagged in `c0ed247` review.
    3. `discussion_r4769980204` (`pipeline.py`, `2026-12-02T13:07:02Z`) — retained upload reconciliation & replacement ordering; fixed in `9cc0157`/`c0ed247`, not re-flagged in `c0ed247` review.
  - **1 active unresolved thread (`is_outdated: false`):**
    4. `discussion_r4773206433` (`audit_history.py:213-215`, `2026-12-02T17:05:15Z`, Minor) — **Fixed** in this remediation via `_redact_findings_snapshot()` (`redact_audit_result_dict`), plus `redact_noncanonical_filenames(redact_text_pii(...))` on `DocumentReplacementEvent` filenames.
  - *Note on thread resolution:* `github-mcp-server` does not expose a GraphQL thread-resolution mutation tool and shell `gh` is unauthenticated, so the 3 verified outdated threads (`discussion_r4769300266`, `discussion_r4769300274`, `discussion_r4769980204`) and `discussion_r4773206433` await UI/maintainer resolution after CodeRabbit confirms the new HEAD.

#### Architectural Observations Disposition (`6155495791`)
- **Second PDF pass latency / aggregate time budget (Minor):** **Mitigated / Deferred** — bounded by `MAX_DUPLICATE_DOCS=25`, `MAX_PDF_PAGES=50`, `MAX_TOTAL_PAGE_HASHES=250`, `MAX_RENDER_PIXELS=4_000_000`, streaming 64 KB hashing, `cancel_check`, and `legacy` skip; aggregate wall-clock timeout deferred.
- **Streamlit unavailable-file coverage marker (Minor):** **Mitigated / Deferred** — `DuplicateReport.skipped_unavailable_files` and `to_summary_dict()` surface partial coverage; `AuditResult` / UI banner deferred.
- **In-process packet-cache retention (Minor):** **Already Mitigated** — `_MAX_CACHED_PACKETS=16` LRU eviction, `clear_packet_cache()`, and `legacy` skip bound instance retention; caller-held `_AuditedDocuments` lifetime is controlled by the caller.
- **`AuditHistoryStore` locking vs caller idempotency (Trivial):** **Deferred** — `threading.RLock`, `ACTIVE` parent validation, and pre-built snapshots preserve single-process consistency; idempotency keys / transactional persistence are out of scope for this ephemeral session store.

**Final Qualification after PII Redaction Remediation:**
- Focused tests (`tests/test_b4_b6_b7_salvage.py`, `tests/test_golden_baseline.py`): **23 passed, 1 warning in 8.81s**
- Complete Python suite (`pytest -q` with `TESSDATA_PREFIX=%TEMP%\docuready-tessdata`): **1,123 passed, 0 failed, 0 skipped, 1 warning in 231.42s (0:03:51)**
- `tests/golden/legacy_v0/GOLDEN_BASELINE.json` SHA-256: `E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9` (unchanged)

---

## 7. PR #103 & Post-Merge Disposition

- **PR #106 (`ed3d262`):** Merged into `main` at `30d2cd5672fd7d3172399b0010c9684e5b1dfa82`.
- **PR #103 (`0efb8d12`):** Closed as superseded (not merged).
- **Post-Merge Smoke (`30d2cd5`):** `pytest tests/test_b4_b6_b7_salvage.py tests/test_golden_baseline.py -q` — **23 passed, 1 warning in 6.95s**; `GOLDEN_BASELINE.json` SHA-256 unchanged (`E8FB1A6B842A47089937777133DE79E1E7F704BEE591D5B4471A1A90BC8C5FA9`).
- **Branch Cleanup:** Safely deleted 36 merged/superseded remote branches (`42 -> 6` retained: `main`, `feat/backend-intel-and-a7-lifecycle`, `feat/document-check-modes-and-scheme-catalogue`, `research/puredocbench-indicdlp-refresh`, `task/loop33-ocr-raster-pixel-budget`, `loop-01-osd-performance-analysis`) and 10 merged local branches (`12 -> 2`).
