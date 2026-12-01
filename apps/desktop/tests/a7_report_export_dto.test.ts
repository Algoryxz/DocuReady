import assert from "node:assert/strict";
import existsSync from "node:fs";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import {
  assertRedactedAuditResult,
  isRedactedAuditResult,
  type RedactedAuditResult
} from "../src/shared/types.ts";
import { SidecarManager } from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../../..");

let nextSaveDialogResult: { canceled: boolean; filePath?: string } = { canceled: true };

const electronLoaderSource = `
export async function load(url, context, nextLoad) {
  if (url.endsWith("/node_modules/electron/index.js")) {
    return {
      format: "module",
      shortCircuit: true,
      source: \`
        export const ipcMain = globalThis.__docureadyTestIpcMain;
        export const ipcRenderer = globalThis.__docureadyTestIpcRenderer;
        export const contextBridge = globalThis.__docureadyTestContextBridge;
        export const BrowserWindow = { getFocusedWindow: () => null, getAllWindows: () => [] };
        export const dialog = { showSaveDialog: (...args) => globalThis.__docureadyTestSaveDialog(...args) };
        export const IpcMainInvokeEvent = undefined;
        export const IpcRendererEvent = undefined;
      \`
    };
  }
  return nextLoad(url, context);
}
`;

register(`data:text/javascript,${encodeURIComponent(electronLoaderSource)}`);

const ipcHandlers = new Map<string, (event: unknown, ...args: unknown[]) => Promise<unknown>>();

(globalThis as Record<string, unknown>).__docureadyTestIpcMain = {
  handle: (channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) => {
    ipcHandlers.set(channel, handler);
  }
};
(globalThis as Record<string, unknown>).__docureadyTestIpcRenderer = {
  invoke: async () => {},
  on: () => {},
  removeListener: () => {}
};
(globalThis as Record<string, unknown>).__docureadyTestContextBridge = {
  exposeInMainWorld: () => {}
};
(globalThis as Record<string, unknown>).__docureadyTestSaveDialog = async () => nextSaveDialogResult;

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");

function makeValidRedactedResult(): RedactedAuditResult {
  return {
    packet_id: "pkt-12345678",
    scheme_name: "odisha.subhadra",
    readiness_score: 75,
    overall_status: "NEEDS_CHECKS",
    readiness: "NEEDS_CHECKS",
    as_of: "2026-11-29",
    demo_snapshot_disclaimer: {
      title: "DEMO SNAPSHOT — FY 2024–25 REFERENCE MATERIALS",
      body: "Historical demonstration only."
    },
    slot_statuses: [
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
        reason: "Valid",
        needs_review: false,
        action_required: false
      }
    ],
    findings: [
      {
        rule_id: "RULE-01",
        rule_name: "Sample Check",
        status: "REVIEW",
        severity: "REVIEW",
        penalty: 10,
        field: "NAME",
        documents_involved: ["AADHAAR"],
        message: "Masked '[REDACTED]'",
        remediation: "Confirm with applicant.",
        statutory_reference: "Scheme Guidelines Section 2.1",
        reason_code: "CANNOT_CONFIRM",
        evidence: [
          {
            document_type: "AADHAAR",
            file_name: "aadhaar.pdf",
            page_number: 1,
            bounding_box: [10, 20, 30, 40],
            raw_snippet: "[REDACTED EVIDENCE SNIPPET]",
            extracted_field: "NAME",
            extraction_method: "NATIVE_VECTOR",
            ocr_confidence: 0.99,
            ocr_lang: "eng"
          }
        ]
      }
    ],
    summary_counts: {
      FAIL: 0,
      WARN: 0,
      REVIEW: 1,
      PASS: 0,
      MISSING: 0,
      NOT_APPLICABLE: 0
    }
  };
}

test("DTO runtime guard validates legitimate canonical, non-canonical, demo, slot, and empty-evidence payloads", () => {
  // 1. Minimal valid canonical result (no timestamp, no execution_time_ms)
  const canonical: RedactedAuditResult = {
    packet_id: "pkt-canon-1",
    scheme_name: "generic.demo",
    readiness_score: 100,
    overall_status: "NO_ISSUES_FOUND",
    readiness: "NO_ISSUES_FOUND",
    findings: [],
    summary_counts: { FAIL: 0, WARN: 0, REVIEW: 0, PASS: 0, MISSING: 0, NOT_APPLICABLE: 0 }
  };
  assert.strictEqual(isRedactedAuditResult(canonical), true);

  // 2. Non-canonical result with timestamp and execution_time_ms
  const nonCanonical: RedactedAuditResult = {
    ...canonical,
    execution_time_ms: 14.2,
    timestamp: "2026-11-29T05:00:00Z"
  };
  assert.strictEqual(isRedactedAuditResult(nonCanonical), true);

  // 3. Demo snapshot with disclaimer + 4. Valid slot statuses + 5. Empty evidence + 6. Empty raw_snippet
  const withSlotsAndDemo = makeValidRedactedResult();
  assert.strictEqual(isRedactedAuditResult(withSlotsAndDemo), true);
  assert.strictEqual(assertRedactedAuditResult(withSlotsAndDemo), withSlotsAndDemo);
  assert.strictEqual("documents" in withSlotsAndDemo, false);

  const emptyEvidence: RedactedAuditResult = {
    ...canonical,
    overall_status: "NOT_READY",
    readiness: "NOT_READY",
    summary_counts: { FAIL: 1, WARN: 0, REVIEW: 0, PASS: 0, MISSING: 0, NOT_APPLICABLE: 0 },
    findings: [
      {
        rule_id: "RULE-EMPTY-EV",
        rule_name: "Empty Evidence",
        status: "FAIL",
        severity: "FATAL",
        penalty: 35,
        field: "DOC",
        documents_involved: ["AADHAAR"],
        message: "Missing",
        remediation: "Upload",
        statutory_reference: "Sec 1",
        reason_code: "DOC_ABSENT",
        evidence: []
      }
    ]
  };
  assert.strictEqual(isRedactedAuditResult(emptyEvidence), true);

  const emptySnippet = makeValidRedactedResult();
  emptySnippet.findings[0].evidence[0].raw_snippet = "";
  assert.strictEqual(isRedactedAuditResult(emptySnippet), true);
});

test("DTO runtime guard explicitly rejects all 13 invalid/unredacted contract violations", () => {
  // 1. MANUAL_REVIEW as public status
  const r1 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r1.findings as Array<Record<string, unknown>>)[0].status = "MANUAL_REVIEW";
  assert.strictEqual(isRedactedAuditResult(r1), false);

  // 2. MAJOR as finding severity
  const r2 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r2.findings as Array<Record<string, unknown>>)[0].severity = "MAJOR";
  assert.strictEqual(isRedactedAuditResult(r2), false);

  // 3. Arbitrary severity string
  const r3 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r3.findings as Array<Record<string, unknown>>)[0].severity = "HIGH";
  assert.strictEqual(isRedactedAuditResult(r3), false);

  // 4. Missing required readiness
  const r4 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  delete r4.readiness;
  assert.strictEqual(isRedactedAuditResult(r4), false);

  // 5. readiness inconsistent with overall_status
  const r5 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  r5.readiness = "NO_ISSUES_FOUND";
  assert.strictEqual(isRedactedAuditResult(r5), false);

  // 6. Missing or non-numeric summary_counts
  const r6a = makeValidRedactedResult() as unknown as Record<string, unknown>;
  r6a.summary_counts = { REVIEW: 1 };
  assert.strictEqual(isRedactedAuditResult(r6a), false);
  const r6b = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r6b.summary_counts as Record<string, unknown>).FAIL = "0";
  assert.strictEqual(isRedactedAuditResult(r6b), false);

  // 7. Embedded documents property
  const r7 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  r7.documents = [];
  assert.strictEqual(isRedactedAuditResult(r7), false);

  // 8. Malformed evidence objects
  const r8 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  ((r8.findings as Array<Record<string, unknown>>)[0].evidence as Array<Record<string, unknown>>)[0].bounding_box = ["bad"];
  assert.strictEqual(isRedactedAuditResult(r8), false);

  // 9. Non-redacted evidence snippets
  const r9 = makeValidRedactedResult();
  r9.findings[0].evidence[0].raw_snippet = "RAW PII 2345 6789 0123";
  assert.strictEqual(isRedactedAuditResult(r9), false);
  assert.throws(() => assertRedactedAuditResult(r9), /Invalid or unredacted/);

  // 10. Invalid slot status state
  const r10 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r10.slot_statuses as Array<Record<string, unknown>>)[0].state = "BOGUS_SLOT_STATE";
  assert.strictEqual(isRedactedAuditResult(r10), false);

  // 11. Malformed slot status fields (non-boolean required)
  const r11 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r11.slot_statuses as Array<Record<string, unknown>>)[0].required = 1;
  assert.strictEqual(isRedactedAuditResult(r11), false);

  // 12. Invalid nullable property types (assigned_document: 123, page_number: "1")
  const r12a = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r12a.slot_statuses as Array<Record<string, unknown>>)[0].assigned_document = 123;
  assert.strictEqual(isRedactedAuditResult(r12a), false);
  const r12b = makeValidRedactedResult() as unknown as Record<string, unknown>;
  ((r12b.findings as Array<Record<string, unknown>>)[0].evidence as Array<Record<string, unknown>>)[0].page_number = "1";
  assert.strictEqual(isRedactedAuditResult(r12b), false);

  // 13. Invalid MatchGrade values
  const r13 = makeValidRedactedResult() as unknown as Record<string, unknown>;
  (r13.findings as Array<Record<string, unknown>>)[0].match_grade = "SOFT_TOKEN_SUBSET";
  assert.strictEqual(isRedactedAuditResult(r13), false);

  assert.strictEqual(isRedactedAuditResult(null), false);
});

test("SlotStatusSummary strict nullability, duplicate_documents, and SummaryCounts exactness", () => {
  // Nullable slot fields accept explicit null and duplicate_documents accepts []
  const withNulls = makeValidRedactedResult();
  withNulls.slot_statuses = [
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
      reason: "Optional document absent.",
      needs_review: false,
      action_required: false
    }
  ];
  assert.strictEqual(isRedactedAuditResult(withNulls), true);

  // Each nullable slot field rejects omission
  for (const field of ["assigned_document", "detected_type", "reason_code", "duplicate_documents"] as const) {
    const omitted = makeValidRedactedResult() as unknown as Record<string, unknown>;
    const slot = { ...((omitted.slot_statuses as Array<Record<string, unknown>>)[0]) };
    delete slot[field];
    omitted.slot_statuses = [slot];
    assert.strictEqual(isRedactedAuditResult(omitted), false, `Slot omitting ${field} must be rejected`);
  }

  // summary_counts rejects unexpected extra keys
  const extraKey = makeValidRedactedResult() as unknown as Record<string, unknown>;
  extraKey.summary_counts = {
    ...(extraKey.summary_counts as Record<string, unknown>),
    MANUAL_REVIEW: 0
  };
  assert.strictEqual(isRedactedAuditResult(extraKey), false);
});

test("SidecarManager.getWorkflowSession validates non-null audit_result and preserves null audit_result", async () => {
  const manager = new SidecarManager(os.tmpdir(), "nonexistent.py");
  const validAudit = makeValidRedactedResult();

  let mockSession: unknown = {
    app_id: "app-1234567890ab",
    scheme_id: "generic.demo",
    as_of: "2026-11-29",
    stage: "RESULTS_AVAILABLE",
    staged_documents: [],
    slot_statuses: [],
    audit_result: validAudit
  };

  (manager as unknown as { sendRequest: (m: string, p: unknown) => Promise<unknown> }).sendRequest = async () => ({
    protocol: 1,
    id: "test-1",
    ok: true,
    result: { session: mockSession }
  });

  // 1. Valid redacted audit_result passes
  const resValid = (await manager.getWorkflowSession("app-1234567890ab")) as { audit_result: unknown };
  assert.deepStrictEqual(resValid.audit_result, validAudit);

  // 2. Null audit_result preserved
  mockSession = {
    app_id: "app-1234567890ab",
    scheme_id: "generic.demo",
    as_of: "2026-11-29",
    stage: "SCHEME_SELECTED",
    staged_documents: [],
    slot_statuses: [],
    audit_result: null
  };
  const resNull = (await manager.getWorkflowSession("app-1234567890ab")) as { audit_result: unknown };
  assert.strictEqual(resNull.audit_result, null);

  // 3. Unredacted audit_result rejected
  const unredacted = makeValidRedactedResult();
  unredacted.findings[0].evidence[0].raw_snippet = "UNREDACTED SECRET";
  mockSession = {
    app_id: "app-1234567890ab",
    audit_result: unredacted
  };
  await assert.rejects(
    () => manager.getWorkflowSession("app-1234567890ab"),
    /Invalid or unredacted audit result payload/
  );
});

test("Desktop report:export validates format, missing results, cancellation, sender, and exports JSON & Markdown safely", async () => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a7-export-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();

  const sourcePdf = path.join(tmpWs, "income_cert.pdf");
  await fs.writeFile(sourcePdf, Buffer.from("%PDF-1.4\n%test\n%%EOF\n"));
  const doc = await workspace.registerDocument(sourcePdf);
  assert.ok(doc);
  const packet = await workspace.createPacket([doc.id], "generic.demo", "2026-11-29");

  const validResult = makeValidRedactedResult();
  validResult.packet_id = packet.packetId;

  const stubSidecar = {
    on: () => {},
    executeAudit: async () => ({
      jobId: `job-${packet.packetId}`,
      packetId: packet.packetId,
      status: "completed",
      result: validResult
    })
  };

  ipcHandlers.clear();
  const registry = new IpcHandlerRegistry(
    workspace,
    stubSidecar as unknown as ConstructorParameters<typeof IpcHandlerRegistry>[1],
    true,
    "http://localhost:5173"
  );
  registry.registerAll();

  const validEvent = { senderFrame: { url: "http://localhost:5173/" } };
  const evilEvent = { senderFrame: { url: "https://evil.example/phish.html" } };

  try {
    const exportHandler = ipcHandlers.get("report:export")!;
    const startHandler = ipcHandlers.get("audit:start")!;

    // Sender origin rejection
    await assert.rejects(
      () => exportHandler(evilEvent, { packetId: packet.packetId, format: "json" }),
      /Unauthorized IPC origin/i
    );

    // Invalid format rejected
    await assert.rejects(
      () => exportHandler(validEvent, { packetId: packet.packetId, format: "xml" }),
      /Invalid export format/i
    );

    // Missing audit result fails closed
    await assert.rejects(
      () => exportHandler(validEvent, { packetId: "pkt-missing", format: "json" }),
      /No completed audit result/i
    );

    // Populate auditResults via audit:start
    await startHandler(validEvent, packet.packetId);

    // Save dialog cancelled writes nothing
    nextSaveDialogResult = { canceled: true };
    const cancelRes = (await exportHandler(validEvent, {
      packetId: packet.packetId,
      format: "json"
    })) as { ok: boolean; cancelled?: boolean };
    assert.strictEqual(cancelRes.ok, false);
    assert.strictEqual(cancelRes.cancelled, true);

    // JSON export
    const jsonOut = path.join(tmpWs, "out.json");
    nextSaveDialogResult = { canceled: false, filePath: jsonOut };
    const jsonRes = (await exportHandler(validEvent, {
      packetId: packet.packetId,
      format: "json"
    })) as { ok: boolean; filePath?: string };
    assert.strictEqual(jsonRes.ok, true);
    const parsedJson = JSON.parse(await fs.readFile(jsonOut, "utf-8"));
    assert.strictEqual(isRedactedAuditResult(parsedJson), true);

    // Markdown export
    const mdOut = path.join(tmpWs, "out.md");
    nextSaveDialogResult = { canceled: false, filePath: mdOut };
    const mdRes = (await exportHandler(validEvent, {
      packetId: packet.packetId,
      format: "markdown"
    })) as { ok: boolean; filePath?: string };
    assert.strictEqual(mdRes.ok, true);
    const mdText = await fs.readFile(mdOut, "utf-8");
    assert.match(mdText, /applicant-side clerical pre-flight check/i);
    assert.match(mdText, /Confirm with applicant\./);
  } finally {
    await workspace.clearAll();
    await fs.rm(tmpWs, { recursive: true, force: true });
  }
});

test("Cross-layer: Python sidecar audit_packet produces valid RedactedAuditResult without embedded documents summary", async () => {
  const synthClean = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
  if (!existsSync.existsSync(synthClean)) {
    return;
  }

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a7-xlayer-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();

  const venvPython = path.join(path.dirname(repoRoot), "DocuReady", ".venv", "Scripts", "python.exe");
  const prevPython = process.env.PYTHON_EXECUTABLE;
  const prevPythonPath = process.env.PYTHONPATH;
  if (existsSync.existsSync(venvPython)) {
    process.env.PYTHON_EXECUTABLE = venvPython;
  }
  process.env.PYTHONPATH = path.join(repoRoot, "src");

  const sidecarScript = path.join(repoRoot, "sidecar", "docuready_sidecar.py");
  const sidecar = new SidecarManager(tmpWs, sidecarScript);

  try {
    const docIds: string[] = [];
    for (const fileName of (await fs.readdir(synthClean)).sort()) {
      if (fileName.endsWith(".pdf")) {
        const desc = await workspace.registerDocument(path.join(synthClean, fileName));
        if (desc) docIds.push(desc.id);
      }
    }
    const packet = await workspace.createPacket(docIds, "generic.demo", "2026-11-13");
    const stored = workspace.getStoredPacket(packet.packetId);
    assert.ok(stored);

    const status = await sidecar.executeAudit(stored.workspaceDir, packet.packetId, "2026-11-13", "generic.demo");
    assert.strictEqual(status.status, "completed");
    assert.ok(status.result);
    const validated = assertRedactedAuditResult(status.result);
    assert.strictEqual("documents" in validated, false);
    assert.ok(Array.isArray(validated.slot_statuses));
    assert.strictEqual(validated.readiness, validated.overall_status);
  } finally {
    await sidecar.shutdown().catch(() => {});
    await workspace.clearAll();
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
    if (prevPython === undefined) delete process.env.PYTHON_EXECUTABLE;
    else process.env.PYTHON_EXECUTABLE = prevPython;
    if (prevPythonPath === undefined) delete process.env.PYTHONPATH;
    else process.env.PYTHONPATH = prevPythonPath;
  }
});

test("Workflow IPC: app-* supports asOf propagation, audit:cancel, and report:export", async () => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-wf-ipc-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();

  const appId = "app-0123456789ab";
  const validResult = makeValidRedactedResult();
  validResult.packet_id = appId;

  let capturedAsOf: string | undefined;
  let cancelledId: string | undefined;
  const stubSidecar = {
    on: () => {},
    executeWorkflowScheme: async (_id: string, asOf?: string) => {
      capturedAsOf = asOf;
      return {
        app_id: appId,
        scheme_id: "generic.demo",
        state: "RESULTS_AVAILABLE",
        staged_documents: [],
        slot_statuses: validResult.slot_statuses,
        audit_result: validResult,
        audit_stale: false,
        replacement_history: [],
        created_at: "2026-11-30T00:00:00Z",
        updated_at: "2026-11-30T00:00:00Z",
      };
    },
    cancelAudit: async (id: string) => {
      cancelledId = id;
      return true;
    },
  };

  ipcHandlers.clear();
  const registry = new IpcHandlerRegistry(
    workspace,
    stubSidecar as unknown as ConstructorParameters<typeof IpcHandlerRegistry>[1],
    true,
    "http://localhost:5173"
  );
  registry.registerAll();

  const validEvent = { senderFrame: { url: "http://localhost:5173/" } };

  try {
    const execHandler = ipcHandlers.get("workflow:execute")!;
    const cancelHandler = ipcHandlers.get("audit:cancel")!;
    const exportHandler = ipcHandlers.get("report:export")!;

    await execHandler(validEvent, { appId, asOf: "2026-11-13" });
    assert.strictEqual(capturedAsOf, "2026-11-13");

    const jsonOut = path.join(tmpWs, "wf-out.json");
    nextSaveDialogResult = { canceled: false, filePath: jsonOut };
    const expRes = (await exportHandler(validEvent, {
      packetId: appId,
      format: "json",
    })) as { ok: boolean };
    assert.strictEqual(expRes.ok, true);
    const parsed = JSON.parse(await fs.readFile(jsonOut, "utf-8"));
    assert.strictEqual(isRedactedAuditResult(parsed), true);

    // B1: failed replacement re-audit invalidates cached report before export
    const repPdf = path.join(tmpWs, "rep.pdf");
    await fs.writeFile(repPdf, Buffer.from("%PDF-1.4\n%rep\n%%EOF\n"));
    const repDoc = await workspace.registerDocument(repPdf);
    assert.ok(repDoc);
    const replaceHandler = ipcHandlers.get("workflow:replace-document")!;
    const validateHandler = ipcHandlers.get("workflow:validate")!;
    (stubSidecar as Record<string, unknown>).replaceWorkflowDocument = async () => {
      throw new Error("Simulated re-audit failure");
    };
    await assert.rejects(
      () =>
        replaceHandler(validEvent, {
          appId,
          documentId: repDoc.id,
          slotId: "income_certificate",
          reaudit: true,
        }),
      /Simulated re-audit failure/
    );
    await assert.rejects(
      () => exportHandler(validEvent, { packetId: appId, format: "json" }),
      /No completed audit result available to export/
    );

    // B1: date-changing workflow:validate also invalidates cached report
    await execHandler(validEvent, { appId, asOf: "2026-11-13" });
    (stubSidecar as Record<string, unknown>).validateWorkflowDocuments = async () => ({
      app_id: appId,
      scheme_id: "generic.demo",
      state: "VALIDATED",
      staged_documents: [],
      slot_statuses: [],
      audit_result: null,
      audit_stale: true,
      replacement_history: [],
      created_at: "2026-11-30T00:00:00Z",
      updated_at: "2026-11-30T00:00:00Z",
    });
    await validateHandler(validEvent, { appId, asOf: "2026-11-14" });
    await assert.rejects(
      () => exportHandler(validEvent, { packetId: appId, format: "json" }),
      /No completed audit result available to export/
    );

    const cancelOk = await cancelHandler(validEvent, appId);
    assert.strictEqual(cancelOk, true);
    assert.strictEqual(cancelledId, appId);
  } finally {
    await workspace.clearAll();
    await fs.rm(tmpWs, { recursive: true, force: true });
  }
});
