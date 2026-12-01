import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import type { RedactedAuditResult } from "../src/shared/types.ts";
import { SidecarManager } from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const electronLoaderSource = `
export async function load(url, context, nextLoad) {
  if (url.endsWith("/node_modules/electron/index.js")) {
    return {
      format: "module",
      shortCircuit: true,
      source: \`
        export const ipcMain = globalThis.__docureadyP5IpcMain;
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
(globalThis as Record<string, unknown>).__docureadyP5IpcMain = {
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

test("P5 §2A: workflow:validate compares against pending execution date and blocks stale execution cache write", async () => {
  ipcHandlers.clear();
  let resolveExec!: (v: unknown) => void;
  const execPromise = new Promise((r) => {
    resolveExec = r;
  });

  const fakeSidecar = {
    on: () => {},
    validateWorkflowDocuments: async (_appId: string, asOf?: string) => ({
      app_id: "app-111111111111",
      as_of: asOf || "2026-01-01",
      audit_stale: false,
      audit_result: makeAudit("app-111111111111", asOf || "2026-01-01")
    }),
    executeWorkflowScheme: async () => execPromise
  };

  const registry = new IpcHandlerRegistry(
    {} as unknown as WorkspaceManager,
    fakeSidecar as unknown as SidecarManager,
    false
  );
  registry.registerAll();

  const validateHandler = ipcHandlers.get("workflow:validate")!;
  const executeHandler = ipcHandlers.get("workflow:execute")!;
  const getStatusHandler = ipcHandlers.get("audit:get-status")!;

  // 1. Seed completed audit for date A
  await validateHandler(trustedEvent, { appId: "app-111111111111", asOf: "2026-01-01" });

  // 2. Dispatch execution for date B (pending)
  const pendingExec = executeHandler(trustedEvent, { appId: "app-111111111111", asOf: "2026-02-02" });

  // 3. Before execution replies, dispatch validation for date A
  await validateHandler(trustedEvent, { appId: "app-111111111111", asOf: "2026-01-01" });

  // 4. Now resolve late execution for date B -> must NOT overwrite date A cache
  resolveExec({
    app_id: "app-111111111111",
    as_of: "2026-02-02",
    audit_stale: false,
    audit_result: makeAudit("app-111111111111", "2026-02-02")
  });
  await pendingExec;

  const status = (await getStatusHandler(trustedEvent, "app-111111111111")) as {
    status: string;
    result?: RedactedAuditResult;
  };
  assert.strictEqual(status.status, "completed");
  assert.strictEqual(status.result?.as_of, "2026-01-01");
});

test("P5 §2B: audit:cancel for app-* restores valid prior audit into export cache", async () => {
  ipcHandlers.clear();
  const appId = "app-222222222222";
  const priorAudit = makeAudit(appId, "2026-03-03");

  const fakeSidecar = {
    on: () => {},
    cancelAudit: async (targetId: string) => ({
      jobId: `job-${targetId}`,
      packetId: targetId,
      status: "cancelled"
    }),
    getWorkflowSession: async () => ({
      app_id: appId,
      as_of: "2026-03-03",
      audit_stale: false,
      audit_result: priorAudit
    })
  };

  const registry = new IpcHandlerRegistry(
    {} as unknown as WorkspaceManager,
    fakeSidecar as unknown as SidecarManager,
    false
  );
  registry.registerAll();

  const cancelHandler = ipcHandlers.get("audit:cancel")!;
  const getStatusHandler = ipcHandlers.get("audit:get-status")!;

  const cancelRes = (await cancelHandler(trustedEvent, appId)) as { status: string };
  assert.strictEqual(cancelRes.status, "cancelled");

  const cached = (await getStatusHandler(trustedEvent, appId)) as {
    status: string;
    result?: RedactedAuditResult;
  };
  assert.strictEqual(cached.status, "completed");
  assert.strictEqual(cached.result?.as_of, "2026-03-03");
});

test("P5 §3A & §3D: cancelAudit('all') cancels every tracked request and rejectAllPending clears indexes", async () => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p5-sc-"));
  let sidecar: SidecarManager | null = null;
  try {
    const mockSidecarPath = path.join(tmpWs, "mock_multi_req.py");
    await fs.writeFile(
      mockSidecarPath,
      [
        "import json, sys",
        "held = []",
        "for line in sys.stdin:",
        "    line = line.strip()",
        "    if not line:",
        "        continue",
        "    req = json.loads(line)",
        "    rid = req.get('id')",
        "    method = req.get('method')",
        "    params = req.get('params') or {}",
        "    if method in ('workflow_execute_scheme', 'workflow_replace_document'):",
        "        held.append((rid, params.get('app_id')))",
        "        continue",
        "    if method == 'cancel_audit':",
        "        target_rid = params.get('request_id')",
        "        matched = [x for x in held if x[0] == target_rid]",
        "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'cancelled': True}}), flush=True)",
        "        for h_rid, _ in matched:",
        "            print(json.dumps({'protocol': 1, 'id': h_rid, 'ok': False, 'error': {'code': 'AUDIT_CANCELLED', 'message': 'Cancelled'}}), flush=True)",
        "        held = [x for x in held if x[0] != target_rid]",
        "        continue",
        "    if method == 'shutdown':",
        "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'shutdown': True}}), flush=True)",
        "        break",
        "    print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {}}), flush=True)"
      ].join("\n"),
      "utf-8"
    );

    const prevPython = process.env.PYTHON_EXECUTABLE;
    const siblingVenvPy = path.resolve(__dirname, "../../../..", "DocuReady/.venv/Scripts/python.exe");
    try {
      await fs.access(siblingVenvPy);
      process.env.PYTHON_EXECUTABLE = siblingVenvPy;
    } catch {
      // use default python
    }

    try {
      sidecar = new SidecarManager(tmpWs, mockSidecarPath);
      await sidecar.start();

      const appId = "app-333333333333";
      const p1 = sidecar.sendRequest("workflow_execute_scheme", { app_id: appId }, 5000, {
        cancelTargetId: appId
      });
      const p2 = sidecar.sendRequest("workflow_replace_document", { app_id: appId }, 5000, {
        cancelTargetId: appId
      });

      const resAll = await sidecar.cancelAudit("all");
      assert.strictEqual(resAll.status, "cancelled");
      const [o1, o2] = await Promise.all([p1, p2]);
      assert.strictEqual(o1.ok, false);
      assert.strictEqual(o1.error?.code, "AUDIT_CANCELLED");
      assert.strictEqual(o2.ok, false);
      assert.strictEqual(o2.error?.code, "AUDIT_CANCELLED");

      // No active audits should remain
      const resAgain = await sidecar.cancelAudit("all");
      assert.strictEqual(resAgain.status, "failed");
      assert.strictEqual(resAgain.error?.code, "NO_ACTIVE_AUDIT");
    } finally {
      if (prevPython === undefined) delete process.env.PYTHON_EXECUTABLE;
      else process.env.PYTHON_EXECUTABLE = prevPython;
    }
  } finally {
    await sidecar?.shutdown().catch(() => {});
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});

test("P5 §4: WorkspaceManager releases rejected/uncommitted reservations so another applicant can claim them", async () => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p5-ws-"));
  try {
    const f1 = path.join(tmpWs, "good.pdf");
    const f2 = path.join(tmpWs, "rejected.pdf");
    await fs.writeFile(f1, Buffer.from("%PDF-1.4\n%good\n"));
    await fs.writeFile(f2, Buffer.from("%PDF-1.4\n%rej\n"));

    const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
    await ws.initialize();
    const d1 = await ws.registerDocument(f1);
    const d2 = await ws.registerDocument(f2);
    assert.ok(d1 && d2);

    const staged = await ws.stageWorkflowDocuments("app-aaaaaaaaaaaa", [d1.id, d2.id]);
    // Commit only d1 (simulating backend accepting d1 and rejecting d2)
    staged.commit([d1.id]);
    await staged.cleanup();

    // d1 remains owned by app-aaaaaaaaaaaa
    await assert.rejects(
      ws.stageWorkflowDocuments("app-bbbbbbbbbbbb", [d1.id]),
      /owned by another applicant session/i
    );

    // d2 was not accepted, so app-bbbbbbbbbbbb can claim it
    const stagedB = await ws.stageWorkflowDocuments("app-bbbbbbbbbbbb", [d2.id]);
    stagedB.commit([d2.id]);
    await stagedB.cleanup();
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});

test("Overlapping staging calls keep independent reservations for the same applicant", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-overlapping-stage-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));
  const file = path.join(tmpWs, "shared.pdf");
  await fs.writeFile(file, "%PDF-1.4\n");
  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  const doc = await ws.registerDocument(file);
  assert.ok(doc);

  const appA = "app-aaaaaaaaaaaa";
  const appB = "app-bbbbbbbbbbbb";
  const first = await ws.stageWorkflowDocuments(appA, [doc.id]);
  const second = await ws.stageWorkflowDocuments(appA, [doc.id]);
  await first.cleanup();

  assert.equal(ws.getStoredDocument(doc.id)?.ownerAppId, undefined);
  await assert.rejects(ws.stageWorkflowDocuments(appB, [doc.id]), /owned by another applicant/);
  second.commit([doc.id]);
  await second.cleanup();
  await assert.rejects(ws.stageWorkflowDocuments(appB, [doc.id]), /owned by another applicant/);
});

test("Workflow upload maps backend IDs to desktop IDs for same-name files staged in reverse order", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-upload-identity-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));
  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  const firstPath = path.join(tmpWs, "income form.pdf");
  const secondPath = path.join(tmpWs, "income_form.pdf");
  await fs.writeFile(firstPath, "%PDF-1.4\n%first\n");
  await fs.writeFile(secondPath, "%PDF-1.4\n%second\n");
  const first = await ws.registerDocument(firstPath);
  const second = await ws.registerDocument(secondPath);
  assert.ok(first && second);
  assert.equal(first.name, second.name);

  const sidecar = {
    on: () => {},
    addWorkflowDocuments: async (appId: string, paths: string[]) => {
      const accepted = paths.map((file) => path.basename(file));
      return {
        session: {
          app_id: appId,
          documents: accepted.map((name, index) => ({
            doc_id: `backend-${index}`,
            file_name: name,
            stored_name: name,
            state: "ACTIVE"
          }))
        },
        upload: { accepted, rejected: [] }
      };
    }
  } as unknown as SidecarManager;
  new IpcHandlerRegistry(ws, sidecar, false).registerAll();
  const response = await ipcHandlers.get("workflow:add-documents")!(trustedEvent, {
    appId: "app-aaaaaaaaaaaa",
    documentIds: [second.id, first.id]
  }) as { desktopDocIdByBackendDocId: Record<string, string> };

  assert.deepEqual(response.desktopDocIdByBackendDocId, {
    "backend-0": second.id,
    "backend-1": first.id
  });
});

test("workflow upload releases an expired session's claim and retains an unconfirmed claim", async () => {
  ipcHandlers.clear();
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p5-upload-"));
  try {
    const file = path.join(tmpWs, "upload.pdf");
    await fs.writeFile(file, Buffer.from("%PDF-1.4\n%upload\n"));
    const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
    const doc = await ws.registerDocument(file);
    assert.ok(doc);
    const sidecar = new SidecarManager(ws.getWorkspaceRoot());
    let expired = true;
    sidecar.sendRequest = async (_method, _params, _timeout, options) => {
      options?.onDispatched?.();
      if (expired) {
        return {
          protocol: 1, ok: false,
          error: { code: "SESSION_EXPIRED", message: "Application session expired." }
        };
      }
      throw new Error("Sidecar request timed out.");
    };
    new IpcHandlerRegistry(ws, sidecar, false).registerAll();
    const upload = (appId: string) =>
      ipcHandlers.get("workflow:add-documents")!(trustedEvent, { appId, documentIds: [doc.id] });
    const appA = "app-aaaaaaaaaaaa";
    const appB = "app-bbbbbbbbbbbb";

    await assert.rejects(upload(appA), /session expired/i);
    expired = false;
    await assert.rejects(upload(appB), /timed out/i);
    assert.equal(ws.getStoredDocument(doc.id)?.ownerAppId, undefined);
    await assert.rejects(upload(appA), /owned by another applicant session/i);
    assert.deepEqual(await fs.readdir(ws.getWorkspaceRoot()), []);
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true });
  }
});
