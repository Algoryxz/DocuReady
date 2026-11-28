# DocuReady Fingerprinting and Retention Policy

**Status:** DRAFT FOR SMARAK APPROVAL  
**Owner:** Smarak  
**Scope:** B4 duplicate file/page detection; B7 audit lifecycle interactions

## 1. Purpose limitation

Fingerprinting may be used only to detect likely duplicate files/pages within the active applicant packet and to explain a possible duplicate to a human reviewer. It must not be used for cross-applicant tracking, identity resolution, applicant ranking, fraud scoring, or external matching.

A duplicate signal is an evidence-review aid, not a fraud or authenticity verdict.

## 2. Default design proposal

- Use HMAC-SHA-256 with a cryptographically secure random 256-bit key generated for one packet/audit scope.
- Use domain-separated inputs for file-level, page-text and other fingerprint types, for example `docuready:file:v1:<canonical-bytes>` and `docuready:page-text:v1:<canonical-text>`.
- Keep the same key only for comparisons inside that one active packet; generate a different key for every distinct packet.
- Do not use a plain stable SHA-256 digest as a substitute for keyed fingerprints where dictionary or cross-packet correlation is a risk.
- Keep the key and resulting tokens in process memory only. Do not persist them in SQLite, JSON, sidecar caches, audit history, logs, crash dumps, exports or diagnostic bundles.
- On packet clear/session end, drop all references and make tokens inaccessible to subsequent application operations. Do not claim cryptographic memory zeroization from deleting Python references.
- If a requirement needs comparison across sessions, stop and obtain a new written privacy decision before implementation.

This is a proposed baseline. Verify the exact B4 implementation and data flow before approving it.

## 3. Fingerprint classification

Fingerprint tokens are pseudonymous sensitive data. They can reveal that two records match and may therefore expose relationships even when the original document bytes are not stored. Visual perceptual hashes (such as dHash) are also derived identifiers and must not be treated as harmless public metadata.

## 4. Key lifecycle requirements

| Event | Required behaviour |
|---|---|
| Packet creation | Generate a new secure random key; no deterministic seed from user ID, file name, date, machine ID or packet ID |
| File/page ingestion | Compute tokens only for in-scope comparisons; retain only while the packet is active |
| Re-audit/replacement | Define whether the packet retains its same ephemeral key only while the same packet session remains active; do not carry tokens into a new session |
| New packet | Generate a new, unrelated key |
| Clear packet/session | Remove token references, close file handles and invoke normal workspace cleanup |
| Process restart/crash | No key/token restoration from disk; abandoned workspace cleanup must not follow arbitrary user-supplied paths |
| Export/logging | No key or token included; expose only a human-readable duplicate finding and redacted provenance |

## 5. Required negative and adversarial tests

1. Same bytes uploaded twice in one packet produce a duplicate candidate.
2. Byte-different PDFs with identical page image/content follow the documented visual/page logic.
3. Same document in two independently keyed packets does not produce equal HMAC tokens.
4. A token/key search through logs, JSON/Markdown exports, exception messages, evidence graph serialization, audit history and temporary manifests finds none.
5. A packet restart does not restore the previous key or enable cross-session matching.
6. HMAC comparisons do not convert a missing/unreadable page into a positive duplicate match.
7. Shared templates and repeated blank forms can be identified as SHARED_TEMPLATE or REVIEW rather than automatically treated as fraudulent or applicant-level duplicates.
8. Rotation and image-quality variation tests exercise 0/90/180/270 degree handling and explain false-positive/false-negative limits.

## 6. Retention and deletion

Default retention: one active packet session. The token, key, and any duplicate-specific intermediate representation are discarded when the packet is cleared or the application session ends. Audit history may retain only the redacted human-readable finding and non-identifying rule metadata; it must not retain the keyed token or key.

The application may report that it removed files it created. It must not promise forensic erasure from SSD media, filesystem journals, OS snapshots, backups or memory dumps.

## 7. Approval checklist

- [ ] Actual key generation and scope inspected by Smarak.
- [ ] No key/token persistence confirmed through source and tests.
- [ ] Cross-packet non-linkability test passes.
- [ ] Replacement/re-audit lifecycle test passes.
- [ ] Logs, IPC, graph and exports verified.
- [ ] Retention and cleanup semantics documented.
- [ ] Independent reviewer has tested duplicate and shared-template cases.

**Status remains OPEN until all evidence exists and Smarak records approval.**
