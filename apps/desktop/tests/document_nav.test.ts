import assert from "node:assert/strict";
import { after } from "node:test";
import test from "node:test";
import { readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import type { DocumentDescriptor, SlotStatusSummary } from "../src/shared/types.ts";

const testsDirectory = path.dirname(fileURLToPath(import.meta.url));
const componentDirectory = path.resolve(testsDirectory, "../src/renderer/components");
const componentPath = path.join(componentDirectory, "DocumentNav.tsx");
const compiledComponentPath = path.join(
  componentDirectory,
  `.document-nav-test-${process.pid}.mjs`
);

const componentSource = await readFile(componentPath, "utf8");
const transpiled = ts.transpileModule(componentSource, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
    jsx: ts.JsxEmit.ReactJSX,
    esModuleInterop: true
  },
  reportDiagnostics: true
});
const transpileErrors = (transpiled.diagnostics ?? []).filter(
  (diagnostic) => diagnostic.category === ts.DiagnosticCategory.Error
);
assert.deepStrictEqual(transpileErrors, []);
await writeFile(compiledComponentPath, transpiled.outputText, "utf8");
after(async () => {
  await rm(compiledComponentPath, { force: true });
});

const { DocumentNav } = await import(pathToFileURL(compiledComponentPath).href);

test("DocumentNav renders empty state when no documents are staged", () => {
  const markup = renderToStaticMarkup(
    React.createElement(DocumentNav, {
      documents: [],
      activeDocumentId: null,
      onSelectDocument: () => {}
    })
  );

  assert.match(markup, /No documents staged in current session\./);
  assert.match(markup, /class="badge count-badge">0</);
  assert.doesNotMatch(markup, /slot-checklist-section/);
});

test("DocumentNav renders active document metadata, disabled auditing state, and nonzero finding counts", () => {
  const docs: DocumentDescriptor[] = [
    {
      id: "doc-1",
      name: "application_form.pdf",
      size: 1536,
      mimeType: "application/pdf",
      fileType: "pdf"
    },
    {
      id: "doc-2",
      name: "passbook_scan_front.png",
      size: 2097152,
      mimeType: "image/png",
      fileType: "png"
    }
  ];

  const normalMarkup = renderToStaticMarkup(
    React.createElement(DocumentNav, {
      documents: docs,
      activeDocumentId: "doc-1",
      onSelectDocument: () => {},
      findingCountsByDocument: {
        "application_form.pdf": { pass: 2, fail: 1, warn: 0 },
        "passbook_scan_front.png": { pass: 0, fail: 0, warn: 3 }
      },
      isAuditing: false
    })
  );

  assert.match(normalMarkup, /application_form\.pdf/);
  assert.match(normalMarkup, />PDF</);
  assert.match(normalMarkup, />1\.5 KB</);
  assert.match(normalMarkup, /passbook_scan_front\.png/);
  assert.match(normalMarkup, /🖼️/);
  assert.match(normalMarkup, />PNG</);
  assert.match(normalMarkup, />2\.00 MB</);
  assert.match(normalMarkup, /class="document-card active"[^>]*aria-current="true"/);

  // Only nonzero indicators render
  assert.match(normalMarkup, /1 FAIL/);
  assert.match(normalMarkup, /2 PASS/);
  assert.match(normalMarkup, /3 WARN/);
  assert.doesNotMatch(normalMarkup, /0 FAIL/);
  assert.doesNotMatch(normalMarkup, /0 WARN/);
  assert.doesNotMatch(normalMarkup, /0 PASS/);

  const auditingMarkup = renderToStaticMarkup(
    React.createElement(DocumentNav, {
      documents: docs,
      activeDocumentId: "doc-1",
      onSelectDocument: () => {},
      isAuditing: true
    })
  );
  const disabledMatches = auditingMarkup.match(/disabled=""/g) ?? [];
  assert.strictEqual(disabledMatches.length, 2);
});

test("DocumentNav renders all 7 canonical slot states, optional ration_card, and safety boundaries", () => {
  const slots: SlotStatusSummary[] = [
    {
      slot_id: "aadhaar_card",
      display_name: "Aadhaar Card",
      scheme_id: "odisha.subhadra",
      required: true,
      state: "VALID",
      satisfied: true,
      assigned_document: "aadhaar.pdf",
      detected_type: "AADHAAR",
      duplicate_documents: [],
      reason_code: null,
      reason: "Required document verified.",
      needs_review: false,
      action_required: false
    },
    {
      slot_id: "ration_card",
      display_name: "Ration Card",
      scheme_id: "odisha.subhadra",
      required: false,
      state: "OPTIONAL_ABSENT",
      satisfied: true,
      assigned_document: null,
      detected_type: null,
      duplicate_documents: [],
      reason_code: null,
      reason: "Optional document not uploaded.",
      needs_review: false,
      action_required: false
    },
    {
      slot_id: "income_certificate",
      display_name: "Income Certificate",
      scheme_id: "odisha.subhadra",
      required: true,
      state: "MISSING",
      satisfied: false,
      assigned_document: null,
      detected_type: null,
      duplicate_documents: [],
      reason_code: "DOC_ABSENT",
      reason: "Required income certificate missing.",
      needs_review: false,
      action_required: true
    },
    {
      slot_id: "bank_passbook",
      display_name: "Bank Passbook",
      scheme_id: "odisha.subhadra",
      required: true,
      state: "MISMATCHED",
      satisfied: false,
      assigned_document: "wrong_doc.pdf",
      detected_type: "CASTE_CERT",
      duplicate_documents: [],
      reason_code: "WRONG_DOCUMENT_TYPE",
      reason: "Uploaded document classified as CASTE_CERT.",
      needs_review: true,
      action_required: true
    },
    {
      slot_id: "residence_certificate",
      display_name: "Residence Certificate",
      scheme_id: "odisha.subhadra",
      required: true,
      state: "UNCERTAIN",
      satisfied: false,
      assigned_document: "blurry_res.pdf",
      detected_type: null,
      duplicate_documents: [],
      reason_code: "EVIDENCE_UNCERTAIN",
      reason: "Low classification confidence requires review.",
      needs_review: true,
      action_required: false
    },
    {
      slot_id: "marksheet",
      display_name: "Marksheet",
      scheme_id: "odisha.subhadra",
      required: true,
      state: "DUPLICATE",
      satisfied: false,
      assigned_document: "marksheet_1.pdf",
      detected_type: "MARKSHEET",
      duplicate_documents: ["marksheet_1.pdf", "marksheet_2.pdf"],
      reason_code: "DUPLICATE",
      reason: "Multiple documents uploaded for marksheet slot.",
      needs_review: true,
      action_required: true
    },
    {
      slot_id: "extra_doc",
      display_name: "Extra Document",
      scheme_id: "odisha.subhadra",
      required: false,
      state: "UNSUPPORTED",
      satisfied: false,
      assigned_document: "misc.pdf",
      detected_type: null,
      duplicate_documents: [],
      reason_code: "UNSUPPORTED",
      reason: "Document type unsupported by scheme.",
      needs_review: true,
      action_required: false
    }
  ];

  const markup = renderToStaticMarkup(
    React.createElement(DocumentNav, {
      documents: [],
      activeDocumentId: null,
      onSelectDocument: () => {},
      slotStatuses: slots
    })
  );

  // All 7 canonical states and CSS classes present
  for (const state of [
    "VALID",
    "OPTIONAL_ABSENT",
    "MISSING",
    "MISMATCHED",
    "UNCERTAIN",
    "DUPLICATE",
    "UNSUPPORTED"
  ]) {
    assert.ok(markup.includes(`slot-state-${state.toLowerCase()}`), `Missing CSS class for ${state}`);
    assert.ok(markup.includes(`>${state}<`), `Missing state text for ${state}`);
  }

  // Required/Optional and ration_card optionality
  assert.match(markup, /Ration Card<\/span><span class="badge badge-optional">Optional<\/span>/);
  assert.match(markup, /Aadhaar Card<\/span><span class="badge badge-required">Required<\/span>/);
  assert.match(markup, /aadhaar\.pdf/);
  assert.match(markup, /Required income certificate missing\./);

  // Safety: non-valid states never get slot-state-valid
  for (const nonValid of ["uncertain", "duplicate", "mismatched", "unsupported", "missing"]) {
    const itemMatch = markup.match(new RegExp(`<li class="slot-item slot-state-${nonValid}">[\\s\\S]*?</li>`));
    assert.ok(itemMatch, `Expected list item for ${nonValid}`);
    assert.doesNotMatch(itemMatch[0], /slot-state-valid|>VALID<|>PASS</);
  }
});
