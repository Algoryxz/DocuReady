import crypto from "node:crypto";
import fs from "node:fs/promises";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import type {
  DocumentDescriptor,
  PacketDescriptor,
  SupportedFileType,
  SupportedMimeType
} from "../shared/types.ts";
import {
  MAX_PACKET_SIZE_BYTES,
  validateFileSize,
  validateFileSignature
} from "./security.ts";

function getElectronApp(): { getPath(name: string): string } | null {
  if (typeof process !== "undefined" && process.versions && process.versions.electron) {
    try {
      if (typeof require !== "undefined") {
        const electron = require("electron");
        return (electron as any).app || (electron as any).default?.app || null;
      }
      if (typeof import.meta !== "undefined" && import.meta && import.meta.url) {
        const nodeRequire = createRequire(import.meta.url);
        const electron = nodeRequire("electron");
        return (electron as any).app || (electron as any).default?.app || null;
      }
    } catch {
      return null;
    }
  }
  return null;
}

export interface StoredDocument {
  id: string;
  name: string;
  docRef: string;
  stagedName: string;
  size: number;
  mimeType: SupportedMimeType;
  fileType: SupportedFileType;
  originalPath: string;
  sha256?: string;
  ownerAppId?: string | null;
  pendingClaimAppId?: string | null;
  pendingClaimTokens?: Set<string>;
}

export interface StoredPacket {
  packetId: string;
  schemeId: string;
  asOf: string;
  workspaceDir: string;
  documentCount: number;
  createdAt: string;
}

export class WorkspaceManager {
  private workspaceRoot: string;
  private documents: Map<string, StoredDocument> = new Map();
  private packets: Map<string, StoredPacket> = new Map();

  constructor(customRoot?: string) {
    const app = getElectronApp();
    this.workspaceRoot =
      customRoot ||
      (app
        ? path.join(app.getPath("temp"), "docuready-workspaces")
        : path.join(process.env.TEMP || os.tmpdir(), "docuready-workspaces"));
  }

  public getWorkspaceRoot(): string {
    return this.workspaceRoot;
  }

  public async initialize(): Promise<void> {
    await fs.mkdir(this.workspaceRoot, { recursive: true });
    // Recover/clean any stale directories from previous sessions
    await this.recoverStaleWorkspaces();
  }

  private async recoverStaleWorkspaces(): Promise<void> {
    try {
      const entries = await fs.readdir(this.workspaceRoot, { withFileTypes: true });
      for (const entry of entries) {
        if (entry.isDirectory()) {
          const dirPath = path.join(this.workspaceRoot, entry.name);
          await fs.rm(dirPath, { recursive: true, force: true }).catch(() => {});
        }
      }
    } catch {
      // Ignore initial cleanup errors
    }
  }

  public async registerDocument(
    filePath: string
  ): Promise<DocumentDescriptor | null> {
    const resolvedPath = path.resolve(filePath);

    // Validate size
    const sizeCheck = await validateFileSize(resolvedPath);
    if (!sizeCheck.valid) {
      throw new Error(`File '${path.basename(resolvedPath)}' exceeds size limit or is empty.`);
    }

    // Validate file magic bytes
    const sigCheck = await validateFileSignature(resolvedPath);
    if (!sigCheck.valid || !sigCheck.mimeType || !sigCheck.fileType) {
      throw new Error(
        `File '${path.basename(resolvedPath)}' has an invalid signature or unsupported format.`
      );
    }

    const fileBytes = await fs.readFile(resolvedPath);
    const sha256 = crypto.createHash("sha256").update(fileBytes).digest("hex");

    for (const existing of this.documents.values()) {
      if (existing.originalPath === resolvedPath && existing.sha256 === sha256) {
        return {
          id: existing.id,
          name: existing.name,
          docRef: existing.docRef,
          size: existing.size,
          mimeType: existing.mimeType,
          fileType: existing.fileType
        };
      }
    }

    const id = `doc-${crypto.randomUUID()}`;
    const sanitizedName = path.basename(resolvedPath).replace(/[^a-zA-Z0-9._-]/g, "_");
    const reservedLower = new Set<string>();
    for (const d of this.documents.values()) {
      reservedLower.add(d.name.toLowerCase());
      reservedLower.add(d.stagedName.toLowerCase());
    }
    const ext = path.extname(sanitizedName);
    const base = path.basename(sanitizedName, ext);
    let stagedName = sanitizedName;
    if (reservedLower.has(stagedName.toLowerCase())) {
      stagedName = `${base}_${id}${ext}`;
      let suffix = 1;
      while (reservedLower.has(stagedName.toLowerCase())) {
        stagedName = `${base}_${id}_${suffix++}${ext}`;
      }
    }
    const docRef = `doc-ref-${crypto.createHash("sha256").update(stagedName, "utf-8").digest("hex").slice(0, 12)}`;

    const stored: StoredDocument = {
      id,
      name: sanitizedName,
      docRef,
      stagedName,
      size: sizeCheck.size,
      mimeType: sigCheck.mimeType,
      fileType: sigCheck.fileType,
      originalPath: resolvedPath,
      sha256
    };

    this.documents.set(id, stored);

    return {
      id,
      name: sanitizedName,
      docRef,
      size: sizeCheck.size,
      mimeType: sigCheck.mimeType,
      fileType: sigCheck.fileType
    };
  }

  public getStoredDocument(id: string): StoredDocument | undefined {
    return this.documents.get(id);
  }

  public validateAppId(appId: string): string {
    if (typeof appId !== "string" || !/^app-[a-f0-9]{12}$/.test(appId.trim())) {
      throw new Error("Invalid application ID format.");
    }
    return appId.trim();
  }

  public async stageWorkflowDocuments(
    appId: string,
    documentIds: string[]
  ): Promise<{
    stagingDir: string;
    stagedPaths: string[];
    stagedDocIds: string[];
    stagedFilenames: string[];
    commit: (acceptedDocumentIds?: string[]) => void;
    release: () => void;
    cleanup: (options?: { keepReservation?: boolean; keepFiles?: boolean }) => Promise<void>;
  }> {
    const cleanAppId = this.validateAppId(appId);
    if (!Array.isArray(documentIds) || documentIds.length === 0) {
      throw new Error("At least one document ID is required for staging.");
    }

    // Preflight all document IDs and ownership BEFORE creating any staging directory
    const claimToken = crypto.randomUUID();
    for (const docId of documentIds) {
      const doc = this.documents.get(docId);
      if (!doc) {
        throw new Error(`Document ID '${docId}' was not found in the current session.`);
      }
      if (
        (doc.ownerAppId != null && doc.ownerAppId !== cleanAppId) ||
        (doc.pendingClaimAppId != null && doc.pendingClaimAppId !== cleanAppId)
      ) {
        throw new Error(`Document ID '${docId}' is owned by another applicant session.`);
      }
    }

    const reservedDocs = new Set<StoredDocument>();
    for (const docId of documentIds) {
      const doc = this.documents.get(docId)!;
      if (doc.ownerAppId == null) {
        doc.pendingClaimAppId = cleanAppId;
        (doc.pendingClaimTokens ??= new Set()).add(claimToken);
        reservedDocs.add(doc);
      }
    }

    const release = (): void => {
      for (const doc of reservedDocs) {
        const claims = doc.pendingClaimTokens;
        if (claims?.delete(claimToken) && claims.size === 0) {
          doc.pendingClaimAppId = null;
          doc.pendingClaimTokens = undefined;
        }
      }
      reservedDocs.clear();
    };

    const commit = (acceptedDocumentIds?: string[]): void => {
      const acceptedSet = acceptedDocumentIds ? new Set(acceptedDocumentIds) : null;
      for (const docId of stagedDocIds) {
        const doc = this.documents.get(docId);
        if (doc?.pendingClaimTokens?.has(claimToken) && (!acceptedSet || acceptedSet.has(docId))) {
          doc.ownerAppId = cleanAppId;
        }
      }
      release();
    };

    let realStagingDir = "";
    const stagedPaths: string[] = [];
    const stagedDocIds: string[] = [];
    const stagedFilenames: string[] = [];
    const seenNames = new Set<string>();

    try {
      await fs.mkdir(this.workspaceRoot, { recursive: true });
      const realRoot = await fs.realpath(this.workspaceRoot);
      const stagingDirName = `wf-stage-${cleanAppId}-${crypto.randomUUID().slice(0, 8)}`;
      const stagingDir = path.join(realRoot, stagingDirName);
      await fs.mkdir(stagingDir, { recursive: true });
      realStagingDir = await fs.realpath(stagingDir);

      for (const docId of documentIds) {
        const doc = this.documents.get(docId)!;

        const resolvedSource = await fs.realpath(doc.originalPath);
        const sizeCheck = await validateFileSize(resolvedSource);
        if (!sizeCheck.valid) {
          throw new Error(`File '${doc.name}' exceeds size limit or is empty.`);
        }
        const sigCheck = await validateFileSignature(resolvedSource);
        if (!sigCheck.valid) {
          throw new Error(`File '${doc.name}' has an invalid signature or unsupported format.`);
        }
        const sourceBytes = await fs.readFile(resolvedSource);
        if (doc.sha256) {
          const actualSha = crypto.createHash("sha256").update(sourceBytes).digest("hex");
          if (actualSha !== doc.sha256) {
            throw new Error(`File '${doc.name}' changed on disk after registration; please re-select it.`);
          }
        }

        let filename = doc.stagedName || doc.name;
        if (seenNames.has(filename.toLowerCase())) {
          const ext = path.extname(doc.name);
          const base = path.basename(doc.name, ext);
          filename = `${base}_${doc.id}${ext}`;
        }
        seenNames.add(filename.toLowerCase());

        const destPath = path.resolve(realStagingDir, filename);
        if (!destPath.startsWith(realStagingDir + path.sep)) {
          throw new Error("Directory traversal detected in staged filename.");
        }

        await fs.copyFile(resolvedSource, destPath);
        stagedPaths.push(destPath);
        stagedDocIds.push(doc.id);
        stagedFilenames.push(filename);
      }
    } catch (err) {
      release();
      if (realStagingDir) {
        await fs.rm(realStagingDir, { recursive: true, force: true }).catch(() => {});
      }
      throw err;
    }

    const cleanup = async ({ keepReservation = false, keepFiles = false } = {}): Promise<void> => {
      if (!keepReservation) {
        release();
      }
      if (!keepFiles) {
        await fs.rm(realStagingDir, { recursive: true, force: true }).catch(() => {});
      }
    };

    return {
      stagingDir: realStagingDir,
      stagedPaths,
      stagedDocIds,
      stagedFilenames,
      commit,
      release,
      cleanup
    };
  }

  public async getDocumentContent(documentIdOrName: string): Promise<Buffer | null> {
    if (!documentIdOrName || typeof documentIdOrName !== "string") {
      return null;
    }
    const cleanId = documentIdOrName.trim();
    if (cleanId.includes("..") || cleanId.includes("/") || cleanId.includes("\\")) {
      return null;
    }

    let targetDoc = this.documents.get(cleanId);
    if (!targetDoc) {
      for (const doc of this.documents.values()) {
        if (doc.name === cleanId || doc.id === cleanId) {
          targetDoc = doc;
          break;
        }
      }
    }

    if (!targetDoc) {
      return null;
    }

    try {
      const buf = await fs.readFile(targetDoc.originalPath);
      if (targetDoc.sha256) {
        const actualSha = crypto.createHash("sha256").update(buf).digest("hex");
        if (actualSha !== targetDoc.sha256) {
          return null;
        }
      }
      return buf;
    } catch {
      return null;
    }
  }

  public releaseAllPendingReservations(): void {
    for (const doc of this.documents.values()) {
      doc.pendingClaimAppId = null;
      doc.pendingClaimTokens?.clear();
    }
  }

  public async createPacket(
    documentIds: string[],
    schemeId: string = "general_scholarship",
    asOf?: string
  ): Promise<PacketDescriptor> {
    if (!documentIds || documentIds.length === 0) {
      throw new Error("Cannot create packet: At least one document is required.");
    }

    const packetId = `pkt-${crypto.randomUUID().slice(0, 8)}`;
    const packetDir = path.join(this.workspaceRoot, packetId);

    await fs.mkdir(packetDir, { recursive: true });

    let totalSize = 0;
    const seenNames = new Set<string>();
    for (const docId of documentIds) {
      const doc = this.documents.get(docId);
      if (!doc) {
        throw new Error(`Document ID '${docId}' was not found in the current session.`);
      }

      totalSize += doc.size;
      if (totalSize > MAX_PACKET_SIZE_BYTES) {
        await fs.rm(packetDir, { recursive: true, force: true }).catch(() => {});
        throw new Error("Total packet size exceeds the 200MB limit.");
      }

      let filename = doc.stagedName || doc.name;
      if (seenNames.has(filename.toLowerCase())) {
        const ext = path.extname(doc.name);
        const base = path.basename(doc.name, ext);
        filename = `${base}_${doc.id}${ext}`;
      }
      seenNames.add(filename.toLowerCase());

      const destPath = path.join(packetDir, filename);
      // Validate directory traversal
      if (!destPath.startsWith(packetDir)) {
        throw new Error("Directory traversal detected in document filename.");
      }

      await fs.copyFile(doc.originalPath, destPath);
    }

    const effectiveAsOf = asOf || new Date().toISOString().split("T")[0];
    const createdAt = new Date().toISOString();

    const storedPacket: StoredPacket = {
      packetId,
      schemeId,
      asOf: effectiveAsOf,
      workspaceDir: packetDir,
      documentCount: documentIds.length,
      createdAt
    };

    this.packets.set(packetId, storedPacket);

    return {
      packetId,
      schemeId,
      asOf: effectiveAsOf,
      documentCount: documentIds.length,
      createdAt
    };
  }

  public getStoredPacket(packetId: string): StoredPacket | undefined {
    return this.packets.get(packetId);
  }

  public getActiveWorkspaceCount(): number {
    return this.packets.size;
  }

  public async cleanPacket(packetId: string): Promise<boolean> {
    const packet = this.packets.get(packetId);
    if (!packet) return false;

    try {
      await fs.rm(packet.workspaceDir, { recursive: true, force: true });
    } catch {
      // Ignore removal error
    }
    this.packets.delete(packetId);
    return true;
  }

  public async clearAll(): Promise<number> {
    let count = 0;
    for (const packetId of Array.from(this.packets.keys())) {
      await this.cleanPacket(packetId);
      count++;
    }
    this.documents.clear();
    await this.recoverStaleWorkspaces();
    return count;
  }
}
