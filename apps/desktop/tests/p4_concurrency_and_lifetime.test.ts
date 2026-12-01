import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { findMatchingDocumentForEvidence } from "../src/shared/evidence.ts";
import type { RedactedAuditResult } from "../src/shared/types.ts";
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
        export const ipcMain = globalThis.__docureadyP4IpcMain;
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
(globalThis as Record<string, unknown>).__docureadyP4IpcMain = {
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

test("P4 Priority A1-A4: dispatch-order generations, same-date validate, NO_ACTIVE_AUDIT cancel, and session:clear propagation", async () => {
  ipcHandlers.clear();
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p4-ipc-"));
  try {
    const file1 = path.join(tmpWs, "income_cert.pdf");
    await fs.writeFile(file1, Buffer.from("%PDF-1.4\n%1\n"));

    const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
    await ws.initialize();
    const d1 = await ws.registerDocument(file1);
    assert.ok(d1);

    // Pause staging on the first stageWorkflowDocuments call to test A1 dispatch ordering
    let releaseStaging!: () => void;
    const stagingGate = new Promise<void>((r) => {
      releaseStaging = r;
    });
    let stagingEntered!: () => void;
    const stagingEnteredPromise = new Promise<void>((r) => {
      stagingEntered = r;
    });
    const origStage = ws.stageWorkflowDocuments.bind(ws);
    let stageOnce = true;
    ws.stageWorkflowDocuments = async (appId: string, docIds: string[]) => {
      if (stageOnce) {
        stageOnce = false;
        stagingEntered();
        await stagingGate;
      }
      return origStage(appId, docIds);
    };

    let releaseExec!: () => void;
    const execGate = new Promise<void>((r) => {
      releaseExec = r;
    });
    let execStarted!: () => void;
    const execStartedPromise = new Promise<void>((r) => {
      execStarted = r;
    });

    let execCount = 0;
    let shouldFailClear = false;
    let sidecarRunning = true;

    const fakeSidecar = {
      on: () => {},
      isRunning: () => sidecarRunning,
      addWorkflowDocuments: async (appId: string) => ({
        session: { app_id: appId, audit_result: null },
        upload: { accepted: ["income_cert.pdf"], rejected: [] }
      }),
      validateWorkflowDocuments: async (appId: string, asOf?: string) => ({
        app_id: appId,
        as_of: asOf || "2026-11-13",
        audit_result: asOf === "2026-11-14" ? null : makeAudit(appId, asOf || "2026-11-13"),
        audit_stale: asOf === "2026-11-14"
      }),
      executeWorkflowScheme: async (appId: string, asOf?: string) => {
        execCount += 1;
        if (execCount === 2) {
          execStarted();
          await execGate;
        }
        return { app_id: appId, as_of: asOf || "2026-11-13", audit_result: makeAudit(appId, asOf || "2026-11-13") };
      },
      cancelAudit: async (targetId: string) => ({
        jobId: `job-${targetId}`,
        packetId: targetId,
        status: "failed" as const,
        error: { code: "NO_ACTIVE_AUDIT", message: "No active audit." }
      }),
      clearWorkflowSessions: async () => {
        if (shouldFailClear) {
          throw new Error("Locked applicant file");
        }
      }
    } as unknown as SidecarManager;

    const registry = new IpcHandlerRegistry(ws, fakeSidecar, false);
    registry.registerAll();

    const addHandler = ipcHandlers.get("workflow:add-documents")!;
    const valHandler = ipcHandlers.get("workflow:validate")!;
    const execHandler = ipcHandlers.get("workflow:execute")!;
    const cancelHandler = ipcHandlers.get("audit:cancel")!;
    const clearHandler = ipcHandlers.get("session:clear")!;
    const exportHandler = ipcHandlers.get("report:export")!;

    const appA = "app-aaaaaaaaaaaa";

    // A2: Execute for 2026-11-13, then same-date validate preserves exportability
    await execHandler(trustedEvent, { appId: appA, asOf: "2026-11-13" });
    await valHandler(trustedEvent, { appId: appA, asOf: "2026-11-13" });
    // Export won't throw "No completed audit" (will fail only on saveDialog canceled -> ok:false)
    const sameDateExp = (await exportHandler(trustedEvent, { packetId: appA, format: "json" })) as { ok: boolean };
    assert.strictEqual(sameDateExp.ok, false);

    // A3: NO_ACTIVE_AUDIT cancel must NOT wipe completed auditResults
    const noActive = (await cancelHandler(trustedEvent, appA)) as { status: string; error?: { code: string } };
    assert.strictEqual(noActive.status, "failed");
    assert.strictEqual(noActive.error?.code, "NO_ACTIVE_AUDIT");
    const afterCancelExp = (await exportHandler(trustedEvent, { packetId: appA, format: "json" })) as { ok: boolean };
    assert.strictEqual(afterCancelExp.ok, false);

    // A1: Start upload (pauses in staging) -> start execute (dispatches first) -> finish upload -> release execute
    const addPromise = addHandler(trustedEvent, { appId: appA, documentIds: [d1.id] });
    await stagingEnteredPromise;
    const heldExec = execHandler(trustedEvent, { appId: appA, asOf: "2026-11-13" });
    await execStartedPromise;
    releaseStaging();
    const addRes = (await addPromise) as { acceptedDocumentIds?: string[] };
    assert.deepStrictEqual(addRes.acceptedDocumentIds, [d1.id]);
    releaseExec();
    await heldExec;

    // Outdated execute must NOT repopulate export cache after add-documents dispatched
    await assert.rejects(
      exportHandler(trustedEvent, { packetId: appA, format: "json" }),
      /not found|no completed audit/i
    );

    // A4: session:clear propagates disposal failure without wiping desktop state
    shouldFailClear = true;
    await assert.rejects(clearHandler(trustedEvent), /Locked applicant file/);
    assert.ok(ws.getStoredDocument(d1.id));

    // A4: session:clear succeeds when sidecar is not running
    sidecarRunning = false;
    const cleared = (await clearHandler(trustedEvent)) as { ok: boolean };
    assert.strictEqual(cleared.ok, true);
    assert.strictEqual(ws.getStoredDocument(d1.id), undefined);
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});

test("P4 Priority C1-C2 & D3: preflight before mkdir, reservation-safe rollback, and createPacket uses stagedName", async () => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p4-ws-"));
  try {
    const dir1 = path.join(tmpWs, "d1");
    const dir2 = path.join(tmpWs, "d2");
    await fs.mkdir(dir1, { recursive: true });
    await fs.mkdir(dir2, { recursive: true });
    const f1 = path.join(dir1, "income_cert.pdf");
    const f2 = path.join(dir2, "income_cert.pdf");
    await fs.writeFile(f1, Buffer.from("%PDF-1.4\n%1\n"));
    await fs.writeFile(f2, Buffer.from("%PDF-1.4\n%2\n"));

    const wsRoot = path.join(tmpWs, "ws");
    const ws = new WorkspaceManager(wsRoot);
    await ws.initialize();

    const doc1 = await ws.registerDocument(f1);
    const doc2 = await ws.registerDocument(f2);
    assert.ok(doc1 && doc2);

    // C1: Unknown docId must NOT create any wf-stage-* directory
    await assert.rejects(ws.stageWorkflowDocuments("app-aaaaaaaaaaaa", ["doc-missing"]), /not found/i);
    const entriesAfterErr = await fs.readdir(wsRoot);
    assert.strictEqual(entriesAfterErr.some((n) => n.startsWith("wf-stage-")), false);

    // C2 Order 1: Call A fails & rolls back BEFORE Call B commits -> Call B's claim survives
    const f1b = path.join(dir1, "caste_cert.pdf");
    await fs.writeFile(f1b, Buffer.from("%PDF-1.4\n%1b\n"));
    const doc1b = await ws.registerDocument(f1b);
    assert.ok(doc1b);

    const fBad = path.join(tmpWs, "bad_later.pdf");
    await fs.writeFile(fBad, Buffer.from("%PDF-1.4\n%bad\n"));
    const docBad = await ws.registerDocument(fBad);
    assert.ok(docBad);
    // Delete fBad from disk so Call A fails during realpath/copy AFTER claiming doc1/doc1b
    await fs.unlink(fBad);

    const callAOrder1 = ws
      .stageWorkflowDocuments("app-aaaaaaaaaaaa", [doc1b.id, docBad.id])
      .then(
        () => ({ ok: true as const }),
        (err: unknown) => ({ ok: false as const, err })
      );
    const stagedB1 = await ws.stageWorkflowDocuments("app-aaaaaaaaaaaa", [doc1b.id]);
    const outA1 = await callAOrder1; // A fails and rolls back BEFORE B commits
    assert.strictEqual(outA1.ok, false);
    stagedB1.commit([doc1b.id]);
    await stagedB1.cleanup();
    await assert.rejects(
      ws.stageWorkflowDocuments("app-bbbbbbbbbbbb", [doc1b.id]),
      /owned by another applicant session/i
    );

    // C2 Order 2: Call B commits BEFORE Call A fails & rolls back -> Call B's ownership survives
    const callAResult = ws
      .stageWorkflowDocuments("app-aaaaaaaaaaaa", [doc1.id, docBad.id])
      .then(
        () => ({ ok: true as const }),
        (err: unknown) => ({ ok: false as const, err })
      );
    const stagedB = await ws.stageWorkflowDocuments("app-aaaaaaaaaaaa", [doc1.id]);
    stagedB.commit([doc1.id]);
    await stagedB.cleanup();
    const resA = await callAResult;
    assert.strictEqual(resA.ok, false);

    // Foreign applicant B must still be blocked from claiming doc1 (Call A's rollback did NOT release B's claim)
    await assert.rejects(
      ws.stageWorkflowDocuments("app-bbbbbbbbbbbb", [doc1.id]),
      /owned by another applicant session/i
    );

    // D3: Standalone packet containing ONLY doc2 writes under stagedName and matches doc2.docRef
    const pkt = await ws.createPacket([doc2.id], "generic.demo", "2026-11-13");
    const storedPkt = ws.getStoredPacket(pkt.packetId);
    assert.ok(storedPkt);
    const pktFiles = await fs.readdir(storedPkt.workspaceDir);
    assert.strictEqual(pktFiles.length, 1);
    assert.notStrictEqual(pktFiles[0], "income_cert.pdf");
    const matched = findMatchingDocumentForEvidence([doc1, doc2], {
      documentType: "INCOME_CERT",
      fileName: "[REDACTED DOCUMENT]",
      documentRef: doc2.docRef
    });
    assert.strictEqual(matched?.id, doc2.id);
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});

test("P4 Priority B2: cancelAudit waits for Python terminal response before staged replacement cleanup", async () => {
  const prevPython = process.env.PYTHON_EXECUTABLE;
  const venvPy = path.join(repoRoot, ".venv", "Scripts", "python.exe");
  const siblingVenvPy = path.resolve(repoRoot, "../DocuReady/.venv/Scripts/python.exe");
  for (const cand of [venvPy, siblingVenvPy]) {
    try {
      await fs.access(cand);
      process.env.PYTHON_EXECUTABLE = cand;
      break;
    } catch {
      // continue
    }
  }

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p4-b2-"));
  let sidecar: SidecarManager | null = null;
  let ws: WorkspaceManager | null = null;
  try {
    const mockSidecarPath = path.join(tmpWs, "mock_held_sidecar.py");
    await fs.writeFile(
      mockSidecarPath,
      [
        "import json, sys",
        "held_rep_id = None",
        "for line in sys.stdin:",
        "    line = line.strip()",
        "    if not line:",
        "        continue",
        "    req = json.loads(line)",
        "    rid = req.get('id')",
        "    method = req.get('method')",
        "    if method == 'workflow_replace_document':",
        "        held_rep_id = rid",
        "        continue",
        "    if method == 'cancel_audit':",
        "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'cancelled': True}}), flush=True)",
        "        continue",
        "    if method == 'release_held_reply':",
        "        if held_rep_id is not None:",
        "            print(json.dumps({'protocol': 1, 'id': held_rep_id, 'ok': False, 'error': {'code': 'AUDIT_CANCELLED', 'message': 'Cancelled'}}), flush=True)",
        "            held_rep_id = None",
        "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'released': True}}), flush=True)",
        "        continue",
        "    if method == 'shutdown':",
        "        print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {'shutdown': True}}), flush=True)",
        "        break",
        "    print(json.dumps({'protocol': 1, 'id': rid, 'ok': True, 'result': {}}), flush=True)",
      ].join("\n"),
      "utf-8"
    );

    ws = new WorkspaceManager(tmpWs);
    await ws.initialize();
    sidecar = new SidecarManager(tmpWs, mockSidecarPath);
    await sidecar.start();

    const pktDir = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
    const repDoc = await ws.registerDocument(path.join(pktDir, "income_cert.pdf"));
    assert.ok(repDoc);
    const appId = "app-112233445566";
    const repStaged = await ws.stageWorkflowDocuments(appId, [repDoc.id]);
    let cleanedUp = false;
    let repSettled = false;
    const repPromise = sidecar
      .replaceWorkflowDocument(appId, repStaged.stagedPaths[0], {
        slotId: "income_certificate",
        reaudit: true
      })
      .finally(async () => {
        await repStaged.cleanup();
        cleanedUp = true;
      });
    const repHandled = repPromise.then(
      () => {
        repSettled = true;
        return { ok: true };
      },
      (err: unknown) => {
        repSettled = true;
        return { ok: false, err };
      }
    );

    const cancelAckBarrier = new Promise<void>((resolve) => {
      sidecar!.once("cancel-acknowledged", () => resolve());
    });
    const cancelPromise = sidecar.cancelAudit(appId);
    // Wait on the observable SidecarManager acknowledgment barrier while terminal reply is held
    await cancelAckBarrier;
    assert.strictEqual(repSettled, false);
    assert.strictEqual(cleanedUp, false);
    await fs.access(repStaged.stagedPaths[0]);

    await sidecar.sendRequest("release_held_reply", {});
    const cancelRes = await cancelPromise;
    assert.strictEqual(cancelRes.status, "cancelled");
    const repOutcome = await repHandled;
    assert.strictEqual(repOutcome.ok, false);
    assert.strictEqual(cleanedUp, true);
  } finally {
    await sidecar?.shutdown().catch(() => {});
    await ws?.clearAll().catch(() => {});
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
    if (prevPython === undefined) delete process.env.PYTHON_EXECUTABLE;
    else process.env.PYTHON_EXECUTABLE = prevPython;
  }
});
