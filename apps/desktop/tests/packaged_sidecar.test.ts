import assert from "node:assert/strict";
import fs from "node:fs/promises";
import existsSync from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { SidecarManager } from "../src/main/sidecar.ts";
import { WorkspaceManager } from "../src/main/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

test("Packaged Sidecar Binary executes health and runs audit seamlessly", async () => {
  const isWindows = process.platform === "win32";
  const exeName = isWindows ? "docuready_sidecar.exe" : "docuready_sidecar";
  
  // Locate repo root
  let repoRoot = path.resolve(__dirname, "../../..");
  const packagedBinary = path.join(repoRoot, "sidecar", "dist", "docuready_sidecar", exeName);

  if (!existsSync.existsSync(packagedBinary)) {
    // If running on a platform where binary hasn't been built yet, skip
    console.log("Packaged binary not found at", packagedBinary, "- skipping packaged binary test");
    return;
  }

  const tmpWs = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-pkg-test-"));
  const manager = new SidecarManager(tmpWs, packagedBinary);
  const workspace = new WorkspaceManager(tmpWs);

  try {
    assert.strictEqual(manager.getSidecarType(), "packaged_binary");

    // 1. Health handshake with packaged binary
    const health = await manager.getHealth();
    assert.strictEqual(health.ok, true);
    assert.strictEqual(health.sidecar, "docuready-python");
    assert.strictEqual(health.protocol, 1);
    assert.strictEqual(health.status, "healthy");
    assert.ok(health.pythonVersion);
    assert.strictEqual(health.pdfBackend, "pymupdf");

    // 2. Correlation test with unknown method
    const unknownRes = await manager.sendRequest("unknown_method_test", {});
    assert.strictEqual(unknownRes.ok, false);
    assert.strictEqual(unknownRes.error?.code, "UNSUPPORTED_METHOD");

    // 3. Synthetic audit packet execution through packaged binary
    const synthPacketDir = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
    if (existsSync.existsSync(synthPacketDir)) {
      await workspace.initialize();
      const doc1 = await workspace.registerDocument(path.join(synthPacketDir, "application_form.pdf"));
      const doc2 = await workspace.registerDocument(path.join(synthPacketDir, "income_cert.pdf"));
      const packet = await workspace.createPacket([doc1.id, doc2.id], "odisha_post_matric", "2026-11-16");
      const storedPacket = workspace.getStoredPacket(packet.packetId);
      assert.ok(storedPacket);

      const auditResponse = await manager.executeAudit(
        storedPacket.workspaceDir,
        "TEST_PKG_PKT",
        "2026-11-16"
      );
      assert.strictEqual(
        auditResponse.status,
        "completed",
        `Packaged sidecar audit failed: ${JSON.stringify(auditResponse.error)}`
      );
      assert.ok(auditResponse.result);
      assert.strictEqual(auditResponse.result.packet_id, "TEST_PKG_PKT");
      assert.ok(Array.isArray(auditResponse.result.findings));
      assert.ok(auditResponse.result.findings.length > 0);
      await workspace.cleanPacket(packet.packetId);
    }

    // 4. A7 workflow_replace_document success + recoverable failure through packaged binary
    const synthConflict = path.join(repoRoot, "synthetic_data", "pkt_03_dob_conflict");
    const synthClean = path.join(repoRoot, "synthetic_data", "pkt_01_clean");
    if (existsSync.existsSync(synthConflict) && existsSync.existsSync(synthClean)) {
      const started = (await manager.startApplication("generic.demo", "2026-11-13")) as { app_id: string };
      const stagedIds: string[] = [];
      for (const fileName of (await fs.readdir(synthConflict)).sort()) {
        if (fileName.endsWith(".pdf")) {
          const doc = await workspace.registerDocument(path.join(synthConflict, fileName));
          if (doc) stagedIds.push(doc.id);
        }
      }
      const stagedInit = await workspace.stageWorkflowDocuments(started.app_id, stagedIds);
      try {
        await manager.addWorkflowDocuments(started.app_id, stagedInit.stagedPaths);
      } finally {
        await stagedInit.cleanup();
      }
      const executed = (await manager.executeWorkflowScheme(started.app_id)) as {
        documents?: Array<{ doc_id: string; slot_id?: string | null; state: string }>;
      };
      const marksheetDoc = executed.documents?.find((d) => d.slot_id === "marksheet" && d.state === "ACTIVE");
      assert.ok(marksheetDoc);

      const cleanDoc = await workspace.registerDocument(path.join(synthClean, "marksheet.pdf"));
      assert.ok(cleanDoc);
      const stagedRep = await workspace.stageWorkflowDocuments(started.app_id, [cleanDoc.id]);
      try {
        const replaced = (await manager.replaceWorkflowDocument(started.app_id, stagedRep.stagedPaths[0], {
          targetDocId: marksheetDoc.doc_id,
          reaudit: true
        })) as {
          audit_stale?: boolean;
          documents?: Array<{ state: string }>;
          replacement_history?: unknown[];
        };
        assert.strictEqual(replaced.audit_stale, false);
        assert.strictEqual(replaced.documents?.filter((d) => d.state === "SUPERSEDED").length, 1);
        assert.strictEqual(replaced.replacement_history?.length, 1);
      } finally {
        await stagedRep.cleanup();
      }

      // Recoverable failure: non-existent target doc id
      const stagedErr = await workspace.stageWorkflowDocuments(started.app_id, [cleanDoc.id]);
      try {
        await assert.rejects(() =>
          manager.replaceWorkflowDocument(started.app_id, stagedErr.stagedPaths[0], {
            targetDocId: "doc-missing000000",
            reaudit: true
          })
        );
      } finally {
        await stagedErr.cleanup();
      }
    }
  } finally {
    try {
      await manager.shutdown();
    } catch (shutdownErr) {
      console.error("Sidecar shutdown failed during cleanup:", shutdownErr);
    }
    await fs.rm(tmpWs, { recursive: true, force: true }).catch((rmErr) => {
      console.error("Temp workspace cleanup failed:", rmErr);
    });
  }
});
