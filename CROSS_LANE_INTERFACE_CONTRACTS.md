# DocuReady 2.0 — Cross-Lane Interface Contracts

**Rule:** No lane may silently alter a shared interface below. Propose changes here and notify affected lanes via [INTEGRATION_TRACKER.md](INTEGRATION_TRACKER.md).

---

## 1. Shared Files & Ownership Boundaries
- **Electron ↔ Sidecar DTOs (`apps/desktop/src/shared/types.ts`, `sidecar/docuready_sidecar.py`):** Producer: Lane A (`Deeptiman`); Security Reviewer: Lane C (`Project Lead`).
- **Reporting & Redaction (`src/docuready/report/redact.py`, `exporter.py`):** Producer: Lane A; Security/PII Gate: Lane C.
- **Evaluation Harness & Schemas (`eval/`, `src/docuready/rules/engine.py` output):** Producer: Lane A (`AuditPipeline`); Consumer: Lane B (`Akriti`).
- **CI & Packaging (`apps/desktop/forge.config.ts`, `.github/workflows/*.yml`, `scripts/verify_clean_windows_runtime.ps1`):** Shared between Lane A (`A-CI-01`) and Lane C (`C-REL-01`).

## 2. Locked Contract Invariants
1. **NDJSON stdio (`protocol: 1`):** `health`, `audit_packet`, `replace_document`, `shutdown`. No raw PII or host filesystem paths in renderer-facing errors. `audit_packet` and `replace_document` return `{ audit, documents, evidence_graph, duplicates, current_run, audit_history, comparison? }`.
2. **Finding & Evidence Schema:** Canonical `FindingStatus` (`PASS`, `FAIL`, `WARN`, `REVIEW`, `MISSING`, `NOT_APPLICABLE`), `EvidenceState` (`VERIFIED`, `PROVISIONAL`, `UNCERTAIN`), `MatchGrade` (`EXACT`, `COMPATIBLE`, `CONFLICT`, `AMBIGUOUS`, `MISSING`, `INCOMPARABLE`), and `72`-DPI top-left `[x0, y0, x1, y1]` PDF coordinates.
3. **Evaluation Immutability:** Lane A must not modify frozen golden baselines (`GOLDEN_BASELINE.json`) or Lane B benchmark manifests; Lane B must not modify Lane A production code.