# DocuReady Scheme-Source and Rule Governance

**Status:** DRAFT FOR OWNER REVIEW  
**Owner:** Smarak — governance and integration; domain validation review by assigned domain owner

## 1. Purpose

A scheme rule must be traceable to an authoritative source and the version effective for the intended applicant cohort and period. DocuReady may report document-readiness conditions; it must not invent eligibility rules or silently turn an unverified source into a binding rule.

## 2. Evidence record required for every rule

| Field | Requirement |
|---|---|
| `rule_id` | Stable, unique identifier |
| `rule_version` | Immutable version for a specific interpretation |
| `scheme_id` | Canonical pack/scheme identifier |
| `issuing_authority` | Ministry, department, agency or statutory authority |
| `official_source_url` | Exact official URL; avoid search-result URLs |
| `source_title` | Notification, guideline, circular or official portal page title |
| `source_identifier` | Notification number, order number or document reference |
| `clause_page` | Exact clause, section, table, page or portal field relied upon |
| `published_at` | Publication date if stated |
| `effective_from` / `effective_to` | Date interval for which the rule applies |
| `retrieved_at` | Date the team retrieved the source |
| `jurisdiction` | Central/state/district and geographic applicability |
| `cohort` | Applicant categories/classes/course/year to which the rule applies |
| `rule_text` | Short quoted or faithfully transcribed operative text |
| `interpretation` | Structured deterministic logic and documented assumptions |
| `exceptions` | Relaxations, exclusions, transitional rules and edge cases |
| `reviewer` | Named domain reviewer and independent reviewer |
| `approval_state` | One of the states below |
| `next_recheck_at` | Revalidation date or event trigger |
| `conflicts` | Conflicting official sources or unresolved interpretations |

## 3. Approval states

- `OFFICIAL_SOURCE_VERIFIED`: exact source, clause and applicability reviewed.
- `SECONDARY_SOURCE_ONLY`: credible non-authoritative source found; not binding.
- `UNVERIFIED`: source or interpretation not adequately established.
- `EXPIRED`: rule's effective period ended or currentness is unknown.
- `CONFLICTING`: official sources conflict or applicability is unclear.
- `HUMAN_REVIEW_REQUIRED`: automatic deterministic handling is unsafe.

Only `OFFICIAL_SOURCE_VERIFIED` rules may be presented as verified. Other states must remain advisory and fail closed.

## 4. Source hierarchy

1. Official Gazette / legislation / rules / notification from the competent authority.
2. Official ministry/state department scheme guidelines and circulars.
3. Official government portal pages and current official FAQs, with date/context recorded.
4. Official institutional instructions only where the authority delegates that operational detail.
5. Secondary legal commentary/news/blogs only for discovery; never sole authority for a binding rule.

An official page may still be obsolete or scoped to a different academic year. Verify effective dates and amendments, not just domain ownership.

## 5. Change-control

Every change to a threshold, required document, age limit, validity period, category relaxation, marks rule or deadline creates a new rule version. The prior version remains in history with its effective period. A source update triggers review; it does not automatically alter production logic. A second reviewer must verify high-impact rules. Record unresolved interpretation questions and avoid turning them into hidden assumptions.

## 6. Existing repository caveat

The current `docs/04-VALIDATION/SCHEME_RULE_VERIFICATION.md` is dated 13 November 2026 and lists several scheme rules as VERIFIED. Treat that report as historical evidence until each operative rule has the full provenance fields above and has been rechecked against the source effective for the current cycle. Accordingly, `odisha_post_matric` is tagged `HUMAN_REVIEW_REQUIRED` and `general_scholarship` is tagged `SECONDARY_SOURCE_ONLY` in the governed desktop catalogue until 2026-27 Gazette/clause sign-off is recorded.
