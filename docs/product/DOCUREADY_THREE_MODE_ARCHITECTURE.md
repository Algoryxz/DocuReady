# DocuReady — Three-Mode Product Architecture

**Branch:** `feat/document-check-modes-and-scheme-catalogue`  
**Owners:** Deeptiman (Engineering), Smarak (Security & Governance)

## 1. Overview
DocuReady exposes three explicit document-checking modes backed by the single shared `AuditPipeline` + B1–B7 engine:

1. **`single_document` (Single Document Check)**
   - Validates one user-selected document independently.
   - Uses a searchable document-type catalogue (`DOCUMENT_TYPE_CATALOGUE`) that distinguishes `full_rules`, `basic_ocr_only`, and `unsupported` capabilities.
   - Skips unrelated mandatory-slot `RULE-DOC-01` checks and cross-document mismatch checks; routes unreadable/uncertain evidence to `REVIEW`.
2. **`grouped_documents` (Grouped Document Check)**
   - Validates a user-selected collection of related documents together (`DOCUMENT_GROUPS`).
   - Runs per-document checks, B1–B7 cross-document intelligence, B4 duplicate detection, and B6 evidence graph generation **without** inventing mandatory government requirements.
3. **`welfare_scheme` (Welfare Scheme Check)**
   - Validates uploaded documents against a governed scheme entry (`SUPPORTED_SCHEMES`) carrying full `SchemeSourceRecord` metadata (`rule_id`, `rule_version`, `issuing_authority`, `official_source_url`, `approval_state`, `next_recheck_at`).
   - Unknown `scheme_id` values fail closed (`null` in renderer, `ValueError` in sidecar) with no silent fallback.
   - Non-`OFFICIAL_SOURCE_VERIFIED` schemes (`UNVERIFIED`, `SECONDARY_SOURCE_ONLY`, `HUMAN_REVIEW_REQUIRED`) remain advisory and do not silently fail-reject applicants on missing slots.

## 2. Product Boundary
DocuReady assists with document preparation and consistency checks. It does not authenticate documents, decide official eligibility, or approve, reject, or submit government applications. Uncertain results require human review.
