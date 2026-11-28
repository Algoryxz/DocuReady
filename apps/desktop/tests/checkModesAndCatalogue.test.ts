import test from "node:test";
import assert from "node:assert/strict";
import {
  SUPPORTED_SCHEMES,
  getSchemeById,
  isSchemeVerifiedForBindingChecks
} from "../src/renderer/utils/schemeRequirements.ts";
import {
  DOCUMENT_GROUPS,
  DOCUMENT_TYPE_CATALOGUE,
  getDocumentGroupById,
  getDocumentTypeById,
  suggestDocumentTypeForFilename
} from "../src/renderer/utils/checkCatalogues.ts";
import { runClientPreflight } from "../src/renderer/utils/preflightValidator.ts";
import type { DocumentDescriptor } from "../src/shared/types.ts";

function makeDoc(id: string, name: string, size = 4096): DocumentDescriptor {
  return {
    id,
    name,
    size,
    mimeType: "application/pdf",
    fileType: "pdf"
  };
}

test("getSchemeById fails closed for unknown scheme IDs without falling back", () => {
  assert.equal(getSchemeById("unknown_scheme_123"), null);
  assert.equal(getSchemeById(""), null);
  const odisha = getSchemeById("odisha_post_matric");
  assert.ok(odisha);
  assert.equal(odisha.id, "odisha_post_matric");
});

test("welfare scheme catalogue enforces SchemeSourceRecord governance and approval states", () => {
  for (const s of SUPPORTED_SCHEMES) {
    assert.ok(s.sourceRecord.rule_id);
    assert.ok(s.sourceRecord.issuing_authority);
    assert.ok(s.sourceRecord.official_source_url);
    assert.ok(s.sourceRecord.next_recheck_at);
    // None of the catalogue entries are falsely marked OFFICIAL_SOURCE_VERIFIED without Gazette clause sign-off
    assert.equal(isSchemeVerifiedForBindingChecks(s), false);
  }
});

test("single_document preflight validates one document without unrelated missing slots", () => {
  const docs = [makeDoc("doc-1", "income_cert.pdf")];
  const report = runClientPreflight(docs, null, {
    checkMode: "single_document",
    documentType: "INCOME_CERT"
  });
  assert.equal(report.isReadyForAudit, true);
  assert.equal(report.missingMandatorySlots.length, 0);
  assert.equal(report.issues.some((i) => i.id.startsWith("missing-slot-")), false);
});

test("single_document preflight rejects multiple files and unsupported capability surfaces info notice", () => {
  const docs = [makeDoc("doc-1", "doc1.pdf"), makeDoc("doc-2", "doc2.pdf")];
  const multi = runClientPreflight(docs, null, {
    checkMode: "single_document",
    documentType: "INCOME_CERT"
  });
  assert.equal(multi.isReadyForAudit, false);
  assert.ok(multi.issues.some((i) => i.id === "single-doc-multiple-files"));

  const unsup = runClientPreflight([makeDoc("doc-3", "misc.pdf")], null, {
    checkMode: "single_document",
    documentType: "OTHER_UNCLASSIFIED"
  });
  assert.equal(unsup.isReadyForAudit, true);
  assert.ok(unsup.issues.some((i) => i.id === "single-doc-unsupported"));
});

test("grouped_documents preflight does not invent mandatory scheme requirements", () => {
  const docs = [makeDoc("doc-1", "aadhaar.pdf"), makeDoc("doc-2", "bank_passbook.pdf")];
  const report = runClientPreflight(docs, null, { checkMode: "grouped_documents" });
  assert.equal(report.isReadyForAudit, true);
  assert.equal(report.missingMandatorySlots.length, 0);
  assert.ok(DOCUMENT_GROUPS.length >= 8);
  assert.ok(getDocumentGroupById("identity_address"));
});

test("welfare_scheme preflight fails closed when scheme is null", () => {
  const docs = [makeDoc("doc-1", "income_cert.pdf")];
  const report = runClientPreflight(docs, null, { checkMode: "welfare_scheme" });
  assert.equal(report.isReadyForAudit, false);
  assert.ok(report.issues.some((i) => i.id === "unknown-scheme"));
});

test("document type catalogue distinguishes full_rules, basic_ocr_only, and unsupported", () => {
  assert.equal(getDocumentTypeById("INCOME_CERT")?.validationCapability, "full_rules");
  assert.equal(getDocumentTypeById("PAN_CARD")?.validationCapability, "basic_ocr_only");
  assert.equal(getDocumentTypeById("OTHER_UNCLASSIFIED")?.validationCapability, "unsupported");
  assert.equal(suggestDocumentTypeForFilename("my_income_2025.pdf")?.id, "INCOME_CERT");
  assert.ok(DOCUMENT_TYPE_CATALOGUE.length >= 14);
});
