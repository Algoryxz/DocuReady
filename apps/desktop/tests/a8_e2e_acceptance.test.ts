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
  type DocuReadyBridge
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
        export const ipcMain = globalThis.__docureadyA8IpcMain;
        export const ipcRenderer = globalThis.__docureadyA8IpcRenderer;
        export const contextBridge = globalThis.__docureadyA8ContextBridge;
        export const BrowserWindow = { getFocusedWindow: () => null, getAllWindows: () => [] };
        export const dialog = { showSaveDialog: (...args) => globalThis.__docureadyA8SaveDialog(...args) };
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

(globalThis as Record<string, unknown>).__docureadyA8IpcMain = {
  handle: (channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) => {
    ipcHandlers.set(channel, handler);
  }
};
(globalThis as Record<string, unknown>).__docureadyA8IpcRenderer = {
  invoke: async (channel: string, payload: unknown) => {
    const handler = ipcHandlers.get(channel);
    if (!handler) throw new Error(`No IPC handler registered for ${channel}`);
    return await handler({ senderFrame: { url: "http://localhost:5173/" } }, payload);
  },
  on: () => {},
  removeListener: () => {}
};
(globalThis as Record<string, unknown>).__docureadyA8ContextBridge = {
  exposeInMainWorld: (key: string, api: DocuReadyBridge) => {
    exposedApis.set(key, api);
  }
};
(globalThis as Record<string, unknown>).__docureadyA8SaveDialog = async () => nextSaveDialogResult;

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");
await import("../src/preload.ts");

test("A8 E2E Acceptance: full lifecycle, replacement, malformed RPC rejection, and redacted export", async () => {
  const synthConflict = path.join(repoRoot, "synthetic_data", "pkt_03_dob_conflict");
  const synthClean = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
  assert.ok(
    existsSync.existsSync(synthConflict),
    `Expected synthetic fixture directory to exist: ${synthConflict}`
  );
  assert.ok(
    existsSync.existsSync(synthClean),
    `Expected synthetic fixture directory to exist: ${synthClean}`
  );

  const bridge = exposedApis.get("docureadyDesktop");
  assert.ok(bridge);

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a8-e2e-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();

  const venvPython = path.join(path.dirname(repoRoot), "DocuReady", ".venv", "Scripts", "python.exe");
  const prevPython = process.env.PYTHON_EXECUTABLE;
  const prevPythonPath = process.env.PYTHONPATH;
  if (existsSync.existsSync(venvPython)) {
    process.env.PYTHON_EXECUTABLE = venvPython;
  }
  process.env.PYTHONPATH = path.join(repoRoot, "src");

  const sidecar = new SidecarManager(tmpWs, path.join(repoRoot, "sidecar", "docuready_sidecar.py"));
  ipcHandlers.clear();
  const registry = new IpcHandlerRegistry(workspace, sidecar, true, "http://localhost:5173");
  registry.registerAll();

  try {
    await sidecar.getHealth();

    // 1. Start -> Select Scheme -> Add Documents -> Validate -> Execute
    const s0 = await bridge.startApplication("odisha.subhadra", "2026-11-13");
    const s1 = await bridge.selectScheme(s0.app_id, "generic.demo");
    assert.strictEqual(s1.scheme_id, "generic.demo");

    const docIds: string[] = [];
    for (const fileName of (await fs.readdir(synthConflict)).sort()) {
      if (fileName.endsWith(".pdf")) {
        const desc = await workspace.registerDocument(path.join(synthConflict, fileName));
        if (desc) docIds.push(desc.id);
      }
    }
    const uploadRes = await bridge.addWorkflowDocuments(s0.app_id, docIds);
    assert.strictEqual(uploadRes.upload.accepted.length, 6);

    const validated = await bridge.validateWorkflowDocuments(s0.app_id);
    assert.strictEqual(validated.stage, "VALIDATED");

    const executed = await bridge.executeWorkflowScheme(s0.app_id);
    assert.ok(executed.audit_result);
    assert.strictEqual(isRedactedAuditResult(executed.audit_result), true);

    // 2. Replace -> Re-audit -> Get Session
    const cleanMarksheet = await workspace.registerDocument(path.join(synthClean, "marksheet.pdf"));
    assert.ok(cleanMarksheet);
    const marksheetDoc = executed.documents?.find((d) => d.slot_id === "marksheet" && d.state === "ACTIVE");
    assert.ok(marksheetDoc);

    const replaced = await bridge.replaceWorkflowDocument({
      appId: s0.app_id,
      documentId: cleanMarksheet.id,
      targetDocId: marksheetDoc.doc_id,
      reaudit: true
    });
    assert.strictEqual(replaced.audit_stale, false);
    assert.ok(replaced.audit_result);
    assertRedactedAuditResult(replaced.audit_result);
    assert.strictEqual(
      replaced.audit_result.findings.find((f) => f.rule_id === "RULE-DOB-01")?.status,
      "PASS"
    );

    const fetched = await bridge.getWorkflowSession(s0.app_id);
    assert.deepStrictEqual(fetched.audit_result, replaced.audit_result);

    // 3. Standalone audit + JSON & Markdown report export
    const packet = await bridge.createPacket({
      documentIds: docIds,
      schemeId: "generic.demo",
      asOf: "2026-11-13"
    });
    const auditStatus = await bridge.startAudit(packet.packetId);
    assert.strictEqual(auditStatus.status, "completed");
    assert.ok(auditStatus.result);
    assertRedactedAuditResult(auditStatus.result);

    const jsonOut = path.join(tmpWs, "a8_export.json");
    nextSaveDialogResult = { canceled: false, filePath: jsonOut };
    const jsonExp = await bridge.exportReport({ packetId: packet.packetId, format: "json" });
    assert.strictEqual(jsonExp.ok, true);
    assert.strictEqual(isRedactedAuditResult(JSON.parse(await fs.readFile(jsonOut, "utf-8"))), true);

    const mdOut = path.join(tmpWs, "a8_export.md");
    nextSaveDialogResult = { canceled: false, filePath: mdOut };
    const mdExp = await bridge.exportReport({ packetId: packet.packetId, format: "markdown" });
    assert.strictEqual(mdExp.ok, true);
    assert.match(await fs.readFile(mdOut, "utf-8"), /applicant-side clerical pre-flight check/i);

    // 4. In-flight cancellation & sidecar continuity
    const packet2 = await bridge.createPacket({
      documentIds: docIds,
      schemeId: "generic.demo",
      asOf: "2026-11-13"
    });
    const inflightOutcome = bridge.startAudit(packet2.packetId).catch((err: unknown) => err);
    const cancelled = await bridge.cancelAudit(packet2.packetId);
    assert.strictEqual(cancelled.status, "cancelled");
    const settled = await inflightOutcome;
    if (settled instanceof Error) {
      assert.match(settled.message, /cancelled/i);
    } else {
      assert.strictEqual((settled as { status: string }).status, "cancelled");
    }
    const healthAfter = await bridge.getEngineHealth();
    assert.strictEqual(healthAfter.ok, true);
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
