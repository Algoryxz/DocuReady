import assert from "node:assert/strict";
import existsSync from "node:fs";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import type { ApplicantSessionState, DocuReadyBridge } from "../src/shared/types.ts";
import { SidecarManager } from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../../..");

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

test("A7 IPC & Preload validate sender, payload types, boolean reaudit, and cleanup staged files", async () => {
  const bridge = exposedApis.get("docureadyDesktop");
  assert.ok(bridge, "preload.ts must expose docureadyDesktop bridge");

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a7-ipc-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();

  const sourcePdf = path.join(tmpWs, "replacement_marksheet.pdf");
  await fs.writeFile(sourcePdf, Buffer.from("%PDF-1.4\n%test\n%%EOF\n"));
  const registeredDoc = await workspace.registerDocument(sourcePdf);
  assert.ok(registeredDoc);

  let failSidecar = false;
  let observedPath = "";

  const stubSidecar = {
    on: () => {},
    replaceWorkflowDocument: async (
      appId: string,
      filePath: string,
      opts: { targetDocId?: string; slotId?: string; reaudit?: boolean }
    ): Promise<ApplicantSessionState> => {
      observedPath = filePath;
      if (failSidecar) {
        throw new Error("Simulated re-audit failure");
      }
      return {
        app_id: appId,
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
        staged_documents: ["replacement_marksheet.pdf"],
        documents: [
          {
            doc_id: opts.targetDocId || "doc-111111111111",
            file_name: "marksheet.pdf",
            stored_name: "marksheet.pdf",
            slot_id: "marksheet",
            version: 1,
            state: "SUPERSEDED",
            sha256: "aaa",
            size_bytes: 20,
            staged_at: "2026-11-29T00:00:00Z",
            superseded_at: "2026-11-29T00:01:00Z",
            replaced_by_doc_id: "doc-222222222222",
            archived_path: ".superseded/doc-111111111111_marksheet.pdf"
          },
          {
            doc_id: "doc-222222222222",
            file_name: "replacement_marksheet.pdf",
            stored_name: "replacement_marksheet.pdf",
            slot_id: "marksheet",
            version: 2,
            state: "ACTIVE",
            sha256: "bbb",
            size_bytes: 20,
            staged_at: "2026-11-29T00:01:00Z",
            replaces_doc_id: opts.targetDocId || "doc-111111111111"
          }
        ],
        replacement_history: [],
        slot_statuses: [],
        audit_result: null,
        audit_stale: opts.reaudit === false
      };
    }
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
    // 1. Preload -> IPC channel & authoritative DTO return
    const session = await bridge.replaceWorkflowDocument({
      appId: "app-1234567890ab",
      documentId: registeredDoc.id,
      targetDocId: "doc-111111111111",
      reaudit: true
    });
    assert.strictEqual(session.app_id, "app-1234567890ab");
    assert.strictEqual(session.documents?.[0].state, "SUPERSEDED");
    assert.strictEqual(session.documents?.[1].state, "ACTIVE");
    assert.strictEqual(invokedCalls[0].channel, "workflow:replace-document");
    assert.ok(observedPath.startsWith(await fs.realpath(tmpWs)));
    const stagedDirExists = await fs.stat(path.dirname(observedPath)).then(() => true).catch(() => false);
    assert.strictEqual(stagedDirExists, false, "Staged replacement dir must be cleaned up after success");

    // 2. Sender-origin rejection
    const handler = ipcHandlers.get("workflow:replace-document")!;
    await assert.rejects(
      () =>
        handler(
          { senderFrame: { url: "https://evil.example/phish.html" } },
          {
            appId: "app-1234567890ab",
            documentId: registeredDoc.id,
            slotId: "marksheet",
            reaudit: true
          }
        ),
      /Unauthorized IPC origin/i
    );

    // 3. Payload shape and strict boolean validation
    const validEvent = { senderFrame: { url: "http://localhost:5173/" } };
    await assert.rejects(
      () =>
        handler(validEvent, {
          appId: "app-1234567890ab",
          documentId: registeredDoc.id,
          targetDocId: "doc-111111111111",
          slotId: "marksheet"
        }),
      /Exactly one of targetDocId or slotId/i
    );
    await assert.rejects(
      () =>
        handler(validEvent, {
          appId: "app-1234567890ab",
          documentId: registeredDoc.id,
          slotId: "marksheet",
          reaudit: "false"
        }),
      /reaudit must be a boolean/i
    );
    await assert.rejects(
      () =>
        handler(validEvent, {
          appId: "app-1234567890ab",
          documentId: registeredDoc.id,
          slotId: "../escape"
        }),
      /Valid slotId is required/i
    );

    // 4. Staged file cleanup when sidecar fails
    failSidecar = true;
    await assert.rejects(
      () =>
        bridge.replaceWorkflowDocument({
          appId: "app-1234567890ab",
          documentId: registeredDoc.id,
          slotId: "marksheet",
          reaudit: true
        }),
      /Simulated re-audit failure/
    );
    const stagedDirAfterFail = await fs.stat(path.dirname(observedPath)).then(() => true).catch(() => false);
    assert.strictEqual(stagedDirAfterFail, false, "Staged replacement dir must be cleaned up after failure");
  } finally {
    await workspace.clearAll();
    await fs.rm(tmpWs, { recursive: true, force: true });
  }
});

test("A7 Connected Chain: Preload -> IPC -> WorkspaceManager -> SidecarManager -> Python -> PackExecutionEngine", async () => {
  const synthConflict = path.join(repoRoot, "synthetic_data", "pkt_03_dob_conflict");
  const synthClean = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
  if (!existsSync.existsSync(synthConflict) || !existsSync.existsSync(synthClean)) {
    return;
  }

  const bridge = exposedApis.get("docureadyDesktop");
  assert.ok(bridge);

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a7-chain-"));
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

  ipcHandlers.clear();
  const registry = new IpcHandlerRegistry(workspace, sidecar, true, "http://localhost:5173");
  registry.registerAll();

  try {
    await sidecar.getHealth();
    const startRes = await bridge.startApplication("generic.demo", "2026-11-13");
    const docIds: string[] = [];
    for (const fileName of (await fs.readdir(synthConflict)).sort()) {
      if (fileName.endsWith(".pdf")) {
        const desc = await workspace.registerDocument(path.join(synthConflict, fileName));
        if (desc) docIds.push(desc.id);
      }
    }

    await bridge.addWorkflowDocuments(startRes.app_id, docIds);
    const before = await bridge.executeWorkflowScheme(startRes.app_id);
    const beforeDob = before.audit_result?.findings.find((f) => f.rule_id === "RULE-DOB-01");
    assert.strictEqual(beforeDob?.status, "FAIL");
    const beforeScore = before.audit_result?.readiness_score ?? 0;

    const cleanMarksheetDesc = await workspace.registerDocument(path.join(synthClean, "marksheet.pdf"));
    assert.ok(cleanMarksheetDesc);

    const marksheetDoc = before.documents?.find((d) => d.slot_id === "marksheet" && d.state === "ACTIVE");
    assert.ok(marksheetDoc);

    const after = await bridge.replaceWorkflowDocument({
      appId: startRes.app_id,
      documentId: cleanMarksheetDesc.id,
      targetDocId: marksheetDoc.doc_id,
      reaudit: true
    });

    assert.strictEqual(after.audit_stale, false);
    assert.ok(after.audit_result);
    const afterDob = after.audit_result.findings.find((f) => f.rule_id === "RULE-DOB-01");
    assert.strictEqual(afterDob?.status, "PASS");
    assert.ok(after.audit_result.readiness_score > beforeScore);
    assert.strictEqual(after.documents?.filter((d) => d.state === "SUPERSEDED").length, 1);
    assert.strictEqual(after.documents?.filter((d) => d.state === "ACTIVE").length, 6);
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
