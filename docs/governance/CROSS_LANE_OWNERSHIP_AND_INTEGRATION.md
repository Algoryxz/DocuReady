# DocuReady Cross-Lane Ownership and Integration Contract

**Status:** DRAFT FOR SPRINT OWNER CONFIRMATION  
**Effective scope:** Current B1–B7/A7 sprint

## 1. Sprint ownership

| Owner | Accountability | Work scope |
|---|---|---|
| **Deeptiman — Engineering Owner (Lane A)** | Engineering implementation and technical integration | B1 cross-document intelligence; B2 normalization; B3 completeness/quality; B4 duplicate detection; B5 temporal/arithmetic checks; B6 evidence graph backend/desktop integration; B7/A7 audit history and re-audit |
| **Smarak — Security & Integration Owner (Lane B)** | Security/privacy architecture and cross-team/product acceptance | Retention, fingerprinting, PII, security claims, licensing investigation, product requirements/acceptance, scheme-source governance, human-review safeguards, cross-lane integration and security acceptance |
| **Akriti — Independent technical/product validation** | Independent test and quality review | Reproduce B1–B7 scenarios, adversarial cases, failure/uncertainty behaviour, OCR/Indic interactions, duplicate and lifecycle correctness; report findings independently |
| **Susmita — Independent UX/domain/evidence validation** | Independent applicant workflow and UX/domain review | Applicant journey, raw-vs-normalized evidence, confidence/uncertainty, evidence viewer and provenance, duplicate warnings, graph summary, replacement/re-audit, active/superseded history and accessibility |

These are the sprint-specific assignments supplied by the current owner. They supersede older ownership tables for this sprint but do not retroactively change historical records.

## 2. Shared contract boundaries

Changes to the following areas require prior coordination and an updated contract/test before implementation is merged:

- `apps/desktop/src/shared/types.ts`
- sidecar JSON-RPC request/response schemas
- `src/docuready/domain/models.py`
- provenance/page/bounding-box contracts
- audit-history and replacement DTOs
- redaction/export schemas
- scheme rule schema and source metadata

Do not change `EvidenceProvenance.page_number` or RATION_CARD semantics without written joint approval from Susmita, Akriti and Smarak.

## 3. Review independence

Akriti and Susmita must receive the same candidate source SHA and the same binaries/hash manifest. Their first review reports should be independent; do not share one reviewer's findings with the other before their initial reports are submitted. Reviewers must not edit source, baseline fixtures, manifests or expected outcomes during validation.

## 4. Integration order

1. Engineering owner publishes the exact candidate feature branch and PR.
2. Required automated CI completes on that exact SHA.
3. Sidecar, installer and portable ZIP are built from that exact SHA.
4. Hash manifest and build provenance are generated.
5. Smarak reviews privacy, fingerprinting, retention, licence and product acceptance gates.
6. Akriti and Susmita independently validate the same artifacts.
7. Findings are reconciled into one issue list with owner and severity.
8. Only an explicit acceptance/merge decision may close the programme gate.

## 5. No-go conditions

- Unpublished or ambiguous source SHA.
- Source SHA does not match build provenance.
- Installer and portable ZIP hashes absent or inconsistent.
- PII/fingerprint leakage in logs, exports, graph or audit history.
- Zero-network or legal clearance claim unsupported.
- Automatic fraud/authenticity/rejection behaviour.
- Golden baseline or protected artifact altered without approval.
- Reviewers tested different binaries or source versions.
