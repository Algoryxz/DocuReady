import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { WorkspaceManager } from "../src/main/workspace.ts";

test("WorkspaceManager creates isolated workspace directory and stages packets", async () => {
  const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-ws-test-"));
  const docsDir = path.join(tmpRoot, "docs");
  const wsRoot = path.join(tmpRoot, "workspaces");
  await fs.mkdir(docsDir, { recursive: true });

  const manager = new WorkspaceManager(wsRoot);
  await manager.initialize();

  const pdf1 = path.join(docsDir, "app_form.pdf");
  const pdf2 = path.join(docsDir, "marksheet.pdf");
  await fs.writeFile(pdf1, Buffer.from("%PDF-1.4 application form content"));
  await fs.writeFile(pdf2, Buffer.from("%PDF-1.4 marksheet content"));

  try {
    const doc1 = await manager.registerDocument(pdf1);
    const doc2 = await manager.registerDocument(pdf2);

    assert.ok(doc1);
    assert.ok(doc2);
    assert.strictEqual(doc1.name, "app_form.pdf");
    assert.strictEqual(doc1.fileType, "pdf");
    assert.strictEqual(doc2.name, "marksheet.pdf");

    const packet = await manager.createPacket(
      [doc1.id, doc2.id],
      "test_scheme",
      "2026-11-16"
    );

    assert.ok(packet);
    assert.ok(packet.packetId.startsWith("pkt-"));
    assert.strictEqual(packet.documentCount, 2);

    const stored = manager.getStoredPacket(packet.packetId);
    assert.ok(stored);
    assert.ok(stored.workspaceDir.startsWith(wsRoot));

    const staged1 = path.join(stored.workspaceDir, "app_form.pdf");
    const staged2 = path.join(stored.workspaceDir, "marksheet.pdf");
    assert.strictEqual(await fs.stat(staged1).then(() => true).catch(() => false), true);
    assert.strictEqual(await fs.stat(staged2).then(() => true).catch(() => false), true);

    const cleaned = await manager.cleanPacket(packet.packetId);
    assert.strictEqual(cleaned, true);

    const existsAfter = await fs.stat(stored.workspaceDir).then(() => true).catch(() => false);
    assert.strictEqual(existsAfter, false);

    await manager.clearAll();
  } finally {
    await fs.rm(tmpRoot, { recursive: true, force: true });
  }
});

test("WorkspaceManager rejects invalid files during registration", async () => {
  const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-ws-test-"));
  const badFile = path.join(tmpRoot, "fake.pdf");
  await fs.writeFile(badFile, Buffer.from("NOT_A_REAL_PDF"));

  const manager = new WorkspaceManager(path.join(tmpRoot, "ws"));
  await manager.initialize();

  try {
    await assert.rejects(
      async () => {
        await manager.registerDocument(badFile);
      },
      { message: /invalid signature or unsupported format/ }
    );
  } finally {
    await fs.rm(tmpRoot, { recursive: true, force: true });
  }
});

test("WorkspaceManager rejects empty document packet creation", async () => {
  const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-ws-test-"));
  const manager = new WorkspaceManager(path.join(tmpRoot, "ws"));
  await manager.initialize();

  try {
    await assert.rejects(
      async () => {
        await manager.createPacket([]);
      },
      { message: /At least one document is required/ }
    );
  } finally {
    await fs.rm(tmpRoot, { recursive: true, force: true });
  }
});

test("WorkspaceManager.stageWorkflowDocuments stages outside user files safely and cleans up", async () => {
  const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-wf-stage-"));
  const userDocsDir = path.join(tmpRoot, "user_desktop");
  const wsRoot = path.join(tmpRoot, "managed_ws");
  await fs.mkdir(userDocsDir, { recursive: true });

  const manager = new WorkspaceManager(wsRoot);
  await manager.initialize();

  const userFile1 = path.join(userDocsDir, "income_cert.pdf");
  const dupDir = path.join(userDocsDir, "sub");
  await fs.mkdir(dupDir, { recursive: true });
  const userFile2 = path.join(dupDir, "income_cert.pdf");
  await fs.writeFile(userFile1, Buffer.from("%PDF-1.4 user income cert 1"));
  await fs.writeFile(userFile2, Buffer.from("%PDF-1.4 user income cert 2"));

  try {
    const d1 = await manager.registerDocument(userFile1);
    const d2 = await manager.registerDocument(userFile2);
    assert.ok(d1 && d2);

    const staged = await manager.stageWorkflowDocuments("app-0123456789ab", [d1.id, d2.id]);
    assert.strictEqual(staged.stagedPaths.length, 2);
    assert.ok(staged.stagingDir.startsWith(await fs.realpath(wsRoot)));
    assert.notStrictEqual(path.basename(staged.stagedPaths[0]), path.basename(staged.stagedPaths[1]));

    for (const sp of staged.stagedPaths) {
      assert.strictEqual(await fs.stat(sp).then(() => true).catch(() => false), true);
    }

    await staged.cleanup();
    assert.strictEqual(await fs.stat(staged.stagingDir).then(() => true).catch(() => false), false);

    // Original user files remain untouched
    assert.strictEqual(await fs.stat(userFile1).then(() => true).catch(() => false), true);
    assert.strictEqual(await fs.stat(userFile2).then(() => true).catch(() => false), true);

    // Unknown doc ID and invalid appId rejected
    await assert.rejects(
      () => manager.stageWorkflowDocuments("app-0123456789ab", ["doc-missing"]),
      { message: /was not found/ }
    );
    await assert.rejects(
      () => manager.stageWorkflowDocuments("../evil", [d1.id]),
      { message: /Invalid application ID/ }
    );
  } finally {
    await fs.rm(tmpRoot, { recursive: true, force: true });
  }
});

test("WorkspaceManager.stageWorkflowDocuments prevents case-only Windows filename collisions", async () => {
  const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "docuready-wf-case-"));
  const userDocsDir = path.join(tmpRoot, "user_desktop");
  const wsRoot = path.join(tmpRoot, "managed_ws");
  const subDir = path.join(userDocsDir, "sub");
  await fs.mkdir(subDir, { recursive: true });

  const manager = new WorkspaceManager(wsRoot);
  await manager.initialize();

  const fileA = path.join(userDocsDir, "Income_Cert.pdf");
  const fileB = path.join(subDir, "income_cert.PDF");
  await fs.writeFile(fileA, Buffer.from("%PDF-1.4 A"));
  await fs.writeFile(fileB, Buffer.from("%PDF-1.4 B"));

  try {
    const d1 = await manager.registerDocument(fileA);
    const d2 = await manager.registerDocument(fileB);
    assert.ok(d1 && d2);
    const staged = await manager.stageWorkflowDocuments("app-0123456789ab", [d1.id, d2.id]);
    assert.strictEqual(staged.stagedPaths.length, 2);
    assert.notStrictEqual(
      path.basename(staged.stagedPaths[0]).toLowerCase(),
      path.basename(staged.stagedPaths[1]).toLowerCase()
    );
    await staged.cleanup();
  } finally {
    await fs.rm(tmpRoot, { recursive: true, force: true });
  }
});
