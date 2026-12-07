# A7 Live Electron Windows Acceptance Report

**Repository:** `Algoryxz/DocuReady`  
**Branch / HEAD:** `main` (`2e57496409b915037b62f2f030849a84526c5a99`, PR #108 merged)  
**Target Release Candidate:** Post-merge Windows CI artifact `docuready-windows-qualification-105` (`800 MB`, run [47188378399](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399), containing `DocuReady-0.1.0-Setup.exe` and `DocuReady-win32-x64-0.1.0.zip`). *(Note: previously inspected local `apps/desktop/out/DocuReady-win32-x64/DocuReady.exe`, SHA-256 `44DBAA7AFC0C3E20D8DBEDA742AFDCB89C38F3072B51FD759FC519AA3640D662`, was built from pre-policy commit `865e03c` and must NOT be represented as the current post-merge release candidate.)*  
**Evidence Directory:** `docs/release-evidence/A7/`  
**Evidence Validator:** `python scripts/verify_a7_evidence.py`  
**Overall A7 Live GUI Verdict:** **`OWNER_WAIVED_FOR_INITIAL_RELEASE`** *(Status: `NOT_RUN` — interactive Windows desktop session unavailable to the agent; explicitly waived by the project owner from blocking the initial release. This waiver is NOT a test pass; zero screenshots or exported reports exist, and this runbook is preserved for future acceptance.)*

---

## 1. Environment & Blocker Summary

- **Packaged Sidecar Qualification (Automated):** `tests/test_loop09_release_integrity.py` and `tests/test_loop10_demo_reliability.py` passed (`3/3`), and the full Python suite passed (`1113 passed, 0 failed, 0 skipped`) with `TESSDATA_PREFIX=%TEMP%\docuready-tessdata`.
- **Interactive Desktop Blocker:** Launching `DocuReady.exe` (`>10s` cold start) from the agent's `run_command` tool backgrounds the process into a non-interactive task runner where `Main window did not appear within 30s/60s` (`task-1608.log`, `task-1614.log`, `task-1631.log`, `task-1638.log`, `task-1645.log`). Zero screenshots and zero exported files exist on disk. Per acceptance rules, unit/IPC tests and non-interactive runs do not count as live A7 GUI acceptance.

---

## 2. A7 Live Acceptance Checklist

| Step | Acceptance Action | Status | Evidence File | Observed Behavior / Blocker |
|---|---|---|---|---|
| **1** | Launch `DocuReady.exe`, confirm visible window, inspect System Diagnostics (`appVersion`, `isPackaged`, `sidecarType`, `pythonVersion`, `pdfBackend`, `ocrAvailable`, `ocrLanguages`) | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/01_launch.png` | Binary built and stayed alive (`EXITED=False` at 20s), but interactive `BrowserWindow` is inaccessible from the agent runner. |
| **2** | Upload synthetic PDFs via `+ Add Documents`, run `Validate Slots`, run `Run Pre-Flight Audit` | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/02_initial_audit.png` | Blocked by Step 1. |
| **3** | In Document Replacement panel: select active target, choose synthetic replacement via `Choose Replacement File...`, uncheck `Re-audit immediately after replacement`, click `Confirm Replacement`; verify identity, filename, `v2 (ACTIVE)` / `SUPERSEDED` history, and stale audit banner | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/03_replaced_stale.png` | Blocked by Step 1. *(Code inspection in `apps/desktop/src/renderer/main.tsx:472-488` and `DocumentReplacementPanel.tsx:103-180` shows `documents` is updated to `replacementCandidate` and `desktopDocIdByBackendDocId` maps `newBackendDocId`.)* |
| **4** | Run `Re-Run Audit`; verify stale banner clears only after completion, active replacement is audited, and provenance matches | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/04_reaudit_updated.png` | Blocked by Step 1. |
| **5** | Export `JSON` and `Markdown` to `docs/release-evidence/A7/exports/`; verify non-empty, valid structure, latest version, and synthetic PII redaction | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/exports/report_a7.json`, `report_a7.md` | Blocked by Step 1 (`exports/` is empty). |
| **6** | Click `Cancel Audit` while an audit is actively running; verify cancellation feedback, state, and cleanup | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/05_active_cancel.png` | Blocked by Step 1. |
| **7** | Click `Reset / Clear Session`; verify return to `NO APPLICATION`, empty document list, and no exportable stale report | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/06_reset_session.png` | Blocked by Step 1. |
| **8** | Clean shutdown and restart: close `DocuReady.exe`, confirm no orphaned `docuready_sidecar.exe` process remains in Task Manager, and relaunch `DocuReady.exe` to a clean `NO APPLICATION` state | **NOT RUN — MANUAL WINDOWS SESSION REQUIRED** | `docs/release-evidence/A7/07_restart_clean.png` | Blocked by Step 1. |

---

## 3. Exact Manual Execution Procedure (For Interactive Windows Desktop Session)

Run the following steps in a **logged-in interactive Windows desktop session** using **synthetic PDFs only** (never real applicant data):

1. **Prepare synthetic PDFs** (e.g., `aadhaar_v1.pdf`, `income_cert_v1.pdf`, `income_cert_v2.pdf`, and a multi-page complex synthetic PDF for cancellation) with fictional details (e.g., `Aarav Test Sharma`, `9999 8888 7777`).
2. **Launch & Inspect (Step 1):**
   - Download and extract/install the post-merge Windows CI release candidate (`docuready-windows-qualification-105` from run [47188378399](https://github.com/Algoryxz/DocuReady/actions/runs/47188378399)), or build from current `main` (`2e57496`), and launch `DocuReady.exe`. Do **not** use the pre-policy `865e03c` local executable.
   - Confirm the `DocuReady — Document Readiness Linter` window renders.
   - Open Diagnostics / check the sidebar footer (`Python Engine Online · v0.1.0 · Python 3.14.7 · pymupdf`) and save screenshot `docs/release-evidence/A7/01_launch.png`.
3. **Upload & Initial Audit (Step 2):**
   - Click `+ Add Documents`, select `aadhaar_v1.pdf` and `income_cert_v1.pdf`.
   - Click `Validate Slots`, verify both documents appear in `Audit Documents` and slot statuses update.
   - Click `Run Pre-Flight Audit`, verify readiness score and findings appear; save screenshot `docs/release-evidence/A7/02_initial_audit.png`.
4. **Document Replacement (Step 3):**
   - In `Document Replacement & Re-audit`, select `income_cert_v1.pdf` in `1. ACTIVE DOCUMENT TO REPLACE`.
   - Click `Choose Replacement File...` and select `income_cert_v2.pdf`.
   - Uncheck `Re-audit immediately after replacement` and click `Confirm Replacement`.
   - Verify `income_cert_v2.pdf` is `v2 (ACTIVE)`, `income_cert_v1.pdf` is `SUPERSEDED` in version history, and `STALE AUDIT — RE-AUDIT REQUIRED` banner is shown. Save screenshot `docs/release-evidence/A7/03_replaced_stale.png`.
   - Also check whether `Audit Documents` (left navigation) displays `income_cert_v2.pdf` vs `income_cert_v1.pdf`.
5. **Re-Audit (Step 4):**
   - Click `Re-Run Audit`.
   - Verify the stale banner clears only after completion and findings reflect `income_cert_v2.pdf`. Save screenshot `docs/release-evidence/A7/04_reaudit_updated.png`.
6. **Export & Redaction Check (Step 5):**
   - Under `EXPORT REPORT`, click `JSON` and save to `docs/release-evidence/A7/exports/report_a7.json`.
   - Click `Markdown` and save to `docs/release-evidence/A7/exports/report_a7.md`.
   - Verify both files are non-empty, valid JSON/Markdown, reflect `v2`, and redact synthetic PII (no `Aarav Test Sharma` or `9999 8888 7777` values).
7. **Active Cancellation (Step 6):**
   - Upload a multi-page synthetic PDF, click `Run Pre-Flight Audit` (or `Re-Run Audit`), and click `Cancel Audit` **while the audit is actively running**.
   - Verify visible cancellation feedback, clean session state, and save screenshot `docs/release-evidence/A7/05_active_cancel.png`.
8. **Reset & Cleanup (Step 7):**
   - Click `Reset / Clear Session`.
   - Verify stage returns to `NO APPLICATION`, document list is empty (`0`), and no report remains exportable. Save screenshot `docs/release-evidence/A7/06_reset_session.png`.
9. **Clean Shutdown & Restart (Step 8):**
   - Close `DocuReady.exe`, verify no orphaned `docuready_sidecar.exe` process remains running, and relaunch `DocuReady.exe` to confirm a clean initial state (`NO APPLICATION`, 0 documents). Save screenshot `docs/release-evidence/A7/07_restart_clean.png`.

**Pass/Fail Criteria:** All 8 steps must pass with all 7 screenshots and both exported reports (`report_a7.json`, `report_a7.md`) saved under `docs/release-evidence/A7/`, zero raw synthetic PII in exports, zero orphaned sidecar processes on exit, and `python scripts/verify_a7_evidence.py` exiting `0`.
