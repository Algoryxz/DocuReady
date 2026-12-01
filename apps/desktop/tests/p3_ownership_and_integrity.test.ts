import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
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
        export const ipcMain = globalThis.__docureadyP3IpcMain;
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
(globalThis as Record<string, unknown>).__docureadyP3IpcMain = {
  handle(channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) {
    ipcHandlers.set(channel, handler);
  }
};

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");

const trustedEvent = {
  senderFrame: { url: "file:///app/index.html" },
  sender: { getURL: () => "file:///app/index.html" }
};

test("P3 Priority A: registered documents bind to applicant ownership and fail closed across applicants", async () => {
  ipcHandlers.clear();
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p3-own-"));
  try {
    const fileA = path.join(tmpWs, "applicant_a.pdf");
    const fileB = path.join(tmpWs, "applicant_b.pdf");
    const fileP = path.join(tmpWs, "packet_only.pdf");
    await fs.writeFile(fileA, Buffer.from("%PDF-1.4\n%A\n"));
    await fs.writeFile(fileB, Buffer.from("%PDF-1.4\n%B\n"));
    await fs.writeFile(fileP, Buffer.from("%PDF-1.4\n%P\n"));

    const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
    await ws.initialize();

    const docA = await ws.registerDocument(fileA);
    const docARepeat = await ws.registerDocument(fileA);
    const docB = await ws.registerDocument(fileB);
    const docP = await ws.registerDocument(fileP);
    assert.ok(docA && docARepeat && docB && docP);
    assert.strictEqual(docA.id, docARepeat.id);

    const addCalls: string[] = [];
    const replaceCalls: string[] = [];
    const fakeSidecar = {
      on: () => {},
      addWorkflowDocuments: async (appId: string, paths: string[]) => {
        addCalls.push(`${appId}:${paths.length}`);
        return { session: { app_id: appId }, upload: { accepted: paths.map((p) => path.basename(p)), rejected: [] } };
      },
      replaceWorkflowDocument: async (appId: string) => {
        replaceCalls.push(appId);
        return { app_id: appId };
      },
      cancelAudit: async () => ({ jobId: "j", packetId: "all", status: "cancelled" }),
      clearWorkflowSessions: async () => {}
    } as unknown as SidecarManager;

    const registry = new IpcHandlerRegistry(ws, fakeSidecar, false);
    registry.registerAll();

    const addHandler = ipcHandlers.get("workflow:add-documents")!;
    const replaceHandler = ipcHandlers.get("workflow:replace-document")!;

    const appA = "app-aaaaaaaaaaaa";
    const appB = "app-bbbbbbbbbbbb";

    // 1. Applicant A claims & stages docA
    await addHandler(trustedEvent, { appId: appA, documentIds: [docA.id] });
    assert.strictEqual(addCalls.length, 1);

    // 2. Applicant B attempting to stage docA fails closed without reaching sidecar
    await assert.rejects(
      addHandler(trustedEvent, { appId: appB, documentIds: [docA.id] }),
      /owned by another applicant session/i
    );
    assert.strictEqual(addCalls.length, 1);

    // 3. Applicant B attempting replacement using docA fails closed without reaching sidecar
    await assert.rejects(
      replaceHandler(trustedEvent, {
        appId: appB,
        documentId: docA.id,
        slotId: "income_certificate",
        reaudit: false
      }),
      /owned by another applicant session/i
    );
    assert.strictEqual(replaceCalls.length, 0);

    // 4. Legitimate owner A can re-stage docA idempotently
    await addHandler(trustedEvent, { appId: appA, documentIds: [docA.id] });
    assert.strictEqual(addCalls.length, 2);

    // 5. Independent applicant B can stage its own docB
    await addHandler(trustedEvent, { appId: appB, documentIds: [docB.id] });
    assert.strictEqual(addCalls.length, 3);

    // 6. Existing packet-based workflow compatibility for unassigned docP
    const pkt = await ws.createPacket([docP.id], "generic.demo", "2026-11-13");
    assert.strictEqual(pkt.documentCount, 1);

    // 7. clearAll releases registered documents & ownership
    await ws.clearAll();
    assert.strictEqual(ws.getStoredDocument(docA.id), undefined);
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});
