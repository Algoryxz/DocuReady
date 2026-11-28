# Suspicious-Document Indicators and Human-Review Policy

**Status:** DRAFT FOR PRODUCT/SECURITY APPROVAL  
**Owner:** Smarak  
**Applies to:** B1–B7 findings, duplicate detection, evidence graph, audit comparisons and UI messaging

## 1. Product boundary

DocuReady identifies document-readiness problems and technical inconsistencies in the supplied packet. It does not determine fraud, forgery, authenticity, intent, eligibility, legal compliance or government acceptance.

A technical indicator must never be presented as a conclusion about an applicant's honesty or identity.

## 2. Permitted indicators

| Indicator | What may be stated | Benign alternatives to consider | Required route |
|---|---|---|---|
| Duplicate file/page candidate | Two files/pages have identical or highly similar content under the configured detector | Legitimate resubmission, standard forms, repeated annexures, shared template, scan copy | REVIEW with both evidence references |
| Cross-document field conflict | Extracted values differ beyond a documented tolerance or normalization rule | OCR error, transliteration, old vs new records, clerical typo, partial crop | REVIEW; show both raw/normalized values and provenance |
| Unreadable/low-confidence extraction | Source could not be reliably interpreted | Blur, skew, low DPI, language-pack gap, handwriting, stamp overlay | UNCERTAIN/REVIEW; request clearer evidence, not rejection |
| Metadata anomaly | A file property differs from an expected technical pattern | Scanner software, file conversion, office re-save, PDF optimization | Explain the property only; do not infer forgery |
| Temporal inconsistency | Dates contradict a specified rule or chronology | Data entry error, wrong locale/format, leap-year boundary, certificate reissue | REVIEW with exact dates and rule version |
| Evidence/provenance gap | Required page/value cannot be traced to a source coordinate | Unsupported image geometry, missing page, OCR layout ambiguity | REVIEW; never fabricate a page number or bounding box |

## 3. Prohibited outputs

- “Fraud detected”, “forged”, “fake”, “tampered by applicant”, or equivalent verdicts.
- Automatic rejection, disqualification or ineligibility based solely on an indicator.
- Automatic authenticity or government verification claims.
- Risk scores that imply applicant intent or character.
- Treating repeated/shared templates as proof of duplicate identity or fraud.
- Hiding uncertainty, source conflicts, or missing evidence behind a single confidence number.

## 4. Finding contract

Every review finding should contain:

- Stable rule ID and rule version.
- Neutral title and plain-language explanation.
- Observable signal and method used.
- Exact supporting evidence references and source-page location where known.
- Raw value, normalized value, confidence and uncertainty kept distinct.
- Known detector limitations and benign explanations.
- Expected next human action.
- Whether the outcome is `REVIEW`, `UNCERTAIN`, `WARN`, `MISSING` or another approved non-fraud vocabulary.

The engine must fail closed when evidence cannot be compared reliably. An absent or incomparable value is not an exact match.

## 5. Human review and annotations

A reviewer may acknowledge a finding, add an advisory note, or request a replacement document. An annotation must not mutate the engine's finding status or the audit's readiness state. A new document replacement triggers a new audit run; the old run becomes SUPERSEDED and remains distinguishable from the active run.

UI language should use “possible duplicate”, “field difference”, “could not verify from this scan”, and “please review”. Do not use accusatory language.

## 6. Adversarial tests

- Same public template on two different synthetic applicants does not create a person-level fraud finding.
- A repeated page within one packet surfaces a duplicate candidate with source locations.
- A new/old certificate conflict produces REVIEW and shows rule date/version.
- OCR digit substitution does not silently yield a PASS.
- A blank/unreadable field does not become a zero or empty-string equality.
- Low-confidence OCR does not auto-reject.
- Evidence graph node/edge presence does not imply the linked claim is true.
- Reviewer annotation does not alter engine results.
- Re-audit marks earlier run SUPERSEDED without erasing provenance or creating a false claim that the prior run never existed.
