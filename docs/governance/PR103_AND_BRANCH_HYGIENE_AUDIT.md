# DocuReady — PR #103 Conflict Diagnosis & Remote Branch Hygiene Audit

**Repository:** `Algoryxz/DocuReady`  
**Canonical Checkout:** `C:\Users\AYUSH\OneDrive\Desktop\DocuReady-consolidation`  
**Current `origin/main` HEAD:** `865e03c9d0e15eb8e4d7b6acaad26fddd770b8e1` (`Merge pull request #105`)  
**Audited Draft PR:** #103 (`feat/backend-intel-and-a7-lifecycle` @ `0efb8d12419c17027e2c63e520a55ebe9cb856ff`)  
**GitHub Repo Setting:** `delete_branch_on_merge = false`  
**Audit Mode:** **READ-ONLY** *(no branches, PRs, worktrees, or `main` modified)*

---

## 1. Gate 1 — Exact PR #103 Conflict Report

### Commit Graph & Merge-Tree Summary
- **`origin/main`:** `865e03c9d0e15eb8e4d7b6acaad26fddd770b8e1`
- **`origin/feat/backend-intel-and-a7-lifecycle`:** `0efb8d12419c17027e2c63e520a55ebe9cb856ff`
- **Merge Base:** `23a3e0962c60c83c09bb6a2265ea994730b0f5c9`
- **Divergence:** **10 commits ahead**, **94 commits behind** `origin/main` (`git rev-list --left-right --count origin/main...origin/feat/backend-intel-and-a7-lifecycle` = `94  10`)
- **PR #103 Diff Scope:** 74 changed files (`+10,531 / -2,565`), including merged PR #104 (`0efb8d1` / `f962591`) on top of the B1–B7 branch.
- **Non-Destructive `git merge-tree --write-tree` Result:**
  - **18 actual conflicting paths** (17 content conflicts + 1 `add/add` conflict).
  - **10 shared paths merged cleanly** without conflict (`apps/desktop/package.json`, `apps/desktop/src/main/workspace.ts`, `apps/desktop/src/renderer/styles.css`, `src/docuready/domain/enums.py`, `src/docuready/domain/models.py`, `src/docuready/report/redact.py`, `src/docuready/rules/primitives.py`, `src/docuready/rules/validator.py`, `tests/test_desktop_sidecar_protocol.py`, `tests/test_redaction_safe_logging.py`).
  - **46 PR #103-only paths** have no counterpart on `main`.

### Actual Conflicting Files (18 Paths)

| # | Conflicting Path | Conflict Type | `main` (PR #105) Behavior | PR #103 Behavior | Disposition |
|---|---|---|---|---|---|
| 1 | `apps/desktop/src/main/ipc.ts` | Content | A6/A7/A8 hardened IPC (`workflow:*`, `report:export`, `session:clear`, staging lifetime, generation guards) | Pre-consolidation A7 + mode/catalogue IPC handlers | **Keep `main`**; port only if a new UI mode is adopted |
| 2 | `apps/desktop/src/main/sidecar.ts` | Content | Hardened sidecar lifecycle (`lateSettlersByReqId`, `ReplacementOutcomeError`, `cancelAudit`) | Earlier A7 `replace_document` + B4/B6/B7 DTOs + progress events | **Keep `main`** |
| 3 | `apps/desktop/src/preload.ts` | Content | Typed A6/A7/A8 preload bridge | Earlier preload bridge + check-mode methods | **Keep `main`** |
| 4 | `apps/desktop/src/renderer/components/DocumentNav.tsx` | Content | 7 canonical slot states + finding counts | Modern Archive UX + slot navigation | **Keep `main`** |
| 5 | `apps/desktop/src/renderer/components/FindingPanel.tsx` | Content | Hardened evidence/page-ref provenance panel | Live Document Intelligence + B6 evidence panel | **Keep `main`** |
| 6 | `apps/desktop/src/renderer/main.tsx` | Content | `EVIDENCE WORKSPACE` + `DocumentReplacementPanel` + `sessionGenerationRef` | `Modern Archive UX` + 3-mode stepper (`1,630` lines changed) | **Keep `main`** (incompatible UI redesign) |
| 7 | `apps/desktop/src/shared/evidence.ts` | Content | Hardened evidence normalization & `documentRef` | B4/B6/B7 evidence helpers | **Keep `main`** |
| 8 | `apps/desktop/src/shared/types.ts` | Content | Strict A8 `RedactedAuditResult`, `ApplicantSessionState`, `SlotStatusSummary` | B4/B6/B7 + check-mode DTOs | **Keep `main`** |
| 9 | `apps/desktop/tests/evidence.test.ts` | Content | `main` evidence test suite | PR #103 evidence test additions | **Keep `main`** |
| 10 | `apps/desktop/tests/workflow_lifecycle.test.ts` | Content | Hardened desktop lifecycle & cancellation tests | Earlier lifecycle tests | **Keep `main`** |
| 11 | `sidecar/docuready_sidecar.py` | Content | `ApplicantWorkflowManager` + `cancel_audit` + `workflow_replace_document` + redacted DTOs | B4/B6/B7 + check-mode sidecar handlers | **Keep `main`** |
| 12 | `sidecar/docuready_sidecar.spec` | Content | `DOCUREADY_TESSERACT_DIR` + `tessdata_extra` + `packs` bundling | Bundles `tessdata_extra/hin.traineddata` & `ori.traineddata` directly in repo | **Keep `main`** (CI downloads pinned tessdata) |
| 13 | `src/docuready/ingest/extractor.py` | Content | Hardened Indic/PDF extraction on `main` | Commit `c88dbbc` Indic script preservation | **Keep `main`** (already consolidated via PR #105) |
| 14 | `src/docuready/normalize/normalizer.py` | Content | Hardened Indic/date normalization on `main` | Commit `c88dbbc` crores/ISO date disambiguation | **Keep `main`** |
| 15 | `src/docuready/pipeline.py` | Content | `PackExecutionEngine` default (`generic.demo`) + `AuditCancelledError` | Wires `duplicate_detector`, `evidence.graph`, `audit_history` | **Keep `main`**; selectively port B4/B6/B7 hooks if desired |
| 16 | `src/docuready/report/exporter.py` | Content | Hardened filename/PII redaction (`P8.2`) | Earlier exporter update | **Keep `main`** |
| 17 | `tests/test_indic_applicant_extraction.py` | **Add/Add** | Consolidated Indic extraction tests | PR #103 Indic extraction tests | **Keep `main`** |
| 18 | `tests/test_normalizer.py` | Content | Consolidated normalizer tests | PR #103 normalizer tests | **Keep `main`** |

---

## 2. Gate 2 — B1–B7 Feature Coverage Comparison vs. `main`

| Feature Area | Status on `main` (`865e03c`) | PR #103 Implementation | Salvageable? |
|---|---|---|---|
| **Backend Document Intelligence (B1–B3, cross-doc)** | **Integrated** (`src/docuready/evidence/cross_document.py`, `calibrator.py`, `features.py`, `states.py`) | `26bcefa` cross-doc intelligence | Already superseded/integrated on `main` |
| **Ephemeral Duplicate Detection (B4)** | **Missing** (`duplicate_detector.py` absent on `main`) | `src/docuready/evidence/duplicate_detector.py` (346 lines; 5-stage per-audit 256-bit HMAC detector) | **Yes** — isolated module + `tests/test_backend_intelligence_b1_b7.py` |
| **Evidence Graph (B6)** | **Missing** (`graph.py` absent on `main`) | `src/docuready/evidence/graph.py` (297 lines; `NodeType`/`EdgeType` provenance graph) | **Yes** — isolated module |
| **Audit History & Run Comparison (B7)** | **Partial** (`ApplicantWorkflowManager` tracks `replacement_history` & `DocumentVersionRecord`, not immutable `AuditRun` diffs) | `src/docuready/evidence/audit_history.py` (272 lines; `AuditRun`, `DocumentReplacementEvent`) | **Optional** — evaluate if immutable run-diffing is needed beyond `workflow.py` |
| **Indic Extraction & Normalization** | **Integrated** (PR #105 + `test_indic_applicant_extraction.py`) | `c88dbbc` | Already integrated / superseded |
| **Privacy & Redaction** | **Integrated & Hardened** (`redact.py`, `exporter.py`, `assertRedactedAuditResult`) | `0a69d75` docs + earlier `redact.py` | Superseded by `main` (P0–P8.3 hardening) |
| **Sidecar & A7 Replacement Lifecycle** | **Integrated & Hardened** (`workflow.py`, `docuready_sidecar.py`, `sidecar.ts`, `ipc.ts`) | `1924663` (earlier A7 lifecycle) | Superseded by `main` (P0–P8.3 hardening) |
| **Three-Mode Check & Scheme Catalogue (`PR #104`)** | **Missing** (merged into PR #103 branch via `0efb8d1`, never into `main`) | `f962591` + 13 UI components (`checkCatalogues.ts`, `schemeRequirements.ts`, etc.) | **Requires separate design/re-scoping** if desired; conflicts heavily with `main` UI |

**Summary:** PR #103 is **not needed as a whole** and cannot be merged as-is without reverting P0–P8.3 hardening and causing 18 file conflicts. Only **B4 (`duplicate_detector.py`)**, **B6 (`graph.py`)**, and optionally **B7 (`audit_history.py`)** (plus `tests/test_backend_intelligence_b1_b7.py`) are clean salvage candidates for a small future branch off `main`.

---

## 3. Gate 3 — All 41 Remote Branches Inventory & Classification

**Why branches remain after merge:** GitHub repository setting `delete_branch_on_merge = false` prevents automatic deletion of head branches when PRs are merged.

*(Total live remote heads: **41** via `git ls-remote --heads origin`; `origin/HEAD` is excluded as a symbolic ref.)*

### A. Main & Protected / Active Primary Branches (1)
| Branch | Tip SHA | Last Commit Date | Ancestor of `main` | Ahead / Behind | Associated PR | Notes |
|---|---|---|---|---|---|---|
| `main` | `865e03c9d0` | `2026-12-02T00:33:26+05:30` | `True` | `0 / 0` | — | Protected default integration branch |

### B. Merged Branches Already Integrated into `main` (34)
*(All `anc=True, ahead=0` or squash-merged PRs whose work is on `main`)*

| Branch | Tip SHA | Last Commit | Ancestor | Ahead / Behind | PR # |
|---|---|---|---|---|---|
| `integration/nirman-docuready-consolidation` | `226a2bd4aa` | `2026-12-01` | `True` | `0 / 1` | #105 (Merged) |
| `backend/document-intelligence-hardening` | `1eca2a5a45` | `2026-11-28` | `True` | `0 / 51` | — (Ancestor of `main`) |
| `docs/docuready-2.0-kickoff-baseline` | `9755eed7ee` | `2026-11-28` | `True` | `0 / 42` | #99 (Merged) |
| `docs/post-g2-merge-governance-accuracy` | `6f5ea688d9` | `2026-11-16` | `True` | `0 / 262` | #73 (Merged) |
| `docs/post-merge-pr90-status-reconciliation` | `eadcd5fb4b` | `2026-11-28` | `True` | `0 / 62` | #92 (Merged) |
| `docs/post-merge-t3.3-governance-reconciliation` | `535c38f2b9` | `2026-11-27` | `True` | `0 / 134` | #86 (Merged) |
| `docs/post-pr72-pr73-final-mainline-reconciliation` | `8dc1de20c6` | `2026-11-16` | `True` | `0 / 257` | #74 (Merged) |
| `docs/post-pr87-pr88-status-reconciliation` | `3230288f15` | `2026-11-27` | `True` | `0 / 122` | #89 (Merged) |
| `docs/t3.2-acceptance-evidence-wording-followup` | `320cd77167` | `2026-11-21` | `True` | `0 / 145` | #84 (Merged) |
| `docs/t3.2-formal-acceptance-reconciliation` | `f5d8cd728a` | `2026-11-21` | `False` | `1 / 147` | #83 (Squash-merged) |
| `feat/T4.2-indic-ocr-numerals` | `27b2575f82` | `2026-11-27` | `True` | `0 / 126` | #87 (Merged) |
| `feat/electron-desktop-foundation` | `e400e31832` | `2026-11-16` | `True` | `0 / 236` | — (Ancestor of `main`) |
| `feat/loop5-independent-validation-and-demo` | `a9806ae86a` | `2026-11-20` | `True` | `0 / 159` | #81 (Merged) |
| `feat/loop6-release-integrity-and-reproducibility` | `360c3fb72f` | `2026-11-19` | `True` | `0 / 185` | #76 (Merged) |
| `feat/t4-2-indic-ocr-evaluation-corpus` | `3ad7dab006` | `2026-11-28` | `True` | `0 / 39` | #101 (Merged) |
| `fix/T2.4-classification-hardening` | `96d00fae31` | `2026-11-16` | `True` | `0 / 262` | #72 (Merged) |
| `fix/T2.4-post-merge-hardening` | `0ed1c74ab7` | `2026-11-20` | `True` | `0 / 243` | #80 (Merged) |
| `fix/T3.3-aadhaar-and-field-present-safety` | `1f3721e7da` | `2026-11-27` | `True` | `0 / 132` | #88 (Merged) |
| `fix/T4.2-indic-candidate-dedup` | `7977b67217` | `2026-11-28` | `True` | `0 / 52` | #95 (Merged) |
| `fix/T4.2-indic-extraction-remediation` | `27695d3d50` | `2026-11-28` | `True` | `0 / 59` | #93 (Merged) |
| `fix/ci-memory-stability-docuready-2` | `bf045e2628` | `2026-11-28` | `True` | `0 / 40` | #100 (Merged) |
| `fix/ci-verification-stabilisation` | `4312adc1c1` | `2026-11-28` | `False` | `1 / 57` | #94 (Squash-merged) |
| `fix/final-ocr-benchmark-review` | `38ad8c810b` | `2026-11-28` | `True` | `0 / 48` | #97 (Merged) |
| `fix/github-actions-green` | `9717ae56b3` | `2026-11-28` | `True` | `0 / 58` | — (Ancestor of `main`) |
| `fix/loop03-memory-test-validity` | `9f57bb877e` | `2026-11-28` | `True` | `0 / 35` | #102 (Merged) |
| `fix/ocr-cache-identity-and-manifest-type` | `fcc67c71f0` | `2026-11-28` | `True` | `0 / 46` | #98 (Merged) |
| `fix/ocr-tessdata-and-benchmark-integrity` | `d7b694b496` | `2026-11-28` | `True` | `0 / 52` | #96 (Merged) |
| `fix/windows-release-qualification-post-pr81` | `70eb10e3f8` | `2026-11-21` | `True` | `0 / 149` | #82 (Merged) |
| `sync/repository-consolidation` | `d01fddc655` | `2026-11-28` | `True` | `0 / 68` | #91 (Merged) |
| `task/T2.4-slot-validation` | `1067f9bef4` | `2026-11-16` | `False` | `1 / 268` | #69 (Squash-merged) |
| `task/T3.1-pack-schema-loader-lint` | `d6f9fd1fb2` | `2026-11-16` | `True` | `0 / 252` | #75, #77 (Merged) |
| `task/T3.2-primitives-generic-demo-port` | `db20885594` | `2026-11-17` | `True` | `0 / 249` | #78 (Merged) |
| `task/T3.2.1-post-merge-safety-equivalence` | `97f98d53e7` | `2026-11-17` | `True` | `0 / 247` | #79 (Merged) |
| `task/T3.3-odisha-subhadra-pack` | `d7303cc6ee` | `2026-11-28` | `True` | `0 / 119` | #85, #90 (Merged) |

*(Note: 34 branches in Category B above, plus 1 in A, 1 in E, 1 in C, 2 in D, 2 in F = **41 total remote branches**.)*

### C. Stale Branches with No Unique Valuable Work (1)
| Branch | Tip SHA | Last Commit | Ancestor | Ahead / Behind | PR # | Notes |
|---|---|---|---|---|---|---|
| `fix/windows-exe-startup-and-ci` | `96b6b3ff4c` | `2026-11-16` | `False` | `2 / 206` | — | Health-gate & bundled-runtime startup checks already superseded on `main` |

### D. Active / Experimental Branches with Unique Commits (2)
| Branch | Tip SHA | Last Commit | Ancestor | Ahead / Behind | PR # | Unique Commits |
|---|---|---|---|---|---|---|
| `research/puredocbench-indicdlp-refresh` | `bb863e61b5` | `2026-11-30` | `False` | `2 / 34` | — | `bb863e6` (`OCRResultCache`), `0883629` (OCR forensics) |
| `task/loop33-ocr-raster-pixel-budget` | `4ed69e3191` | `2026-11-29` | `False` | `1 / 34` | — | `4ed69e3` (`bounded PDF raster sizing policy`) |

### E. Branches Associated with Open PRs (1)
| Branch | Tip SHA | Last Commit | Ancestor | Ahead / Behind | PR # | Notes |
|---|---|---|---|---|---|---|
| `feat/backend-intel-and-a7-lifecycle` | `0efb8d1241` | `2026-11-30` | `False` | `10 / 94` | #103 (Open Draft) | Dirty/conflicting; superseded except B4/B6/B7 & PR #104 UI modes |

### F. Unknown / Special Ownership Status (2)
| Branch | Tip SHA | Last Commit | Ancestor | Ahead / Behind | PR # | Notes |
|---|---|---|---|---|---|---|
| `feat/document-check-modes-and-scheme-catalogue` | `f962591046` | `2026-11-29` | `False` | `9 / 94` | #104 (Merged into PR #103, not `main`) | Target was `feat/backend-intel-and-a7-lifecycle` |
| `loop-01-osd-performance-analysis` | `910600e535` | `2026-11-22` | `False` | `1 / 144` | — | Single commit `910600e` (`docs: add Loop 01 OSD performance investigation`) |

---

## 4. Gate 4 — Local Repository & Worktree Hygiene

- **Local vs. Remote Tracking:**
  - `git ls-remote --heads origin` = **41** live branches; `refs/remotes/origin/*` = **41** matching remote-tracking branches (+ `origin/HEAD`). **Zero** stale remote-tracking refs and **zero** missing local tracking refs.
- **Worktrees:**
  1. `C:\Users\AYUSH\OneDrive\Desktop\DocuReady-consolidation` — `main` (`865e03c9d0e15eb8e4d7b6acaad26fddd770b8e1`). Contains untracked release/closure reports (`P8_*.md`, `POST_MERGE_RELEASE_GATES_REPORT.md`, `RELEASE_DECISIONS_REQUIRED.md`, `docs/release-evidence/`), `package.json`, `pnpm-lock.yaml`, `eng.traineddata`, `osd.traineddata`, `memory_profile_loop*.py`, and `docs/governance/PR103_AND_BRANCH_HYGIENE_AUDIT.md`.
  2. `C:\Users\AYUSH\OneDrive\Desktop\DocuReady` (sibling checkout, preserved) — `fix/loop03-memory-test-validity` (`9f57bb877e2fd6f76a16e30ca061fe375721027b`).
- **Local Branches:**
  - `fix/ci-verification-stabilisation` (`4100607`, behind `origin` by 1 — squash-merged PR #94).
  - `task/T3.3-odisha-subhadra-pack` (`fe73c4d`, behind `origin` by 17 — merged PR #85/#90).
  - `integration/nirman-docuready-consolidation` (`226a2bd`, matches `origin`, merged into `main` via PR #105).
  - 7 other local branches (`docs/post-merge-t3.3-governance-reconciliation`, `fix/T3.3-aadhaar-and-field-present-safety`, `fix/ci-memory-stability-docuready-2`, `fix/final-ocr-benchmark-review`, `fix/loop03-memory-test-validity`, `fix/ocr-cache-identity-and-manifest-type`, `fix/ocr-tessdata-and-benchmark-integrity`) match their merged `origin/*` tips.

---

## 5. Safe Recommendations & Cleanup Plan (No Destructive Action Taken)

1. **PR #103 Disposition:** Keep PR #103 open as a draft until the selective salvage PR ([#106](https://github.com/Algoryxz/DocuReady/pull/106), which recovers the missing **B4 (`duplicate_detector.py`)**, **B6 (`graph.py`)**, and **B7 (`audit_history.py`)** functionality) is reviewed and merged. Once PR #106 is merged and the maintainer confirms no additional unique work needs preservation, close PR #103 as superseded with an explanatory comment linking PR #106. Do **not** merge PR #103 into `main`.
2. **Proposed Remote Branch Cleanup List (35 branches, after maintainer review):**
   - Delete the **34 Category B** already-merged branches and **1 Category C** superseded branch (`fix/windows-exe-startup-and-ci`).
3. **Explicit Preservation List (6 branches, DO NOT DELETE):**
   - `main` (default branch)
   - `feat/backend-intel-and-a7-lifecycle` & `feat/document-check-modes-and-scheme-catalogue` (preserve until PR #103/B4/B6/mode-catalogue salvage decision is finalized)
   - `research/puredocbench-indicdlp-refresh` (unique OCR cache/research commits)
   - `task/loop33-ocr-raster-pixel-budget` (unique raster pixel budget commit)
   - `loop-01-osd-performance-analysis` (preserve or archive its 1 investigation doc commit before deleting)
4. **Recommended Future Branch Hygiene Policy:**
   - Enable `delete_branch_on_merge = true` on `Algoryxz/DocuReady` once the current backlog is reviewed.
   - Run `git fetch --prune` periodically in local clones after merged branches are deleted remotely.
   - Require new feature/salvage branches to branch directly from `origin/main` rather than stacking onto long-lived unmerged feature branches.

---

## 6. Post-PR #106 Executed Branch Cleanup (`main` @ `30d2cd5672fd7d3172399b0010c9684e5b1dfa82`)

- **PR #106 (`feat/backend-intelligence-salvage`, `ed3d262`):** Merged into `main` at `30d2cd5672fd7d3172399b0010c9684e5b1dfa82`.
- **PR #103 (`feat/backend-intel-and-a7-lifecycle`):** Closed as superseded (not merged).
- **Open PRs:** `0`.

### Before / After Branch Inventory

| Metric | Before | After |
|---|---:|---:|
| Remote branches | 42 | 6 |
| Local branches | 12 | 2 |
| Remote-tracking branch refs | 42 | 6 |
| Preserved unique/default remote branches | 6 | 6 |
| Safely deleted remote branches | 0 | 36 |
| Safely deleted local branches (`git branch -d`) | 0 | 10 |
| Worktrees | 2 | 2 |

### Deleted Remote Branches (36)
- **34 Category B (merged into `main`):** `backend/document-intelligence-hardening`, `docs/docuready-2.0-kickoff-baseline`, `docs/post-g2-merge-governance-accuracy`, `docs/post-merge-pr90-status-reconciliation`, `docs/post-merge-t3.3-governance-reconciliation`, `docs/post-pr72-pr73-final-mainline-reconciliation`, `docs/post-pr87-pr88-status-reconciliation`, `docs/t3.2-acceptance-evidence-wording-followup`, `docs/t3.2-formal-acceptance-reconciliation`, `feat/T4.2-indic-ocr-numerals`, `feat/electron-desktop-foundation`, `feat/loop5-independent-validation-and-demo`, `feat/loop6-release-integrity-and-reproducibility`, `feat/t4-2-indic-ocr-evaluation-corpus`, `fix/T2.4-classification-hardening`, `fix/T2.4-post-merge-hardening`, `fix/T3.3-aadhaar-and-field-present-safety`, `fix/T4.2-indic-candidate-dedup`, `fix/T4.2-indic-extraction-remediation`, `fix/ci-memory-stability-docuready-2`, `fix/ci-verification-stabilisation`, `fix/final-ocr-benchmark-review`, `fix/github-actions-green`, `fix/loop03-memory-test-validity`, `fix/ocr-cache-identity-and-manifest-type`, `fix/ocr-tessdata-and-benchmark-integrity`, `fix/windows-release-qualification-post-pr81`, `integration/nirman-docuready-consolidation`, `sync/repository-consolidation`, `task/T2.4-slot-validation`, `task/T3.1-pack-schema-loader-lint`, `task/T3.2-primitives-generic-demo-port`, `task/T3.2.1-post-merge-safety-equivalence`, `task/T3.3-odisha-subhadra-pack`.
- **1 Category C (superseded):** `fix/windows-exe-startup-and-ci` (superseded by PR #105 on `main`).
- **1 Newly Merged (PR #106):** `feat/backend-intelligence-salvage` (`ed3d262`, merged into `30d2cd5`).

### Deleted Local Branches (10 via `git branch -d`)
`docs/post-merge-t3.3-governance-reconciliation`, `feat/backend-intelligence-salvage`, `fix/T3.3-aadhaar-and-field-present-safety`, `fix/ci-memory-stability-docuready-2`, `fix/ci-verification-stabilisation`, `fix/final-ocr-benchmark-review`, `fix/ocr-cache-identity-and-manifest-type`, `fix/ocr-tessdata-and-benchmark-integrity`, `integration/nirman-docuready-consolidation`, `task/T3.3-odisha-subhadra-pack`.

### Preserved Remote Branches (6) & Local Branches (2)
- **Remote (6):** `main`, `feat/backend-intel-and-a7-lifecycle`, `feat/document-check-modes-and-scheme-catalogue`, `research/puredocbench-indicdlp-refresh`, `task/loop33-ocr-raster-pixel-budget`, `loop-01-osd-performance-analysis`.
- **Local (2):** `main` (`30d2cd5`), `fix/loop03-memory-test-validity` (`9f57bb8`, checked out in preserved sibling worktree `C:\Users\AYUSH\OneDrive\Desktop\DocuReady`).
