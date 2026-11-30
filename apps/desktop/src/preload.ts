import { contextBridge, ipcRenderer, IpcRendererEvent } from "electron";
import type {
  AuditProgress,
  AuditStatusResponse,
  ClearSessionResult,
  CreatePacketOptions,
  DiagnosticReport,
  DocuReadyBridge,
  DocumentDescriptor,
  EngineHealth,
  ExportReportOptions,
  ExportReportResult,
  PacketDescriptor,
  ReplaceDocumentOptions
} from "./shared/types.ts";

const desktopBridge: DocuReadyBridge = Object.freeze({
  platform: process.platform,
  version: "0.1.0",

  async getEngineHealth(): Promise<EngineHealth> {
    return await ipcRenderer.invoke("engine:get-health");
  },

  async selectDocuments(explicitPaths?: string[]): Promise<DocumentDescriptor[]> {
    return await ipcRenderer.invoke("documents:select", explicitPaths);
  },

  async loadSyntheticPacket(packetName: string): Promise<DocumentDescriptor[]> {
    if (typeof packetName !== "string" || !packetName) {
      throw new Error("loadSyntheticPacket requires a valid packetName string.");
    }
    return await ipcRenderer.invoke("packet:load-synthetic", packetName);
  },

  async getDocumentBinary(documentId: string): Promise<Uint8Array | null> {
    if (typeof documentId !== "string" || !documentId) {
      throw new Error("getDocumentBinary requires a valid documentId string.");
    }
    return await ipcRenderer.invoke("documents:get-binary", documentId);
  },

  async createPacket(options: CreatePacketOptions): Promise<PacketDescriptor> {
    if (!options || !Array.isArray(options.documentIds) || options.documentIds.length === 0) {
      throw new Error("createPacket requires an options object with non-empty documentIds.");
    }
    return await ipcRenderer.invoke("packet:create", {
      documentIds: options.documentIds,
      schemeId: options.schemeId || "general_scholarship",
      asOf: options.asOf,
      ...(options.checkMode ? { checkMode: options.checkMode } : {}),
      ...(options.documentType ? { documentType: options.documentType } : {}),
      ...(options.groupId ? { groupId: options.groupId } : {})
    });
  },

  async replaceDocument(options: ReplaceDocumentOptions): Promise<AuditStatusResponse> {
    if (!options || typeof options.packetId !== "string" || !options.slot || !options.documentId) {
      throw new Error("replaceDocument requires packetId, slot, and documentId.");
    }
    return await ipcRenderer.invoke("packet:replace-document", options);
  },

  async startAudit(packetId: string): Promise<AuditStatusResponse> {
    if (typeof packetId !== "string" || !packetId) {
      throw new Error("startAudit requires a valid packetId string.");
    }
    return await ipcRenderer.invoke("audit:start", packetId);
  },

  async cancelAudit(packetId: string): Promise<AuditStatusResponse> {
    if (typeof packetId !== "string" || !packetId) {
      throw new Error("cancelAudit requires a valid packetId string.");
    }
    return await ipcRenderer.invoke("audit:cancel", packetId);
  },

  async getAuditStatus(packetId: string): Promise<AuditStatusResponse> {
    if (typeof packetId !== "string" || !packetId) {
      throw new Error("getAuditStatus requires a valid packetId string.");
    }
    return await ipcRenderer.invoke("audit:get-status", packetId);
  },

  async exportReport(options: ExportReportOptions): Promise<ExportReportResult> {
    if (!options || typeof options.packetId !== "string" || !options.packetId) {
      throw new Error("exportReport requires a valid packetId.");
    }
    if (options.format !== "json" && options.format !== "markdown") {
      throw new Error("exportReport format must be 'json' or 'markdown'.");
    }
    return await ipcRenderer.invoke("report:export", options);
  },

  async getDiagnosticReport(): Promise<DiagnosticReport> {
    return await ipcRenderer.invoke("diagnostics:get-report");
  },

  async clearSession(): Promise<ClearSessionResult> {
    return await ipcRenderer.invoke("session:clear");
  },

  onAuditProgress(callback: (progress: AuditProgress) => void): () => void {
    if (typeof callback !== "function") {
      throw new Error("onAuditProgress callback must be a function.");
    }

    const handler = (_event: IpcRendererEvent, progress: AuditProgress) => {
      callback(progress);
    };

    ipcRenderer.on("audit:progress", handler);
    return () => {
      ipcRenderer.removeListener("audit:progress", handler);
    };
  }
});

contextBridge.exposeInMainWorld("docureadyDesktop", desktopBridge);
