import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import { PassThrough, Writable } from "node:stream";
import test from "node:test";
import { fileURLToPath } from "node:url";
import {
  ReplacementOutcomeError,
  SidecarManager,
  UnconfirmedWorkflowUploadError
} from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const electronLoaderSource = `
export async function load(url, context, nextLoad) {
  if (url.endsWith("/node_modules/electron/index.js")) {
    return {
      format: "module",
      shortCircuit: true,
      source: \`
        export const ipcMain = globalThis.__docureadyP83IpcMain;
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
(globalThis as Record<string, unknown>).__docureadyP83IpcMain = {
  handle(channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) {
    ipcHandlers.set(channel, handler);
  }
};

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");

const trustedEvent = {
  senderFrame: { url: "file:///app/index.html" },
  sender: { getURL: () => "file:///app/index.html" }
};

interface FakeChild extends EventEmitter {
  stdin: Writable;
  stdout: PassThrough;
  stderr: PassThrough;
  killed: boolean;
  kill: (signal?: string) => boolean;
}

function attachFakeChild(sidecar: SidecarManager): {
  child: FakeChild;
  requests: Array<{ id: string; method: string; params: Record<string, unknown> }>;
  waitForRequest: () => Promise<{ id: string; method: string; params: Record<string, unknown> }>;
} {
  const requests: Array<{ id: string; method: string; params: Record<string, unknown> }> = [];
  let cursor = 0;
  let pendingResolver: ((req: { id: string; method: string; params: Record<string, unknown> }) => void) | null = null;

  const child = new EventEmitter() as FakeChild;
  child.killed = false;
  child.stdout = new PassThrough();
  child.stderr = new PassThrough();
  child.stdin = new Writable({
    write(chunk, _encoding, callback) {
      const lines = chunk.toString("utf-8").split("\n").filter(Boolean);
      for (const line of lines) {
        const parsed = JSON.parse(line) as { id: string; method: string; params: Record<string, unknown> };
        requests.push(parsed);
        if (pendingResolver) {
          cursor += 1;
          const resolve = pendingResolver;
          pendingResolver = null;
          resolve(parsed);
        }
      }
      callback();
    }
  });
  child.kill = () => {
    child.killed = true;
    return true;
  };

  // Wire SidecarManager internals deterministically without spawning a real OS process
  const s = sidecar as unknown as {
    child: FakeChild | null;
    handleStdoutLine: (line: string) => void;
    rejectAllPending: (err: Error, options?: { childExited?: boolean }) => void;
    settleLateRequests: (reason: "replied" | "exited") => void;
    isShuttingDown: boolean;
  };
  s.child = child;
  let buffer = "";
  child.stdout.on("data", (chunk: Buffer) => {
    buffer += chunk.toString("utf-8");
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      s.handleStdoutLine(line);
    }
  });
  child.on("error", (err: Error) => {
    s.rejectAllPending(new Error(`Sidecar process error: ${err.message}`), { childExited: false });
  });
  child.on("exit", (code: number | null, signal: string | null) => {
    const isCurrentChild = s.child === child;
    if (isCurrentChild) {
      s.child = null;
    }
    if (isCurrentChild) {
      if (!s.isShuttingDown) {
        const exitErr = new Error(`Sidecar process exited unexpectedly (code: ${code}, signal: ${signal})`);
        s.rejectAllPending(exitErr, { childExited: true });
        sidecar.emit("sidecar-exited", exitErr);
      } else {
        s.settleLateRequests("exited");
      }
    }
  });

  return {
    child,
    requests,
    waitForRequest: () =>
      new Promise((resolve) => {
        if (cursor < requests.length) {
          resolve(requests[cursor++]);
        } else {
          pendingResolver = resolve;
        }
      })
  };
}

async function waitForRemoved(targetPath: string): Promise<void> {
  for (let i = 0; i < 1000; i += 1) {
    if (!(await pathExists(targetPath))) {
      return;
    }
    await new Promise<void>((resolve) => setImmediate(resolve));
  }
}

async function pathExists(targetPath: string): Promise<boolean> {
  try {
    await fs.access(targetPath);
    return true;
  } catch {
    return false;
  }
}

test("P8.3: child error without exit preserves staged files & reservations until late worker reply", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p83-err-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();
  const srcFile = path.join(tmpWs, "doc1.pdf");
  await fs.writeFile(srcFile, "%PDF-1.4\n%doc1\n");
  const doc1 = await ws.registerDocument(srcFile);
  assert.ok(doc1);

  const sidecar = new SidecarManager(path.join(tmpWs, "ws"));
  let sidecarExitedCount = 0;
  sidecar.on("sidecar-exited", () => {
    sidecarExitedCount += 1;
  });

  ipcHandlers.clear();
  new IpcHandlerRegistry(ws, sidecar, false).registerAll();

  const { child, waitForRequest } = attachFakeChild(sidecar);
  const addDocsHandler = ipcHandlers.get("workflow:add-documents");
  assert.ok(addDocsHandler);

  const appA = "app-aaaaaaaaaaaa";
  const appB = "app-bbbbbbbbbbbb";

  const reqPromise = waitForRequest();
  const callPromise = addDocsHandler(trustedEvent, { appId: appA, documentIds: [doc1.id] });
  const dispatchedReq = await reqPromise;
  const stagedPaths = dispatchedReq.params.file_paths as string[];
  assert.equal(stagedPaths.length, 1);
  const stagedFile = stagedPaths[0];
  const stagingDir = path.dirname(stagedFile);
  assert.equal(await pathExists(stagedFile), true);

  // Emit child error WITHOUT confirmed exit
  child.emit("error", new Error("EPERM kill failed"));

  await assert.rejects(callPromise, (err) => err instanceof UnconfirmedWorkflowUploadError);
  assert.equal(sidecarExitedCount, 0, "sidecar-exited must not fire on child error without exit");
  assert.equal(await pathExists(stagedFile), true, "staged file must survive while worker may still read it");

  // Reservation must still block appB
  await assert.rejects(
    ws.stageWorkflowDocuments(appB, [doc1.id]),
    /owned by another applicant session/i
  );

  // Now simulate the live worker sending its terminal reply
  child.stdout.write(
    JSON.stringify({
      protocol: 1,
      id: dispatchedReq.id,
      ok: true,
      result: { session: { app_id: appA }, upload: { accepted: [] } }
    }) + "\n"
  );
  await waitForRemoved(stagingDir);

  assert.equal(await pathExists(stagingDir), false, "staging dir must be cleaned once worker replies");
  // Reservation remains until reconciled or confirmed sidecar exit
  await assert.rejects(
    ws.stageWorkflowDocuments(appB, [doc1.id]),
    /owned by another applicant session/i
  );
});

test("P8.3: replacement OUTCOME_UNKNOWN keeps staged file across child error and cleans on confirmed exit", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p83-exit-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();
  const srcFile = path.join(tmpWs, "doc2.pdf");
  await fs.writeFile(srcFile, "%PDF-1.4\n%doc2\n");
  const doc2 = await ws.registerDocument(srcFile);
  assert.ok(doc2);

  const sidecar = new SidecarManager(path.join(tmpWs, "ws"));
  let sidecarExitedCount = 0;
  sidecar.on("sidecar-exited", () => {
    sidecarExitedCount += 1;
  });

  ipcHandlers.clear();
  new IpcHandlerRegistry(ws, sidecar, false).registerAll();

  const { child, waitForRequest } = attachFakeChild(sidecar);
  const replaceHandler = ipcHandlers.get("workflow:replace-document");
  assert.ok(replaceHandler);

  const appA = "app-111111111111";
  const appB = "app-222222222222";

  const reqPromise = waitForRequest();
  const callPromise = replaceHandler(trustedEvent, {
    appId: appA,
    documentId: doc2.id,
    slotId: "income_certificate",
    reaudit: false
  });
  const dispatchedReq = await reqPromise;
  const stagedFile = dispatchedReq.params.file_path as string;
  const stagingDir = path.dirname(stagedFile);
  assert.equal(await pathExists(stagedFile), true);

  // Child error without exit: staged file and reservation must both survive
  child.emit("error", new Error("transient pipe error"));
  await assert.rejects(
    callPromise,
    (err) => err instanceof ReplacementOutcomeError && err.outcome === "OUTCOME_UNKNOWN"
  );
  assert.equal(sidecarExitedCount, 0);
  assert.equal(await pathExists(stagedFile), true);
  await assert.rejects(
    ws.stageWorkflowDocuments(appB, [doc2.id]),
    /owned by another applicant session/i
  );

  // Confirmed child exit: sidecar-exited fires, staged files cleaned, pending reservations released
  child.emit("exit", 1, null);
  await waitForRemoved(stagingDir);

  assert.equal(sidecarExitedCount, 1);
  assert.equal(await pathExists(stagingDir), false, "staging dir must be cleaned on confirmed child exit");
  const appBStaged = await ws.stageWorkflowDocuments(appB, [doc2.id]);
  assert.equal(appBStaged.stagedDocIds[0], doc2.id);
  await appBStaged.cleanup();
});

test("P8.3: REJECTED_BEFORE_COMMIT vs COMMITTED_REAUDIT_FAILED reservation and staging cleanup", async (t) => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p83-outcomes-"));
  t.after(() => fs.rm(tmpWs, { recursive: true, force: true }));

  const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
  await ws.initialize();
  const f1 = path.join(tmpWs, "r1.pdf");
  const f2 = path.join(tmpWs, "r2.pdf");
  await fs.writeFile(f1, "%PDF-1.4\n%r1\n");
  await fs.writeFile(f2, "%PDF-1.4\n%r2\n");
  const docRejected = await ws.registerDocument(f1);
  const docCommitted = await ws.registerDocument(f2);
  assert.ok(docRejected && docCommitted);

  const sidecar = new SidecarManager(path.join(tmpWs, "ws"));
  ipcHandlers.clear();
  new IpcHandlerRegistry(ws, sidecar, false).registerAll();

  const { child, waitForRequest } = attachFakeChild(sidecar);
  const replaceHandler = ipcHandlers.get("workflow:replace-document");
  assert.ok(replaceHandler);

  const appA = "app-aaaaaaaaaaaa";
  const appB = "app-bbbbbbbbbbbb";

  // 1. REJECTED_BEFORE_COMMIT releases reservation and removes staged dir immediately
  const req1Promise = waitForRequest();
  const call1 = replaceHandler(trustedEvent, {
    appId: appA,
    documentId: docRejected.id,
    slotId: "slot_a",
    reaudit: true
  });
  const req1 = await req1Promise;
  const dir1 = path.dirname(req1.params.file_path as string);
  child.stdout.write(
    JSON.stringify({
      protocol: 1,
      id: req1.id,
      ok: false,
      error: {
        code: "SLOT_NOT_FOUND",
        message: "Unknown slot",
        details: { replacement_outcome: "REJECTED_BEFORE_COMMIT", committed: false }
      }
    }) + "\n"
  );
  await assert.rejects(
    call1,
    (err) => err instanceof ReplacementOutcomeError && err.outcome === "REJECTED_BEFORE_COMMIT"
  );
  assert.equal(await pathExists(dir1), false);
  const bStage = await ws.stageWorkflowDocuments(appB, [docRejected.id]);
  await bStage.cleanup();

  // 2. COMMITTED_REAUDIT_FAILED commits ownership to appA and removes staged dir immediately
  const req2Promise = waitForRequest();
  const call2 = replaceHandler(trustedEvent, {
    appId: appA,
    documentId: docCommitted.id,
    slotId: "slot_b",
    reaudit: true
  });
  const req2 = await req2Promise;
  const dir2 = path.dirname(req2.params.file_path as string);
  child.stdout.write(
    JSON.stringify({
      protocol: 1,
      id: req2.id,
      ok: false,
      error: {
        code: "AUDIT_FAILED",
        message: "Re-audit failed",
        details: { replacement_outcome: "COMMITTED_REAUDIT_FAILED", committed: true }
      }
    }) + "\n"
  );
  await assert.rejects(
    call2,
    (err) => err instanceof ReplacementOutcomeError && err.outcome === "COMMITTED_REAUDIT_FAILED"
  );
  assert.equal(await pathExists(dir2), false);
  await assert.rejects(
    ws.stageWorkflowDocuments(appB, [docCommitted.id]),
    /owned by another applicant session/i
  );
});
