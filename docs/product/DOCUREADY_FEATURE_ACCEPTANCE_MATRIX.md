# DocuReady B1–B7/A7 Feature Acceptance Matrix

**Status:** DRAFT — OWNER-REPORTED IMPLEMENTATION, NOT INDEPENDENTLY VERIFIED  
**Engineering owner:** Deeptiman  
**Security & integration owner:** Smarak

## 1. Status vocabulary

Use these statuses independently; one does not imply another:

- `IMPLEMENTED`: code exists in the reviewed source branch.
- `LOCALLY TESTED`: exact tests were run on the exact local HEAD and outputs retained.
- `CI VERIFIED`: required remote CI completed successfully on the exact candidate SHA.
- `PACKAGED`: sidecar/installer/portable outputs were rebuilt from that exact SHA.
- `WINDOWS QUALIFIED`: install, launch, feature walkthrough and uninstall passed on a clean Windows environment.
- `INDEPENDENTLY REVIEWED`: reviewers tested the exact same candidate SHA/artifacts independently.
- `ACCEPTED`: named owner signed off against all criteria and blockers.

A reported local implementation or green test suite does not automatically imply any later state.

## 2. Feature matrix

| Feature | Core acceptance criteria | Negative/edge cases | Current evidence state |
|---|---|---|---|
| **B1 Cross-document intelligence** | Exact/compatible/conflict/ambiguous/missing/incomparable states are distinct; field comparison trace records source values, rule/tolerance and provenance; fail-closed resolver used consistently | Missing DOB, unreadable DOB, incomparable fields, partial values, tolerance boundary, transliteration/format variants | Owner reports implemented and included in 928-test local suite; exact source SHA and CI not verified |
| **B2 Deterministic normalization** | Devanagari/Odia digit conversion is deterministic; field-specific normalizers preserve raw values; amount/date/IFSC/identifier normalization is explicit | Mixed scripts, punctuation, decimals, negative/zero values, `CR`/`K` suffix, USD/EUR/GBP rejection, ISO date ambiguity | Owner reports implemented and locally tested; exact candidate not remote |
| **B3 Completeness and quality** | Status and reason are separate; OCR mean and calibrated confidence have clear definitions; uncertainty reasons are explicit; no invented confidence | Empty/partial documents, zero OCR coverage, mixed page quality, unreadable source, missing confidence | Owner reports fields and sidecar exposure implemented; confirm DTO, redaction and UI semantics on candidate |
| **B4 Duplicate file/page detection** | File/page levels are separately identified; HMAC key scope is documented; visual rotations supported; shared templates distinguished from duplicate scans; findings are advisory REVIEW | Identical copy, re-encoded image, rotated scan, crop/deskew, blank forms, shared template, false-positive near-match, cross-packet linkability | Owner reports implemented and locally tested; HMAC privacy and code not independently inspected |
| **B5 Temporal/arithmetic validation** | Injected/reference time used; future date guards explicit; calendar anniversary logic is correct; numeric tolerance is rule-specific | Leap-day DOB, month-end, timezone/clock boundary, future certificate, negative/fractional income, exact threshold | Owner reports implemented and locally tested; candidate CI pending |
| **B6 Evidence relationship graph** | Node/edge types are constrained; every claim/finding link preserves provenance; serialization is deterministic; graph does not imply truth/authenticity | Missing document/page, contradictory evidence, duplicate cycle, orphan nodes, stale evidence after replacement, PII in graph export | Owner reports backend/sidecar/desktop integration; inspect and test on candidate |
| **B7/A7 Audit history and re-audit** | Runs immutable; replacements target only requested document/slot; child run points to prior run; ACTIVE/SUPERSEDED state explicit; compare output is deterministic; history retention is session-scoped by policy | Two replacements, failed replacement, cancelled audit, cross-packet ID, stale evidence, session clear, app restart, export and log leakage | `IMPLEMENTED`, `LOCALLY TESTED` (PR #103); `CI VERIFIED` / `WINDOWS QUALIFIED` pending |
| **Three-Mode Intake & Governed Catalogue** | Distinct `single_document`, `grouped_documents`, and `welfare_scheme` modes; searchable doc/scheme catalogues; `getSchemeById` fails closed on unknown ID; `SchemeSourceRecord` provenance | Single doc skips unrelated slots; generic group invents no mandatory slots; unverified schemes remain advisory | `IMPLEMENTED`, `LOCALLY TESTED` on `feat/document-check-modes-and-scheme-catalogue`; `CI VERIFIED` pending |
| **One-File Windows Distribution** | Per-user Squirrel `DocuReady-0.1.0-Setup.exe` + Start Menu/Desktop shortcuts + separate Portable ZIP; bundled sidecar & OCR tessdata | Upgrade/uninstall lifecycle; no silent admin escalation; PyMuPDF AGPLv3 gate `C-LIC-01` remains OPEN | `IMPLEMENTED` in `forge.config.ts`; `WINDOWS QUALIFIED` & `C-LIC-01` OPEN |

## 3. Cross-cutting acceptance criteria

1. No baseline or frozen evaluation manifest changes without explicit approval.
2. Raw OCR, normalized values, confidence, uncertainty and source provenance remain separate.
3. Any ambiguity or incomparable data routes to review rather than pass/fail inference.
4. All new sidecar DTO fields are versioned/contract-tested and documented before renderer use.
5. IPC validates sender, packet/document IDs and permitted path ownership.
6. Redacted exports and logs include synthetic PII canary tests for all new graph/history structures.
7. Human-review annotations do not mutate engine findings.
8. Duplicate detection does not produce fraud/authenticity language.
9. No public production OCR accuracy claim derives solely from synthetic test fixtures.
10. Same source SHA must produce the sidecar, Windows installer, portable ZIP and reviewer package; every artifact is SHA-256 hashed.

## 4. Required evidence packet

For each B1–B7/A7 item, preserve exact source file paths, relevant diff/commit, tests and output, known limitations, and reviewer. For the candidate as a whole, preserve branch, source SHA, Python version, Node/Electron versions, OS build, dependency lock/SBOM, sidecar build command, installer/ZIP names and hashes, CI run IDs, clean-machine evidence and reviewer sign-offs.

## 5. Current programme gate

The public remote feature branch was not found at the time of this draft. Therefore, the current remote status for all seven features is `NOT INDEPENDENTLY VERIFIED`; the engineering owner's local test results remain `OWNER-REPORTED`. Do not mark CI, packaging, Windows qualification, independent review, or acceptance complete until evidence from the exact published SHA exists.
