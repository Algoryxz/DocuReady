import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import type { DocuReadyBridge } from "../src/shared/types.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

// Stub the 'electron' package in Node's ESM loader so preload.ts and ipc.ts
// can be dynamically imported and tested without spawning an Electron window.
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
        export const BrowserWindow = class {};
        export const dialog = {};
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
const exposedApis = new Map<string, DocuReadyBridge>();
const invokedCalls: Array<{ channel: string; payload: unknown }> = [];

(globalThis as Record<string, unknown>).__docureadyTestIpcMain = {
  handle: (channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) => {
    ipcHandlers.set(channel, handler);
  }
};

(globalThis as Record<string, unknown>).__docureadyTestIpcRenderer = {
  invoke: async (channel: string, payload: unknown) => {
    invokedCalls.push({ channel, payload });
    const handler = ipcHandlers.get(channel);
    if (!handler) {
      throw new Error(`No IPC handler registered for ${channel}`);
    }
    return await handler({ senderFrame: { url: "http://localhost:5173/" } }, payload);
  },
  on: () => {},
  removeListener: () => {}
};

(globalThis as Record<string, unknown>).__docureadyTestContextBridge = {
  exposeInMainWorld: (key: string, api: DocuReadyBridge) => {
    exposedApis.set(key, api);
  }
};

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");
await import("../src/preload.ts");

test("A6 Preload API and Electron IPC handlers enforce sender, argument validation, staging cleanup, and error propagation", async () => {
  const bridge = exposedApis.get("docureadyDesktop");
  assert.ok(bridge, "preload.ts must expose docureadyDesktop bridge");

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a6-ipc-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();

  const sourcePdf = path.join(tmpWs, "source_doc.pdf");
  await fs.writeFile(sourcePdf, Buffer.from("%PDF-1.4\n%test\n%%EOF\n"));
  const registeredDoc = await workspace.registerDocument(sourcePdf);
  assert.ok(registeredDoc);

  let failAddDocuments = false;
  let observedStagedPaths: string[] = [];

  const stubSidecar = {
    on: () => {},
    startApplication: async (schemeId: string, asOf?: string) => ({
      app_id: "app-1234567890ab",
      scheme_id: schemeId,
      as_of: asOf || "2026-11-16",
      stage: "SCHEME_SELECTED"
    }),
    selectScheme: async (appId: string, schemeId: string) => ({
      app_id: appId,
      scheme_id: schemeId,
      stage: "SCHEME_SELECTED"
    }),
    addWorkflowDocuments: async (appId: string, filePaths: string[]) => {
      observedStagedPaths = [...filePaths];
      if (failAddDocuments) {
        throw new Error("Simulated sidecar upload failure");
      }
      return {
        session: { app_id: appId, stage: "READY_FOR_VALIDATION", staged_documents: ["source_doc.pdf"] },
        upload: { accepted: ["source_doc.pdf"], rejected: [] }
      };
    },
    validateWorkflowDocuments: async (appId: string) => ({
      app_id: appId,
      stage: "VALIDATED",
      slot_statuses: []
    }),
    executeWorkflowScheme: async (appId: string) => ({
      app_id: appId,
      stage: "REVIEW_REQUIRED",
      audit_result: {
        packet_id: appId,
        scheme_name: "Generic Demo Scheme",
        readiness_score: 70,
        overall_status: "NEEDS_CHECKS",
        readiness: "NEEDS_CHECKS",
        findings: [],
        summary_counts: {
          FAIL: 0,
          WARN: 0,
          REVIEW: 1,
          PASS: 0,
          MISSING: 0,
          NOT_APPLICABLE: 0,
        },
        slot_statuses: [],
      },
    }),
    getWorkflowSession: async (appId: string) => ({
      app_id: appId,
      stage: "REVIEW_REQUIRED"
    })
  };

  ipcHandlers.clear();
  invokedCalls.length = 0;

  const registry = new IpcHandlerRegistry(
    workspace,
    stubSidecar as unknown as ConstructorParameters<typeof IpcHandlerRegistry>[1],
    true,
    "http://localhost:5173"
  );
  registry.registerAll();

  try {
    // 1. Preload -> IPC channel & payload shape verification across all 6 operations
    const s1 = await bridge.startApplication("generic.demo", "2026-11-16");
    assert.strictEqual(s1.app_id, "app-1234567890ab");

    const s2 = await bridge.selectScheme("app-1234567890ab", "odisha.subhadra");
    assert.strictEqual(s2.scheme_id, "odisha.subhadra");

    const s3 = await bridge.addWorkflowDocuments("app-1234567890ab", [registeredDoc.id]);
    assert.ok(s3.session);
    assert.strictEqual(observedStagedPaths.length, 1);
    assert.notStrictEqual(observedStagedPaths[0], sourcePdf);
    assert.ok(observedStagedPaths[0].startsWith(await fs.realpath(tmpWs)));
    // Staging directory must be cleaned up after success
    const afterSuccessExists = await fs.stat(path.dirname(observedStagedPaths[0])).then(() => true).catch(() => false);
    assert.strictEqual(afterSuccessExists, false);

    const s4 = await bridge.validateWorkflowDocuments("app-1234567890ab");
    assert.strictEqual(s4.stage, "VALIDATED");

    const s5 = await bridge.executeWorkflowScheme("app-1234567890ab");
    assert.strictEqual(s5.stage, "REVIEW_REQUIRED");

    const s6 = await bridge.getWorkflowSession("app-1234567890ab");
    assert.strictEqual(s6.app_id, "app-1234567890ab");

    assert.deepStrictEqual(
      invokedCalls.map((c) => c.channel),
      [
        "workflow:start",
        "workflow:select-scheme",
        "workflow:add-documents",
        "workflow:validate",
        "workflow:execute",
        "workflow:get-session"
      ]
    );
    assert.deepStrictEqual(invokedCalls[0].payload, { schemeId: "generic.demo", asOf: "2026-11-16" });
    assert.deepStrictEqual(invokedCalls[1].payload, { appId: "app-1234567890ab", schemeId: "odisha.subhadra" });
    assert.deepStrictEqual(invokedCalls[2].payload, { appId: "app-1234567890ab", documentIds: [registeredDoc.id] });
    assert.strictEqual(invokedCalls[3].payload, "app-1234567890ab");
    assert.strictEqual(invokedCalls[4].payload, "app-1234567890ab");
    assert.strictEqual(invokedCalls[5].payload, "app-1234567890ab");

    // 2. Sender validation before business logic
    const evilEvent = { senderFrame: { url: "https://evil.example/phish.html" } };
    for (const ch of [
      "workflow:start",
      "workflow:select-scheme",
      "workflow:add-documents",
      "workflow:validate",
      "workflow:execute",
      "workflow:get-session"
    ]) {
      const handler = ipcHandlers.get(ch)!;
      await assert.rejects(() => handler(evilEvent, { schemeId: "generic.demo", appId: "app-1234567890ab", documentIds: [registeredDoc.id] }), /Unauthorized IPC origin/i);
    }

    // 3. Argument validation across all 6 handlers
    const validEvent = { senderFrame: { url: "http://localhost:5173/" } };
    await assert.rejects(() => ipcHandlers.get("workflow:start")!(validEvent, { schemeId: "" }), /schemeId is required/i);
    await assert.rejects(() => ipcHandlers.get("workflow:select-scheme")!(validEvent, { appId: "", schemeId: "generic.demo" }), /required/i);
    await assert.rejects(() => ipcHandlers.get("workflow:add-documents")!(validEvent, { appId: "app-1234567890ab", documentIds: [] }), /non-empty documentIds/i);
    await assert.rejects(() => ipcHandlers.get("workflow:validate")!(validEvent, ""), /Valid appId is required/i);
    await assert.rejects(() => ipcHandlers.get("workflow:execute")!(validEvent, null), /Valid appId is required/i);
    await assert.rejects(() => ipcHandlers.get("workflow:get-session")!(validEvent, "  "), /Valid appId is required/i);

    // 4. Staging cleanup still runs & error propagates when SidecarManager fails
    failAddDocuments = true;
    await assert.rejects(
      () => bridge.addWorkflowDocuments("app-1234567890ab", [registeredDoc.id]),
      /Simulated sidecar upload failure/
    );
    const afterFailureExists = await fs.stat(path.dirname(observedStagedPaths[0])).then(() => true).catch(() => false);
    assert.strictEqual(afterFailureExists, false, "Staging directory must be cleaned up even when sidecar fails");
  } finally {
    await workspace.clearAll();
    await fs.rm(tmpWs, { recursive: true, force: true });
  }
});
