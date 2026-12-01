import assert from "node:assert/strict";
import { after } from "node:test";
import test from "node:test";
import { readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import type { ApplicantSessionState, DocumentDescriptor } from "../src/shared/types.ts";

const testsDirectory = path.dirname(fileURLToPath(import.meta.url));
const componentDirectory = path.resolve(testsDirectory, "../src/renderer/components");
const componentPath = path.join(componentDirectory, "DocumentReplacementPanel.tsx");
const compiledComponentPath = path.join(
  componentDirectory,
  `.document-replacement-test-${process.pid}.mjs`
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

const { DocumentReplacementPanel } = await import(pathToFileURL(compiledComponentPath).href);

function makeSession(overrides: Partial<ApplicantSessionState> = {}): ApplicantSessionState {
  return {
    app_id: "app-1234567890ab",
    scheme_id: "generic.demo",
    as_of: "2026-11-16",
    stage: "RESULTS_AVAILABLE",
    scheme_metadata: {
      scheme_id: "generic.demo",
      version: "1.0.0",
      status: "draft",
      display_name: "Generic Demo",
      as_of_required: false,
      slots: []
    },
    staged_documents: ["marksheet_v2.pdf"],
    documents: [
      {
        doc_id: "doc-old",
        file_name: "marksheet.pdf",
        stored_name: "marksheet.pdf",
        slot_id: "marksheet",
        version: 1,
        state: "SUPERSEDED",
        sha256: "aaa",
        size_bytes: 100,
        staged_at: "2026-11-29T00:00:00Z",
        superseded_at: "2026-11-29T00:01:00Z",
        replaced_by_doc_id: "doc-new",
        archived_path: ".superseded/doc-old_marksheet.pdf"
      },
      {
        doc_id: "doc-new",
        file_name: "marksheet_v2.pdf",
        stored_name: "marksheet_v2.pdf",
        slot_id: "marksheet",
        assigned_slot_id: "marksheet",
        version: 2,
        state: "ACTIVE",
        sha256: "bbb",
        size_bytes: 120,
        staged_at: "2026-11-29T00:01:00Z",
        replaces_doc_id: "doc-old"
      }
    ],
    replacement_history: [
      {
        event_id: "rep-1",
        slot_id: "marksheet",
        replaced_doc_id: "doc-old",
        replacement_doc_id: "doc-new",
        replaced_file_name: "marksheet.pdf",
        replacement_file_name: "marksheet_v2.pdf",
        timestamp: "2026-11-29T00:01:00Z",
        reaudited: true
      }
    ],
    slot_statuses: [],
    audit_result: null,
    audit_stale: false,
    ...overrides
  };
}

const candidate: DocumentDescriptor = {
  id: "doc-cand",
  name: "marksheet_v3.pdf",
  size: 2048,
  mimeType: "application/pdf",
  fileType: "pdf"
};

test("DocumentReplacementPanel renders active target selector, review summary, SUPERSEDED history, and excludes SUPERSEDED from target options", () => {
  const markup = renderToStaticMarkup(
    React.createElement(DocumentReplacementPanel, {
      session: makeSession(),
      selectedTargetDocId: "doc-new",
      onSelectTargetDocId: () => {},
      candidateFile: candidate,
      onChooseReplacementFile: () => {},
      reaudit: true,
      onToggleReaudit: () => {},
      onConfirmReplacement: () => {},
      isReplacing: false,
      isAuditing: false,
      replacementStatus: "succeeded",
      statusMessage: "Replaced 'marksheet.pdf' and completed re-audit."
    })
  );

  // Target selector only contains ACTIVE doc-new, not SUPERSEDED doc-old
  const selectMatch = markup.match(/<select[^>]*id="replace-target-select"[^>]*>([\s\S]*?)<\/select>/);
  assert.ok(selectMatch);
  assert.match(selectMatch[1], /doc-new/);
  assert.doesNotMatch(selectMatch[1], /doc-old/);

  // Review box, success status, versions, and history render
  assert.match(markup, /Review Selection:/);
  assert.match(markup, /marksheet_v3\.pdf/);
  assert.match(markup, /Replaced &#x27;marksheet\.pdf&#x27; and completed re-audit\./);
  assert.match(markup, /1 Active, 1 Superseded/);
  assert.match(markup, /SUPERSEDED/);
  assert.match(markup, /ACTIVE/);
  assert.match(markup, /Replacement History \(1\)/);
  assert.match(markup, /does not establish authenticity, eligibility, legal correctness, or government approval/);
});

test("DocumentReplacementPanel visibly flags audit_stale and preserves history on failed re-audit", () => {
  const markup = renderToStaticMarkup(
    React.createElement(DocumentReplacementPanel, {
      session: makeSession({ audit_stale: true, audit_result: null }),
      selectedTargetDocId: "doc-new",
      onSelectTargetDocId: () => {},
      candidateFile: null,
      onChooseReplacementFile: () => {},
      reaudit: true,
      onToggleReaudit: () => {},
      onConfirmReplacement: () => {},
      isReplacing: false,
      isAuditing: false,
      replacementStatus: "failed",
      statusMessage: "Re-audit failed: simulated error"
    })
  );

  assert.match(markup, /STALE AUDIT — RE-AUDIT REQUIRED/);
  assert.match(markup, /Stale Results Cleared:/);
  assert.match(markup, /role="alert"[^>]*>Re-audit failed: simulated error/);
  assert.match(markup, /Replacement History \(1\)/);
});

test("DocumentReplacementPanel disables controls while replacing and handles expired/null session", () => {
  const busyMarkup = renderToStaticMarkup(
    React.createElement(DocumentReplacementPanel, {
      session: makeSession(),
      selectedTargetDocId: "doc-new",
      onSelectTargetDocId: () => {},
      candidateFile: candidate,
      onChooseReplacementFile: () => {},
      reaudit: true,
      onToggleReaudit: () => {},
      onConfirmReplacement: () => {},
      isReplacing: true,
      isAuditing: false,
      replacementStatus: "running"
    })
  );
  assert.match(busyMarkup, /Replacing\.\.\./);
  assert.match(busyMarkup, /disabled=""/);

  const expiredMarkup = renderToStaticMarkup(
    React.createElement(DocumentReplacementPanel, {
      session: null,
      selectedTargetDocId: "",
      onSelectTargetDocId: () => {},
      candidateFile: null,
      onChooseReplacementFile: () => {},
      reaudit: true,
      onToggleReaudit: () => {},
      onConfirmReplacement: () => {},
      isReplacing: false,
      isAuditing: false,
      replacementStatus: "idle"
    })
  );
  assert.match(expiredMarkup, /No active application session \(expired or uninitialized\)/);
});
