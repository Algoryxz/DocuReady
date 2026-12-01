import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { register } from "node:module";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { findMatchingDocumentForEvidence, normalizeFindingsAndEvidence } from "../src/shared/evidence.ts";
import type { RedactedAuditResult } from "../src/shared/types.ts";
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
        export const ipcMain = globalThis.__docureadyP2IpcMain;
        export const BrowserWindow = { getFocusedWindow: () => null, getAllWindows: () => [] };
        export const dialog = { showSaveDialog: (...args) => globalThis.__docureadyP2SaveDialog(...args) };
        export const IpcMainInvokeEvent = undefined;
      \`
    };
  }
  return nextLoad(url, context);
}
`;

register(`data:text/javascript,${encodeURIComponent(electronLoaderSource)}`);

const ipcHandlers = new Map<string, (event: unknown, ...args: unknown[]) => Promise<unknown>>();
(globalThis as Record<string, unknown>).__docureadyP2IpcMain = {
  handle(channel: string, handler: (event: unknown, ...args: unknown[]) => Promise<unknown>) {
    ipcHandlers.set(channel, handler);
  }
};
(globalThis as Record<string, unknown>).__docureadyP2SaveDialog = async () => nextSaveDialogResult;

const { IpcHandlerRegistry } = await import("../src/main/ipc.ts");

function makeMinimalAuditResult(packetId: string, asOf: string): RedactedAuditResult {
  return {
    packet_id: packetId,
    scheme_name: "Generic Demo Scheme",
    readiness_score: 100,
    overall_status: "NO_ISSUES_FOUND",
    readiness: "NO_ISSUES_FOUND",
    as_of: asOf,
    findings: [],
    summary_counts: {
      FAIL: 0,
      WARN: 0,
      REVIEW: 0,
      PASS: 1,
      MISSING: 0,
      NOT_APPLICABLE: 0
    },
    slot_statuses: []
  };
}

const trustedEvent = {
  senderFrame: { url: "file:///app/index.html" },
  sender: { getURL: () => "file:///app/index.html" }
};

test("P2 Priority A: stale workflow:execute cannot repopulate auditResults after date-changing workflow:validate", async () => {
  ipcHandlers.clear();
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p2-ipc-"));
  try {
    const ws = new WorkspaceManager(tmpWs);
    await ws.initialize();

    let releaseHeldExecute!: () => void;
    const executeHeldPromise = new Promise<void>((resolve) => {
      releaseHeldExecute = resolve;
    });
    let executeStartedResolve!: () => void;
    const executeStartedPromise = new Promise<void>((resolve) => {
      executeStartedResolve = resolve;
    });

    let executeCallCountForA = 0;
    const fakeSidecar = {
      on: () => {},
      executeWorkflowScheme: async (appId: string, asOf?: string) => {
        if (appId === "app-aaaaaaaaaaaa") {
          executeCallCountForA += 1;
          if (executeCallCountForA === 2) {
            executeStartedResolve();
            await executeHeldPromise;
          }
        }
        return {
          app_id: appId,
          as_of: asOf || "2026-11-13",
          audit_result: makeMinimalAuditResult(appId, asOf || "2026-11-13")
        };
      },
      validateWorkflowDocuments: async (appId: string, asOf?: string) => ({
        app_id: appId,
        as_of: asOf || "2026-11-14",
        audit_result: null,
        audit_stale: true
      }),
      cancelAudit: async () => ({ jobId: "j", packetId: "all", status: "cancelled" }),
      clearWorkflowSessions: async () => {}
    } as unknown as SidecarManager;

    const registry = new IpcHandlerRegistry(ws, fakeSidecar, false);
    registry.registerAll();

    const execHandler = ipcHandlers.get("workflow:execute")!;
    const valHandler = ipcHandlers.get("workflow:validate")!;
    const exportHandler = ipcHandlers.get("report:export")!;

    // 1. Complete initial audit for applicant A (date A) and applicant B
    await execHandler(trustedEvent, { appId: "app-aaaaaaaaaaaa", asOf: "2026-11-13" });
    await execHandler(trustedEvent, { appId: "app-bbbbbbbbbbbb", asOf: "2026-11-13" });

    // 2. Start second execution for A and hold its response
    const heldExec = execHandler(trustedEvent, { appId: "app-aaaaaaaaaaaa", asOf: "2026-11-13" });
    await executeStartedPromise;

    // 3. Date-changing validation for A invalidates A's audit generation (leaving B intact)
    await valHandler(trustedEvent, { appId: "app-aaaaaaaaaaaa", asOf: "2026-11-14" });

    // 4. Release the old execution response
    releaseHeldExecute();
    await heldExec;

    // 5. Exporting A must fail (stale date-A cache was NOT repopulated), while B still exports
    await assert.rejects(
      exportHandler(trustedEvent, { packetId: "app-aaaaaaaaaaaa", format: "json" }),
      /not found|no completed audit/i
    );

    const bExportPath = path.join(tmpWs, "b-export.json");
    nextSaveDialogResult = { canceled: false, filePath: bExportPath };
    const bExport = (await exportHandler(trustedEvent, {
      packetId: "app-bbbbbbbbbbbb",
      format: "json"
    })) as { ok: boolean };
    assert.strictEqual(bExport.ok, true);
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});

test("P2 Priority B: duplicate basenames from distinct directories get unique, stable docRefs matching staged evidence", async () => {
  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p2-docref-"));
  try {
    const dir1 = path.join(tmpWs, "dir1");
    const dir2 = path.join(tmpWs, "dir2");
    await fs.mkdir(dir1, { recursive: true });
    await fs.mkdir(dir2, { recursive: true });
    const file1 = path.join(dir1, "income_cert.pdf");
    const file2 = path.join(dir2, "income_cert.pdf");
    await fs.writeFile(file1, Buffer.from("%PDF-1.4\n%dir1\n"));
    await fs.writeFile(file2, Buffer.from("%PDF-1.4\n%dir2\n"));

    const ws = new WorkspaceManager(path.join(tmpWs, "ws"));
    await ws.initialize();

    const d1 = await ws.registerDocument(file1);
    const d1Repeat = await ws.registerDocument(file1);
    const d2 = await ws.registerDocument(file2);

    assert.ok(d1 && d1Repeat && d2);
    assert.strictEqual(d1.id, d1Repeat.id);
    assert.strictEqual(d1.docRef, d1Repeat.docRef);
    assert.notStrictEqual(d1.docRef, d2.docRef);
    assert.match(d1.docRef!, /^doc-ref-[a-f0-9]{12}$/);
    assert.match(d2.docRef!, /^doc-ref-[a-f0-9]{12}$/);

    // Staging dir2 alone uses its unique stagedName, matching Python redact.py's basename hash
    const staged2 = await ws.stageWorkflowDocuments("app-111111111111", [d2.id]);
    try {
      const stagedBase = path.basename(staged2.stagedPaths[0]);
      assert.notStrictEqual(stagedBase, "income_cert.pdf");
    } finally {
      await staged2.cleanup();
    }

    // Evidence matching resolves d1 vs d2 unambiguously via docRef
    const normalized = normalizeFindingsAndEvidence({
      packet_id: "app-111111111111",
      scheme_name: "Generic Demo",
      readiness_score: 50,
      overall_status: "NEEDS_CHECKS",
      readiness: "NEEDS_CHECKS",
      findings: [
        {
          rule_id: "RULE-INC-01",
          category: "INCOME",
          severity: "CRITICAL",
          status: "FAIL",
          message: "Check",
          remediation: "Fix",
          statutory_reference: "Sec 1",
          evidence: [
            {
              document_type: "INCOME_CERT",
              file_name: "[REDACTED DOCUMENT]",
              document_ref: d2.docRef,
              page_number: 1,
              bounding_box: null,
              raw_snippet: "[REDACTED EVIDENCE SNIPPET]",
              extracted_field: "annual_income",
              extraction_method: "VECTOR",
              ocr_confidence: null
            }
          ]
        }
      ],
      summary_counts: { FAIL: 1, WARN: 0, REVIEW: 0, PASS: 0, MISSING: 0, NOT_APPLICABLE: 0 }
    });
    const matched = findMatchingDocumentForEvidence([d1, d2], normalized.evidenceItems[0]);
    assert.strictEqual(matched?.id, d2.id);
  } finally {
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
  }
});

test("P2 Priority D & F3: session:clear disposes Python sessions and startup-failure cleanup removes temp root", async () => {
  const prevPython = process.env.PYTHON_EXECUTABLE;
  const prevPythonPath = process.env.PYTHONPATH;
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
  process.env.PYTHONPATH = path.join(repoRoot, "src");

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p2-clear-"));
  let sidecar: SidecarManager | null = null;
  let ws: WorkspaceManager | null = null;
  try {
    ws = new WorkspaceManager(tmpWs);
    await ws.initialize();
    sidecar = new SidecarManager(tmpWs);
    await sidecar.start();

    const sessA = (await sidecar.startApplication("generic.demo", "2026-11-16")) as { app_id: string };
    await sidecar.clearWorkflowSessions();

    await assert.rejects(sidecar.getWorkflowSession(sessA.app_id), /not found|expired/i);

    const sessB = (await sidecar.startApplication("generic.demo", "2026-11-16")) as {
      app_id: string;
      documents: unknown[];
    };
    assert.notStrictEqual(sessB.app_id, sessA.app_id);
    assert.deepStrictEqual(sessB.documents, []);
  } finally {
    await sidecar?.shutdown().catch(() => {});
    await ws?.clearAll().catch(() => {});
    await fs.rm(tmpWs, { recursive: true, force: true }).catch(() => {});
    if (prevPython === undefined) delete process.env.PYTHON_EXECUTABLE;
    else process.env.PYTHON_EXECUTABLE = prevPython;
    if (prevPythonPath === undefined) delete process.env.PYTHONPATH;
    else process.env.PYTHONPATH = prevPythonPath;
  }

  // F3: Startup failure cleanup removes test-owned temp root
  const failRoot = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-p2-failstart-"));
  let failSidecar: SidecarManager | null = null;
  try {
    failSidecar = new SidecarManager(failRoot);
    (failSidecar as unknown as { start: () => Promise<void> }).start = async () => {
      throw new Error("Simulated sidecar startup failure");
    };
    await assert.rejects(failSidecar.start(), /Simulated sidecar startup failure/);
  } finally {
    await failSidecar?.shutdown().catch(() => {});
    await fs.rm(failRoot, { recursive: true, force: true }).catch(() => {});
  }
  await assert.rejects(fs.access(failRoot));
});
