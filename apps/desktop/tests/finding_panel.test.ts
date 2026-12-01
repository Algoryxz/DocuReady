import assert from "node:assert/strict";
import { after } from "node:test";
import test from "node:test";
import { readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import type {
  NormalizedEvidenceItem,
  RedactedFinding
} from "../src/shared/types.ts";

const testsDirectory = path.dirname(fileURLToPath(import.meta.url));
const componentDirectory = path.resolve(testsDirectory, "../src/renderer/components");
const componentPath = path.join(componentDirectory, "FindingPanel.tsx");
const compiledComponentPath = path.join(
  componentDirectory,
  `.finding-panel-test-${process.pid}.mjs`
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

const { FindingPanel } = await import(pathToFileURL(compiledComponentPath).href);

const finding: RedactedFinding = {
  rule_id: "RULE-PAGE-01",
  rule_name: "Applicant Name Evidence",
  status: "PASS",
  severity: "INFO",
  penalty: 0,
  field: "APPLICANT_NAME",
  documents_involved: ["application_form.pdf"],
  message: "Applicant name matches across application form.",
  evidence: [],
  remediation: "No action required.",
  statutory_reference: "Rule 1.1",
  reason_code: "MATCH_PASS",
};

function makeEvidence(pageNumber: number | null): NormalizedEvidenceItem {
  return {
    id: `ev-${pageNumber ?? "unlocated"}`,
    ruleId: finding.rule_id,
    ruleName: finding.rule_name,
    ruleStatus: finding.status,
    severity: finding.severity,
    field: finding.field,
    documentType: "APPLICATION_FORM",
    fileName: "application_form.pdf",
    pageNumber,
    boundingBox: [25, 30, 100, 45],
    rawSnippet: "Masked applicant name",
    extractedField: "applicant_name",
    extractionMethod: "NATIVE_VECTOR",
    ocrConfidence: null,
    hasProvenance: true
  };
}

function renderPanel(evidenceItems: NormalizedEvidenceItem[]): string {
  return renderToStaticMarkup(
    React.createElement(FindingPanel, {
      findings: [finding],
      evidenceItems,
      selectedRuleId: null,
      onSelectFinding: () => undefined,
      onInspectEvidence: () => undefined
    })
  );
}

test("FindingPanel omits a missing page reference without removing the evidence inspection action", () => {
  const markup = renderPanel([makeEvidence(null)]);

  assert.match(markup, /application_form\.pdf/);
  assert.doesNotMatch(markup, /\(Page (?:null|undefined)\)/);
  assert.match(markup, /Inspect in Viewer/);
});

test("FindingPanel continues to render valid page references", () => {
  const markup = renderPanel([makeEvidence(4)]);

  assert.match(markup, /application_form\.pdf \(Page 4\)/);
  assert.match(markup, /Inspect in Viewer/);
});

test("FindingPanel presents an honest empty state when no evidence items exist", () => {
  const markup = renderPanel([]);

  assert.match(markup, /0 source reference\(s\)/);
  assert.match(markup, /No visual evidence provenance available/);
  assert.doesNotMatch(markup, /Page 1/);
});
