# DocuReady — 04:10–06:00 IST Master Sprint Closeout Report

**Date:** 29 November 2026 (IST)  
**Canonical repository:** `Algoryxz/DocuReady`  
**Canonical `main` baseline:** `8a4caac54e258c2bbf7170759da154cbcad4e174` (untouched)  
**Feature branch:** `feat/backend-intel-and-a7-lifecycle`  
**Packaged candidate source SHA:** `0a69d75a2a6e10e9cd087e032f9d2f6d677bb2e1`  
**Draft PR:** https://github.com/Algoryxz/DocuReady/pull/103

---

## 1. External Backups & Protected Artifacts
- **External Phase Zero backup directory:** `C:\Users\smara\.gemini\antigravity\brain\6fc6dd2e-a014-450b-8442-0c348cc50b5a\scratch\backup-phase0\` (`SPRINT_LOCAL_BASELINE.md`, `git_status.txt`, `git_meta.txt`, `staged.diff`, `unstaged.diff`, `untracked.txt`, `protected_hashes.txt`).
- **Protected artifacts verified untouched:** `main`, `upstream/main` (`8a4caac54e258c2bbf7170759da154cbcad4e174`), `GOLDEN_BASELINE.json`, `eval/` manifests, `EvidenceProvenance.page_number`, and `RATION_CARD` semantics.

## 2. Coherent Commits on `feat/backend-intel-and-a7-lifecycle`
1. `c88dbbc` — `feat(ingest,normalize): preserve Indic scripts, numerals, crores, and ISO date disambiguation`
2. `26bcefa` — `feat(evidence,rules): implement B1-B7 cross-doc intelligence, ephemeral duplicate detection, evidence graph, and A7 lifecycle`
3. `1924663` — `feat(sidecar,desktop): wire replace_document A7 lifecycle, B4/B6/B7 DTOs, and raster bbox fix`
4. `0a69d75` — `docs(security,governance,product): add Lane B privacy, fingerprinting, licensing, human-review, and acceptance docs`

## 3. Test & Verification Results (Executed on Local Candidate)
- **Python Full Suite (`python -m pytest -q --tb=short`):** **929 passed**, 0 failed (`236.98s`), including `tests/test_backend_intelligence_b1_b7.py` (B1–B7, ephemeral HMAC non-linkability, PII canaries, `clear_session`).
- **Desktop Typecheck (`npm run lint:types` in `apps/desktop`):** **Passed** (0 errors).
- **Desktop Test Suite (`npm test` in `apps/desktop`):** **31 passed**, 0 failed (`16.03s`).
- **GitHub Actions CI on feature SHA `0a69d75a2a6e10e9cd087e032f9d2f6d677bb2e1`:** **NOT RUN** (PR #103 is Draft; baseline `main` runs #333 and #66 qualify `8a4caac54e258c2bbf7170759da154cbcad4e174` only, not this feature branch).

## 4. Packaged Windows Candidate (Internal Qualification Only — Not Legally Cleared)
Built from exact source SHA `0a69d75a2a6e10e9cd087e032f9d2f6d677bb2e1` using `pyinstaller sidecar/docuready_sidecar.spec --noconfirm --distpath sidecar/dist` and `npm run make` in `apps/desktop`:

- `sidecar/dist/docuready_sidecar/docuready_sidecar.exe` (`28,499,172` bytes)  
  SHA-256: `9666d78ba59c904a80a5c58f3d5c9645dd0b32c63e6be8836fea3146c915ec70`
- `apps/desktop/out/DocuReady-win32-x64/DocuReady.exe` (`250,056,704` bytes)  
  SHA-256: `94eb4b880ba3303d35900d4f8a2dc1ff1e07deb645acc0caebd35304e95bb3b7`
- `apps/desktop/out/make/squirrel.windows/x64/DocuReady-0.1.0-Setup.exe` (`553,748,992` bytes)  
  SHA-256: `d90737f1f3f64ed6e9dcd47dc4411656e795f1f62c2b9dc73e787f234f31507c`
- `apps/desktop/out/make/squirrel.windows/x64/DocuReady-0.1.0-full.nupkg` (`554,980,475` bytes)  
  SHA-256: `b9bff9be843599d734d074ebce27588b5de006751e32dc372058880977dbc5be`
- `apps/desktop/out/make/zip/win32/x64/DocuReady-win32-x64-0.1.0.zip` (`568,878,877` bytes)  
  SHA-256: `e35fd0a77ee97ce2cc7653bf2871b68cb6d1716582c3936881d791b83066c312`
- Checksum manifest saved to `apps/desktop/out/make/SHA256SUMS.txt`.

## 5. Security, Privacy & Licensing Status
- **B4 HMAC & Retention:** Per-audit `os.urandom(32)` key; token prefixes removed from `DuplicateMatch.basis`; `AuditHistoryStore` redacts filenames/reasons and clears on `clear_session`; `SECURITY.md` reconciled with `PRIVACY_NETWORK_AUDIT.md`.
- **Licensing (`C-LIC-01`):** **OPEN** — `pymupdf==2.1` (`AGPLv3`) distribution clearance remains unresolved; `DEPENDENCY_INVENTORY.md` reconciled to `2.1`; `PdfiumPageBackend.get_words()` remains unimplemented. Binary release is for internal qualification only.
- **Smarak Decisions Required:** Formal sign-off on `docs/security/DOCUREADY_FINGERPRINTING_AND_RETENTION_POLICY.md`, `docs/security/DOCUREADY_DATA_FLOW_AND_PRIVACY_ARCHITECTURE.md`, and legal/counsel review of `docs/security/DEPENDENCY_AND_DISTRIBUTION_LICENSE_REVIEW.md`.

## 6. Remaining Open Items & Next Owners
1. **Clean-Machine Windows Qualification & Independent Review (`Akriti`, `Susmita`):** Run install/launch/OCR/B1–B7/A7/export/uninstall on the same-SHA `DocuReady-0.1.0-Setup.exe` / `.zip` candidate above.
2. **CI Verification on Feature SHA (`Deeptiman`):** Trigger GitHub Actions `CI Tests` and `Windows desktop release qualification` on `feat/backend-intel-and-a7-lifecycle` (when ready to move PR #103 out of Draft).
3. **Legal Distribution Clearance (`Smarak`):** Obtain counsel review or Artifex commercial licence or complete permissive PDF backend before public binary distribution.
4. **Release Status:** `INTERNAL QUALIFICATION CANDIDATE PACKAGED — NOT READY FOR MERGE / NOT LEGALLY CLEARED FOR PUBLIC DISTRIBUTION`.
