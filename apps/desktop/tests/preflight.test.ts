import assert from "node:assert";
import test from "node:test";
import type { DocumentDescriptor } from "../src/shared/types.ts";
import {
  getSchemeById,
  matchDocumentToSlot,
  SUPPORTED_SCHEMES
} from "../src/renderer/utils/schemeRequirements.ts";
import { runClientPreflight } from "../src/renderer/utils/preflightValidator.ts";

test("matchDocumentToSlot accurately maps standard filename patterns", () => {
  const scheme = getSchemeById("odisha_post_matric");
  assert.strictEqual(scheme.slots.length, 6);

  const incomeSlot = matchDocumentToSlot("income_cert.pdf", scheme);
  assert.ok(incomeSlot);
  assert.strictEqual(incomeSlot.slot, "INCOME_CERT");

  const appFormSlot = matchDocumentToSlot("application_form.pdf", scheme);
  assert.ok(appFormSlot);
  assert.strictEqual(appFormSlot.slot, "APPLICATION_FORM");

  const casteSlot = matchDocumentToSlot("caste_cert.pdf", scheme);
  assert.ok(casteSlot);
  assert.strictEqual(casteSlot.slot, "CASTE_CERT");

  const marksheetSlot = matchDocumentToSlot("academic_marksheet.pdf", scheme);
  assert.ok(marksheetSlot);
  assert.strictEqual(marksheetSlot.slot, "MARKSHEET");

  const bankSlot = matchDocumentToSlot("bank_passbook.pdf", scheme);
  assert.ok(bankSlot);
  assert.strictEqual(bankSlot.slot, "BANK_PASSBOOK");

  const resSlot = matchDocumentToSlot("residence_cert.pdf", scheme);
  assert.ok(resSlot);
  assert.strictEqual(resSlot.slot, "RESIDENCE_CERT");

  const unknown = matchDocumentToSlot("random_notes.pdf", scheme);
  assert.strictEqual(unknown, null);
});

test("runClientPreflight validates a clean 6-document scholarship packet", () => {
  const scheme = getSchemeById("odisha_post_matric");
  const documents: DocumentDescriptor[] = [
    { id: "doc-1", name: "application_form.pdf", size: 5000, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-2", name: "income_cert.pdf", size: 6000, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-3", name: "caste_cert.pdf", size: 7000, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-4", name: "residence_cert.pdf", size: 8000, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-5", name: "marksheet.pdf", size: 9000, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-6", name: "bank_passbook.pdf", size: 10000, mimeType: "application/pdf", fileType: "pdf" }
  ];

  const report = runClientPreflight(documents, scheme);
  assert.strictEqual(report.isReadyForAudit, true);
  assert.strictEqual(report.matchedSlots.length, 6);
  assert.strictEqual(report.missingMandatorySlots.length, 0);
  assert.strictEqual(report.issues.filter((i) => i.type === "error").length, 0);
});

test("runClientPreflight detects empty, oversized, and duplicate files", () => {
  const scheme = getSchemeById("odisha_post_matric");
  const documents: DocumentDescriptor[] = [
    { id: "doc-empty", name: "empty_income.pdf", size: 0, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-oversize", name: "huge_scan.pdf", size: 60 * 1024 * 1024, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-dup1", name: "marksheet.pdf", size: 12345, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-dup2", name: "marksheet.pdf", size: 12345, mimeType: "application/pdf", fileType: "pdf" }
  ];

  const report = runClientPreflight(documents, scheme);
  assert.strictEqual(report.isReadyForAudit, false);

  const errors = report.issues.filter((i) => i.type === "error");
  assert.ok(errors.some((e) => e.title.includes("Empty Document")));
  assert.ok(errors.some((e) => e.title.includes("Exceeds Size")));

  const warnings = report.issues.filter((i) => i.type === "warning");
  assert.ok(warnings.some((w) => w.title.includes("Duplicate")));
});

test("runClientPreflight flags missing mandatory slots when packet is incomplete", () => {
  const scheme = getSchemeById("odisha_post_matric");
  const documents: DocumentDescriptor[] = [
    { id: "doc-1", name: "application_form.pdf", size: 5000, mimeType: "application/pdf", fileType: "pdf" },
    { id: "doc-2", name: "income_cert.pdf", size: 6000, mimeType: "application/pdf", fileType: "pdf" }
  ];

  const report = runClientPreflight(documents, scheme);
  assert.strictEqual(report.isReadyForAudit, true); // Still auditable, but with missing slot warnings
  assert.strictEqual(report.matchedSlots.length, 2);
  assert.strictEqual(report.missingMandatorySlots.length, 4);

  const missingSlotIssues = report.issues.filter((i) => i.id.startsWith("missing-slot-"));
  assert.strictEqual(missingSlotIssues.length, 4);
});
