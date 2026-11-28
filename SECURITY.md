# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.0.x   | :white_check_mark: |
| < 1.0   | :x:                |

---

## Reporting a Vulnerability

The DocuReady team takes security, privacy, and personal data protection very seriously.

If you discover a security vulnerability (such as a remote code execution via PDF rendering, memory disclosure, denial of service, or improper handling of applicant data), please do **NOT** open a public issue.

Instead, please report it privately:
- **Email**: smarakpadhi58@gmail.com
- **Subject**: `[SECURITY VULNERABILITY] DocuReady - <Brief Summary>`

Please include in your report:
1. Description of the vulnerability.
2. Steps to reproduce or proof-of-concept.
3. Potential impact and attack scenario.
4. Suggested remediation if available.

We will acknowledge receipt within 48 hours and work with you to coordinate a responsible disclosure and patch.

---

## Privacy Architecture & Network Observation

DocuReady is designed as a local-first desktop application. Its document parsing, OCR and validation workflow is intended to run on the user's device rather than upload applicant documents to a cloud processing service. The repository contains privacy controls and tests, and the recorded network audit (`PRIVACY_NETWORK_AUDIT.md`) observed no connections in the processes visible to its sampling procedure during the captured test window (`NO_CONNECTIONS_OBSERVED_IN_RECORDED_SAMPLES`). That evidence is not a proof of zero network egress on every machine or across every process path. Do not interpret this statement as a certification or a guarantee of network isolation. Contributed code must maintain the offline-first, no-egress design intent.
