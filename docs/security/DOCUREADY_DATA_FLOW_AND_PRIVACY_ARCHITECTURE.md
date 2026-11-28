# DocuReady Data-Flow and Privacy Architecture

**Status:** DRAFT FOR OWNER REVIEW  
**Owner:** Smarak  
**Applies to:** B1–B7/A7 candidate and subsequent desktop releases

## 1. Product privacy boundary

DocuReady is designed as a local-first applicant-side document-readiness tool. It is not a government portal, eligibility decision, sanctioning authority, legal adviser, authenticity verifier, or approval guarantee. The default processing design should not require uploading applicant documents to a cloud processing service.

Do not claim zero network egress, DPDP compliance/certification, guaranteed secure deletion, or absence of all telemetry unless separate evidence proves the precise claim. The existing privacy audit records no connections observed in the processes visible to its sampling implementation during a bounded test window; that is not proof of system-wide zero egress.

## 2. Lifecycle and trust boundaries

```text
User-selected documents
  -> Desktop intake / signature / size validation
  -> App-owned temporary packet workspace
  -> Sidecar request over stdio
  -> PDF/image parsing and OCR subprocess
  -> Raw extracted values
  -> Normalized values + confidence/uncertainty
  -> B1 comparisons / B4 duplicate signals / B5 temporal checks
  -> B6 evidence graph and findings
  -> B7 audit-run history / replacement / re-audit
  -> Redaction boundary
  -> JSON/Markdown export or UI-only display
  -> Packet clear / app exit / workspace cleanup
```

Trust boundaries: renderer ↔ preload/IPC; desktop main process ↔ sidecar; sidecar ↔ OCR process; app process ↔ OS filesystem; app output ↔ user-selected export destination. Every boundary must be checked for PII, path disclosure, injection, oversized input, stale IDs and unintended persistence.

## 3. Data classification and target handling

| Data class | Examples | Risk | Default allowed lifetime | Required controls |
|---|---|---|---|---|
| Original applicant files | PDF, JPG, PNG, scans | Restricted personal data | Only while packet is active | App-owned workspace, restrictive ACLs, no logs, clear-session/exit cleanup, no cloud upload |
| Raw OCR / extracted values | Names, DOB, Aadhaar, account, IFSC, income, caste | Restricted | In-memory for active packet; temporary files only where required | No log/export by default; redact at every output boundary; clear on packet removal |
| Normalized fields | Dates, amounts, identifiers | Restricted | Same as source values | Keep distinct from raw values; record normalization method and uncertainty; never overwrite raw source |
| Confidence / uncertainty | OCR confidence, calibrated score, uncertainty reason | Internal; may become sensitive when linked to a person | Active packet / audit history lifetime | Preserve source and calibration provenance; avoid false precision |
| Findings / evidence snippets | Mismatch, source text, filenames, page coordinates | Restricted if values or identity can be inferred | Active packet; redacted history only if required | Default-redact free text, snippets and filenames; expose provenance without unnecessary raw content |
| Evidence graph | Applicant/document/field/claim/evidence/finding nodes and edges | Restricted derived data | Active packet only unless approved otherwise | Prefer opaque IDs and references; no raw PII as graph labels or logs; redact properties before export |
| Duplicate fingerprints | HMAC token, visual dHash, page token | Pseudonymous sensitive data | Active packet only | Per-packet key; no persistence/export; no cross-packet matching without separate approval |
| Audit history | Run metadata, findings, replacement events | Restricted derived data | Current application session only by default | No raw documents; minimize or redact values; clear on session end; never write to a persistent citizen history store |
| Logs / diagnostics | Rule IDs, timings, error codes | Internal | Operationally bounded | No PII, raw OCR, fingerprint keys/tokens, host paths or document names; sanitized exception handling |
| Exports | JSON / Markdown result | External copy under user control | User-selected destination | Redacted by default; explicit warning; no unredacted export unless separately designed and approved |
| Scheme source metadata | Public notifications, rules, clauses, source URLs | Public/reference data | Versioned with scheme pack | Source provenance, retrieval/effective dates, version, review and expiry metadata |

These are target policies, not proof of current implementation. Confirm each with source inspection and tests.

## 4. Required engineering invariants

1. Raw OCR, raw extracted values, normalized values, confidence, uncertainty, provenance, graph references and redacted display values must remain separate fields/concepts.
2. No raw PII, full document path, HMAC key, fingerprint token or unredacted evidence snippet may enter ordinary logs, crash diagnostics or telemetry.
3. Export must use a schema-aware allow-list. Field-name heuristics and regex masking are supplementary, not the only control.
4. All new B3/B6/B7 structures must be covered: `status_reason`, confidence metadata, graph nodes/edges, audit run records, replacement events, comparison results and superseded history.
5. IPC errors must not return raw exception text, document content or host filesystem paths.
6. The UI must distinguish raw vs normalized values and show uncertainty without silently upgrading a REVIEW state to PASS.
7. `session:clear`, packet removal and application exit must clear in-memory packet state and invoke app-owned temporary workspace cleanup. A cleanup failure must be observable and must not be reported as successful deletion.
8. File deletion is not a guarantee of forensic erasure on SSDs, journaled filesystems, snapshots or backups.

## 5. Verification matrix

| Test | Required result |
|---|---|
| Synthetic PII canaries in names, DOB, Aadhaar, bank, IFSC, income, caste and phone | No canary appears in logs, exceptions, exports or graph labels unless explicitly masked |
| New audit-history fields | No raw documents or raw OCR snippets persist beyond the active packet/session policy |
| Replace-document re-audit | Targeted replacement only; old run superseded; other packet documents unchanged |
| Clear session | Packet references, audit history and duplicate tokens become unavailable; workspace cleanup outcome recorded |
| Restart after app close | No prior applicant session or duplicate tokens are recoverable through application features |
| Export round-trip | JSON/Markdown contain only allowed redacted fields and preserve the applicant-side advisory disclaimer |
| Sidecar failure | Sanitized error code only; no raw document content or machine-specific path leakage |
| Windows permission test | Verify actual ACL on created workspace and cleanup behaviour on the supported Windows configuration |
| Network test | Monitor complete process tree and relevant egress paths; describe observation limits accurately |

## 6. Open decisions

- Exact retention boundary for audit history: per packet vs entire application session.
- Whether audit-history findings may contain redacted field values or only opaque references and rule metadata.
- Whether exports include any graph summary; if yes, the exact allow-listed fields.
- Whether any fingerprinting beyond one active packet is necessary. Default: no.
- Whether a future opt-in diagnostic bundle may include logs; default: never include applicant data.
