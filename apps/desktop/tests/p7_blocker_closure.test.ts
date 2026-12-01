import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { reconcileRefreshSession } from "../src/renderer/workflowHelpers.ts";
import type { ApplicantSessionState, DocumentDescriptor, RedactedAuditResult } from "../src/shared/types.ts";
import { ReplacementOutcomeError, SidecarManager } from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const electronLoaderSource = `
export async function load(url, context, nextLoad) {
  if (url.endsWith("/node_modules/electron/index.js")) {
    return {
      format: "module",
      shortCircuit: true,
      source: \`
        export const ipcMain = globalThis.__docureadyP7IpcMain;
        export const BrowserWindow = { getFocusedWindow: () => null, getAllWindows: () => [] };
        export const dialog = { showSaveDialog: async () => ({ canceled: true }) };
        export const IpcMainInvokeEvent = undefined;
      \`
    };
  }
  return nextLoad(url, context);
}
`;

register(`data:text/javascript,${encodeURIComponent(electronLoaderSource)}`);

const ipcHandlers = new Map<string, (event: unknown, ...args: unknown[]) => Promise<unknown>>();
(globalThis as Record<string, unknown>).__docureadyP7IpcMain = {
  handle(channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) {
    ipcHandlers.set(channel, handler);
  }
};

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");

const trustedEvent = {
  senderFrame: { url: "file:///app/index.html" },
  sender: { getURL: () => "file:///app/index.html" }
};

function makeAudit(packetId: string, asOf: string): RedactedAuditResult {
  return {
    packet_id: packetId,
    scheme_name: "Generic Demo Scheme",
    readiness_score: 100,
    overall_status: "NO_ISSUES_FOUND",
    readiness: "NO_ISSUES_FOUND",
    as_of: asOf,
    findings: [],
    summary_counts: { FAIL: 0, WARN: 0, REVIEW: 0, PASS: 1, MISSING: 0, NOT_APPLICABLE: 0 },
    slot_statuses: []
  };
}

function makeSession(appId: string): ApplicantSessionState {
  return {
    app_id: appId,
    scheme_id: "generic.demo",
    as_of: "2026-11-16",
    stage: "READY_FOR_VALIDATION",
    staged_documents: [],
    documents: [],
    replacement_history: [],
    slot_statuses: [],
    audit_result: null,
    audit_stale: false,
    last_error: null
  };
}

test("P7 §2: workflow:replace-document enforces explicit ownership for all 5 replacement outcomes", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p7-rep-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();

  const makeDoc = async (name: string) => {
    const p = path.join(tmpWs, name);
    await fs.writeFile(p, `%PDF-1.4\n%${name}\n`);
    const d = await ws.registerDocument(p);
    assert.ok(d);
    return d;
  };

  const docRej = await makeDoc("rej.pdf");
  const docSuccess = await makeDoc("ok.pdf");
  const docReauditFail = await makeDoc("reaudit_fail.pdf");
  const docReauditCancel = await makeDoc("reaudit_cancel.pdf");
  const docUnknown = await makeDoc("unknown.pdf");

  const appA = "app-aaaaaaaaaaaa";
  const appB = "app-bbbbbbbbbbbb";

  let mode: "REJECTED_BEFORE_COMMIT" | "COMMITTED_REAUDITED" | "COMMITTED_REAUDIT_FAILED" | "COMMITTED_REAUDIT_CANCELLED" | "OUTCOME_UNKNOWN" = "REJECTED_BEFORE_COMMIT";

  const fakeSidecar = {
    on: () => {},
    replaceWorkflowDocument: async (appId: string) => {
      if (mode === "REJECTED_BEFORE_COMMIT") {
        throw new ReplacementOutcomeError("Rejected before commit", "REJECTED_BEFORE_COMMIT", {
          code: "VALUE_ERROR"
        });
      }
      if (mode === "COMMITTED_REAUDITED") {
        return { ...makeSession(appId), audit_result: makeAudit(appId, "2026-11-16") };
      }
      if (mode === "COMMITTED_REAUDIT_FAILED") {
        throw new ReplacementOutcomeError("Re-audit failed after commit", "COMMITTED_REAUDIT_FAILED", {
          code: "REAUDIT_FAILED"
        });
      }
      if (mode === "COMMITTED_REAUDIT_CANCELLED") {
        throw new ReplacementOutcomeError("Re-audit cancelled after commit", "COMMITTED_REAUDIT_CANCELLED", {
          code: "AUDIT_CANCELLED"
        });
      }
      throw new ReplacementOutcomeError("Timed out after dispatch", "OUTCOME_UNKNOWN");
    }
  } as unknown as SidecarManager;

  ipcHandlers.clear();
  new IpcHandlerRegistry(ws, fakeSidecar, false).registerAll();
  const replaceHandler = ipcHandlers.get("workflow:replace-document")!;

  // 1. REJECTED_BEFORE_COMMIT -> releases reservation so appB can claim
  mode = "REJECTED_BEFORE_COMMIT";
  await assert.rejects(
    replaceHandler(trustedEvent, { appId: appA, documentId: docRej.id, slotId: "income_certificate" }),
    /Rejected before commit/
  );
  const stagedB = await ws.stageWorkflowDocuments(appB, [docRej.id]);
  await stagedB.cleanup();

  // 2. COMMITTED_REAUDITED -> commits ownership to appA (appB rejected)
  mode = "COMMITTED_REAUDITED";
  await replaceHandler(trustedEvent, { appId: appA, documentId: docSuccess.id, slotId: "income_certificate" });
  await assert.rejects(ws.stageWorkflowDocuments(appB, [docSuccess.id]), /owned by another applicant session/i);

  // 3. COMMITTED_REAUDIT_FAILED -> commits ownership to appA (appB rejected)
  mode = "COMMITTED_REAUDIT_FAILED";
  await assert.rejects(
    replaceHandler(trustedEvent, { appId: appA, documentId: docReauditFail.id, slotId: "income_certificate" }),
    /Re-audit failed/
  );
  await assert.rejects(ws.stageWorkflowDocuments(appB, [docReauditFail.id]), /owned by another applicant session/i);

  // 4. COMMITTED_REAUDIT_CANCELLED -> commits ownership to appA (appB rejected)
  mode = "COMMITTED_REAUDIT_CANCELLED";
  await assert.rejects(
    replaceHandler(trustedEvent, { appId: appA, documentId: docReauditCancel.id, slotId: "income_certificate" }),
    /Re-audit cancelled/
  );
  await assert.rejects(ws.stageWorkflowDocuments(appB, [docReauditCancel.id]), /owned by another applicant session/i);

  // 5. OUTCOME_UNKNOWN -> retains safe reservation (appB rejected)
  mode = "OUTCOME_UNKNOWN";
  await assert.rejects(
    replaceHandler(trustedEvent, { appId: appA, documentId: docUnknown.id, slotId: "income_certificate" }),
    /Timed out/
  );
  await assert.rejects(ws.stageWorkflowDocuments(appB, [docUnknown.id]), /owned by another applicant session/i);
});

test("P7 §3 & §5: unexpected child exit rejects two pending requests, clears indexes, and does not count as cancelled", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p7-exit-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const mockSidecarPath = path.join(tmpWs, "mock_crash_sidecar.py");
  await fs.writeFile(
    mockSidecarPath,
    [
      "import json, os, sys",
      "for line in sys.stdin:",
      "    line = line.strip()",
      "    if not line:",
      "        continue",
      "    req = json.loads(line)",
      "    rid = req.get('id')",
      "    method = req.get('method')",
      "    if method in ('audit_packet', 'workflow_execute_scheme'):",
      "        continue",
      "    if method == 'cancel_audit':",
      "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'cancelled': True}}), flush=True)",
      "        os._exit(1)",
      "    if method == 'crash_now':",
      "        os._exit(1)",
      "    if method == 'shutdown':",
      "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'shutdown': True}}), flush=True)",
      "        break"
    ].join("\n"),
    "utf-8"
  );

  const prevPython = process.env.PYTHON_EXECUTABLE;
  const siblingVenvPy = path.resolve(__dirname, "../../../..", "DocuReady/.venv/Scripts/python.exe");
  try {
    await fs.access(siblingVenvPy);
    process.env.PYTHON_EXECUTABLE = siblingVenvPy;
  } catch {
    // default
  }

  let sidecar: SidecarManager | null = null;
  try {
    sidecar = new SidecarManager(tmpWs, mockSidecarPath);
    await sidecar.start();

    // Case A: Two genuinely pending requests when child exits unexpectedly -> both reject, next cancel returns NO_ACTIVE_AUDIT
    const p1 = sidecar.sendRequest("audit_packet", { packet_id: "pkt-111" }, 5000, { cancelTargetId: "pkt-111" });
    const p2 = sidecar.sendRequest("workflow_execute_scheme", { app_id: "app-111111111111" }, 5000, {
      cancelTargetId: "app-111111111111"
    });
    const r1 = p1.then(() => ({ ok: true }), (err) => ({ ok: false, err }));
    const r2 = p2.then(() => ({ ok: true }), (err) => ({ ok: false, err }));

    // Trigger immediate exit
    await sidecar.sendRequest("crash_now", {}, 2000).catch(() => {});
    const [o1, o2] = await Promise.all([r1, r2]);
    assert.strictEqual(o1.ok, false);
    assert.strictEqual(o2.ok, false);

    // No live child and no tracked requests -> NO_ACTIVE_AUDIT (never 'cancelled')
    const afterExitCancel = await sidecar.cancelAudit("pkt-111");
    assert.strictEqual(afterExitCancel.status, "failed");
    assert.strictEqual(afterExitCancel.error?.code, "NO_ACTIVE_AUDIT");

    // Case B: Child acks cancel_audit and exits BEFORE sending terminal reply -> returns SIDECAR_EXITED (failed), NOT cancelled
    await sidecar.start();
    const p3 = sidecar
      .sendRequest("audit_packet", { packet_id: "pkt-222" }, 5000, { cancelTargetId: "pkt-222" })
      .catch((err) => ({ crashed: err }));
    const cancelRes = await sidecar.cancelAudit("pkt-222");
    assert.strictEqual(cancelRes.status, "failed");
    assert.strictEqual(cancelRes.error?.code, "SIDECAR_EXITED");
    await p3;
  } finally {
    await sidecar?.shutdown().catch(() => {});
    if (prevPython === undefined) delete process.env.PYTHON_EXECUTABLE;
    else process.env.PYTHON_EXECUTABLE = prevPython;
  }
});

test("P7 §4: reconcileRefreshSession uploads documents added while startApplication is pending", async () => {
  const docA: DocumentDescriptor = {
    id: "doc-a",
    name: "income.pdf",
    docRef: "ref-a",
    size: 100,
    mimeType: "application/pdf",
    fileType: "pdf"
  };
  const docB: DocumentDescriptor = {
    id: "doc-b",
    name: "caste.pdf",
    docRef: "ref-b",
    size: 100,
    mimeType: "application/pdf",
    fileType: "pdf"
  };

  let docs: DocumentDescriptor[] = [docA];
  let releaseStart!: () => void;
  const startGate = new Promise<void>((r) => {
    releaseStart = r;
  });
  let startEntered!: () => void;
  const startEnteredPromise = new Promise<void>((r) => {
    startEntered = r;
  });

  const uploadedBatches: string[][] = [];
  const bridge = {
    getWorkflowSession: async (appId: string) => makeSession(appId),
    startApplication: async () => {
      startEntered();
      await startGate;
      return makeSession("app-aaaaaaaaaaaa");
    },
    addWorkflowDocuments: async (appId: string, documentIds: string[]) => {
      uploadedBatches.push(documentIds);
      const sess = makeSession(appId);
      sess.documents = uploadedBatches.flat().map((id) => ({
        doc_id: `backend-${id}`,
        file_name: id === "doc-a" ? "income.pdf" : "caste.pdf",
        stored_name: id === "doc-a" ? "income.pdf" : "caste.pdf",
        version: 1,
        state: "ACTIVE" as const,
        sha256: "abc",
        size_bytes: 100,
        staged_at: "2026-11-16T00:00:00Z"
      }));
      return {
        session: sess,
        upload: { accepted: sess.documents.map((d) => d.stored_name), rejected: [] },
        acceptedDocumentIds: documentIds,
        desktopDocIdByBackendDocId: Object.fromEntries(
          documentIds.map((id) => [`backend-${id}`, id])
        )
      };
    }
  };

  const refreshPromise = reconcileRefreshSession(bridge, {
    existingSession: null,
    schemeId: "generic.demo",
    asOfDate: "2026-11-16",
    getCurrentDocuments: () => docs
  });

  await startEnteredPromise;
  // Simulate user adding docB while startApplication() is pending
  docs = [docA, docB];
  releaseStart();

  const result = await refreshPromise;
  assert.ok(result);
  assert.deepStrictEqual(
    result.acceptedDocs.map((d) => d.id),
    ["doc-a", "doc-b"]
  );
  assert.deepStrictEqual(uploadedBatches.flat(), ["doc-a", "doc-b"]);
  assert.deepStrictEqual(result.desktopDocIdByBackendDocId, {
    "backend-doc-a": "doc-a",
    "backend-doc-b": "doc-b"
  });
});

test("P8: committed replacement with session validation error still commits desktop ownership", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p8-valfail-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();
  const f = path.join(tmpWs, "rep.pdf");
  await fs.writeFile(f, "%PDF-1.4\n%rep\n");
  const doc = await ws.registerDocument(f);
  assert.ok(doc);

  const sidecar = new SidecarManager(ws.getWorkspaceRoot());
  sidecar.sendRequest = async (_method, _params, _timeout, options) => {
    options?.onDispatched?.();
    return {
      protocol: 1,
      ok: true,
      result: {
        replacement_outcome: "COMMITTED_REAUDITED",
        // Invalid audit_result payload causes validateWorkflowSession to throw
        session: { app_id: "app-aaaaaaaaaaaa", audit_result: { invalid_audit: true } }
      }
    };
  };

  ipcHandlers.clear();
  new IpcHandlerRegistry(ws, sidecar, false).registerAll();
  const replaceHandler = ipcHandlers.get("workflow:replace-document")!;

  await assert.rejects(
    replaceHandler(trustedEvent, {
      appId: "app-aaaaaaaaaaaa",
      documentId: doc.id,
      slotId: "income_certificate"
    }),
    (err: unknown) => err instanceof ReplacementOutcomeError && err.outcome === "COMMITTED_REAUDITED"
  );

  // Ownership MUST remain committed to app-aaaaaaaaaaaa so app-bbbbbbbbbbbb is rejected
  await assert.rejects(
    ws.stageWorkflowDocuments("app-bbbbbbbbbbbb", [doc.id]),
    /owned by another applicant session/i
  );
});

test("P8: WorkspaceManager.registerDocument assigns a new ID when file content changes at the same path", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p8-reid-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();
  const f = path.join(tmpWs, "doc.pdf");
  await fs.writeFile(f, "%PDF-1.4\n%version1\n");
  const d1 = await ws.registerDocument(f);
  assert.ok(d1);

  // Same unchanged file -> reuses ID
  const d1Again = await ws.registerDocument(f);
  assert.strictEqual(d1Again?.id, d1.id);

  // Modified file at the same path -> new ID
  await fs.writeFile(f, "%PDF-1.4\n%version2-modified\n");
  const d2 = await ws.registerDocument(f);
  assert.ok(d2);
  assert.notStrictEqual(d2.id, d1.id);
});

test("P8.1: WorkspaceManager prevents stagedName/docRef collision and rejects stale modified file reads", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p81-ws-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();

  const dir1 = path.join(tmpWs, "d1");
  const dir2 = path.join(tmpWs, "d2");
  const dir3 = path.join(tmpWs, "d3");
  await fs.mkdir(dir1, { recursive: true });
  await fs.mkdir(dir2, { recursive: true });
  await fs.mkdir(dir3, { recursive: true });

  const f1 = path.join(dir1, "marksheet.pdf");
  const f2 = path.join(dir2, "marksheet.pdf");
  await fs.writeFile(f1, "%PDF-1.4\n%1\n");
  await fs.writeFile(f2, "%PDF-1.4\n%2\n");
  const d1 = await ws.registerDocument(f1);
  const d2 = await ws.registerDocument(f2);
  assert.ok(d1 && d2);
  const stored2 = ws.getStoredDocument(d2.id)!;

  // File 3 literally named with d2's generated stagedName -> must NOT collide
  const f3 = path.join(dir3, stored2.stagedName);
  await fs.writeFile(f3, "%PDF-1.4\n%3\n");
  const d3 = await ws.registerDocument(f3);
  assert.ok(d3);
  assert.notStrictEqual(ws.getStoredDocument(d3.id)!.stagedName, stored2.stagedName);
  assert.notStrictEqual(d3.docRef, d2.docRef);

  // Modifying f1 on disk after registration must fail getDocumentContent and stageWorkflowDocuments
  await fs.writeFile(f1, "%PDF-1.4\n%tampered\n");
  assert.strictEqual(await ws.getDocumentContent(d1.id), null);
  await assert.rejects(
    ws.stageWorkflowDocuments("app-aaaaaaaaaaaa", [d1.id]),
    /changed on disk/i
  );
});

test("P8.1: confirmed sidecar exit releases unconfirmed pending reservations", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p81-exit-rel-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();
  const f = path.join(tmpWs, "doc.pdf");
  await fs.writeFile(f, "%PDF-1.4\n%doc\n");
  const doc = await ws.registerDocument(f);
  assert.ok(doc);

  const mockSidecarPath = path.join(tmpWs, "mock_exit_rel.py");
  await fs.writeFile(
    mockSidecarPath,
    [
      "import json, os, sys",
      "for line in sys.stdin:",
      "    req = json.loads(line.strip())",
      "    if req.get('method') == 'workflow_add_documents':",
      "        os._exit(1)"
    ].join("\n"),
    "utf-8"
  );

  const prevPython = process.env.PYTHON_EXECUTABLE;
  const siblingVenvPy = path.resolve(__dirname, "../../../..", "DocuReady/.venv/Scripts/python.exe");
  try {
    await fs.access(siblingVenvPy);
    process.env.PYTHON_EXECUTABLE = siblingVenvPy;
  } catch {
    // default
  }

  const sidecar = new SidecarManager(tmpWs, mockSidecarPath);
  try {
    ipcHandlers.clear();
    new IpcHandlerRegistry(ws, sidecar, false).registerAll();
    await sidecar.start();
    const addHandler = ipcHandlers.get("workflow:add-documents")!;

    await assert.rejects(
      addHandler(trustedEvent, { appId: "app-aaaaaaaaaaaa", documentIds: [doc.id] })
    );

    // Sidecar exited -> pending reservation must be released so appB can stage
    const stagedB = await ws.stageWorkflowDocuments("app-bbbbbbbbbbbb", [doc.id]);
    await stagedB.cleanup();
  } finally {
    await sidecar.shutdown().catch(() => {});
    if (prevPython === undefined) delete process.env.PYTHON_EXECUTABLE;
    else process.env.PYTHON_EXECUTABLE = prevPython;
  }
});
