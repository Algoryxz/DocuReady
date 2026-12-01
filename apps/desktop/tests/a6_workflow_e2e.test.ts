import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { SidecarManager } from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";
import type { ApplicantSessionState, WorkflowUploadResponse } from "../src/shared/types.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Connected WorkspaceManager -> SidecarManager -> Python sidecar -> ApplicantWorkflowManager -> PackExecutionEngine
// integration test. Invokes SidecarManager directly (does not execute React renderer, preload API, or Electron ipcMain).
test("A6 Connected Workflow Integration (WorkspaceManager -> SidecarManager -> Python Sidecar -> ApplicantWorkflowManager) and SESSION_EXPIRED on Restart", async () => {
  const repoRoot = path.resolve(__dirname, "../../..");
  const synthPacketDir = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
  const testAsOf = "2026-11-16";

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-a6-e2e-"));
  const workspace = new WorkspaceManager(tmpWs);
  await workspace.initialize();
  const sidecar = new SidecarManager(tmpWs);
  await sidecar.start();

  try {
    // 1. Start application with supported scheme
    const started = (await sidecar.startApplication("odisha.subhadra", testAsOf)) as ApplicantSessionState;
    assert.match(started.app_id, /^app-[a-f0-9]{12}$/);
    assert.strictEqual(started.scheme_id, "odisha.subhadra");
    assert.strictEqual(started.stage, "SCHEME_SELECTED");

    await assert.rejects(() => sidecar.startApplication("unsupported_scheme_xyz", testAsOf));

    // 2. Select scheme (switch to generic.demo; unsupported scheme fails closed)
    const selected = (await sidecar.selectScheme(started.app_id, "generic.demo")) as ApplicantSessionState;
    assert.strictEqual(selected.app_id, started.app_id);
    assert.strictEqual(selected.scheme_id, "generic.demo");
    assert.strictEqual(selected.stage, "SCHEME_SELECTED");

    await assert.rejects(() => sidecar.selectScheme(started.app_id, "unsupported_scheme_xyz"));

    // 3. Register and securely stage documents inside managed workspace
    const files = (await fs.readdir(synthPacketDir)).filter((f) => f.endsWith(".pdf"));
    const docIds: string[] = [];
    for (const f of files) {
      const reg = await workspace.registerDocument(path.join(synthPacketDir, f));
      assert.ok(reg);
      docIds.push(reg.id);
    }
    assert.ok(docIds.length >= 5);

    // Reject malformed appId at WorkspaceManager boundary
    await assert.rejects(() => workspace.stageWorkflowDocuments("invalid-app-id", docIds));

    // Reject arbitrary outside path at sidecar _workspace_file_path boundary
    await assert.rejects(
      () => sidecar.addWorkflowDocuments(started.app_id, [path.join(synthPacketDir, "application_form.pdf")]),
      /outside the managed workspace|could not be completed/i
    );

    const staged = await workspace.stageWorkflowDocuments(started.app_id, docIds);
    let uploadRes: WorkflowUploadResponse;
    try {
      uploadRes = (await sidecar.addWorkflowDocuments(
        started.app_id,
        staged.stagedPaths
      )) as WorkflowUploadResponse;
    } finally {
      await staged.cleanup();
    }

    // Confirm temporary staging dir was cleaned up
    const stagingExists = await fs.stat(staged.stagingDir).then(() => true).catch(() => false);
    assert.strictEqual(stagingExists, false);
    assert.strictEqual(uploadRes.upload.accepted.length, docIds.length);
    assert.strictEqual(uploadRes.upload.rejected.length, 0);
    assert.strictEqual(uploadRes.session.stage, "READY_FOR_VALIDATION");

    // 4. Validate staged documents
    const validated = (await sidecar.validateWorkflowDocuments(started.app_id)) as ApplicantSessionState;
    assert.ok(validated.slot_statuses.length > 0);
    assert.ok(validated.stage === "VALIDATED" || validated.stage === "REVIEW_REQUIRED");

    // 5. Execute scheme via PackExecutionEngine
    const executed = (await sidecar.executeWorkflowScheme(started.app_id)) as ApplicantSessionState;
    assert.ok(executed.audit_result);
    assert.strictEqual(executed.audit_result.scheme_name, "generic.demo");
    assert.strictEqual(executed.audit_result.overall_status, "NEEDS_CHECKS");
    assert.strictEqual(executed.audit_result.readiness_score, 70);
    assert.strictEqual(executed.stage, "REVIEW_REQUIRED");

    // 6. Retrieve session while sidecar is alive
    const retrieved = (await sidecar.getWorkflowSession(started.app_id)) as ApplicantSessionState;
    assert.strictEqual(retrieved.app_id, started.app_id);
    assert.strictEqual(retrieved.scheme_id, "generic.demo");
    assert.strictEqual(retrieved.staged_documents.length, docIds.length);
    assert.ok(retrieved.audit_result);
    assert.strictEqual(retrieved.audit_result.overall_status, "NEEDS_CHECKS");

    // 7. Restart sidecar -> verify SESSION_EXPIRED (no stale in-memory session returned)
    await sidecar.shutdown();
    await sidecar.start();
    await assert.rejects(
      () => sidecar.getWorkflowSession(started.app_id),
      /expired|not found/i
    );
  } finally {
    try {
      await sidecar.shutdown();
    } catch {
      // Ignore shutdown error during test cleanup
    }
    await workspace.clearAll();
    await fs.rm(tmpWs, { recursive: true, force: true });
  }
});
