# Post-Hackathon Research Baseline Audit

**Date:** 2026-11-30
**Research Branch:** `research/puredocbench-indicdlp-refresh`
**Base Commit (`upstream/main`):** `8a4caac54e258c2bbf7170759da154cbcad4e174` (`Merge pull request #102 from Algoryxz/fix/loop03-memory-test-validity`)
**Protected Loop 10 Sealed Release:** `bdc403a601f88008c43c0630f5e8c71ce22c9977`

---

## 1. Repository & Remote Reconciliation

| Item | Observed Value |
|---|---|
| Upstream Remote (`upstream`) | `https://github.com/Algoryxz/DocuReady.git` |
| `upstream/main` HEAD | `8a4caac54e258c2bbf7170759da154cbcad4e174` |
| `nirman` Remote (`nirman`) | `https://github.com/Smarak-padhi/Nirman_6.0.git` |
| `origin` Remote (`origin`) | `https://github.com/Smarak-padhi/DocuReady.git` (remote not found on fetch) |
| Previous Local Branch | `Smarak` (`4287f06`, 426 behind / 10 ahead of `upstream/main`) |
| New Working Branch | `research/puredocbench-indicdlp-refresh` (branched from `upstream/main` @ `8a4caac54e258c2bbf7170759da154cbcad4e174`) |
| Workspace Tracked Diff | Clean (no tracked file modifications; untracked hackathon/loop44-47 scratch artifacts preserved in working tree) |

---

## 2. Historical Ancestry & Loop Integration Verification

1. **Loop 10 Sealed Release (`bdc403a601f88008c43c0630f5e8c71ce22c9977`):** Verified as an ancestor of `upstream/main` (`git merge-base --is-ancestor` exit code `0`). No tags, binaries, or history were modified.
2. **Loop 14 Baseline (`ba3e3065a34a01717357fdbd0d499068c95c2bef`):** Verified as an ancestor of `upstream/main` (`git merge-base --is-ancestor` exit code `0`).
3. **Loop 15 (`loop-15-region-aware-multilingual-ocr`):** Exists locally; `git rev-list --left-right --count loop-15-region-aware-multilingual-ocr...upstream/main` is `0\t93` (fully merged into `upstream/main`).
4. **Loop 16–47 Research:** Local branches `loop-16-adaptive-ocr-strategy` through `loop-47-independent-mixed-script-generalization` (`23a3e09`) exist locally. `loop-47-independent-mixed-script-generalization` is `60\t0` relative to `upstream/main` (0 ahead, 60 behind), confirming all Loop 15–47 engineering work is already integrated into `upstream/main`.
5. **Post-Loop-47 Mainline Commits:** `upstream/main` includes PR #99 (`docs/docuready-2.0-kickoff-baseline`), PR #100 (`fix/ci-memory-stability-docuready-2`), PR #101 (`feat/t4-2-indic-ocr-evaluation-corpus`), and PR #102 (`fix/loop03-memory-test-validity`).

---

## 3. Dataset Pre-Check

- Prior references to `puredocbench`, `indicdlp`, `dlp-sample`, or `odia-ocr-benchmark` were searched via `git grep`: none of these datasets are acquired in the repository. (Only `LOOP_11` / `LOOP_12` catalog/provenance docs and scripts matched.)
- All new dataset acquisition and experiments will live under `research/ocr_research_refresh/`, separate from Loop 15/16 manifests.

---

## 4. Isolation & Protection Guarantees

- Active work is isolated on `research/puredocbench-indicdlp-refresh`.
- No force-pushes, no merges into `main`, and no modifications to `bdc403a601f88008c43c0630f5e8c71ce22c9977` or its release artifacts.
