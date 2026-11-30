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
  ReplaceWorkflowDocumentOptions
} from "./shared/types.ts";

const desktopBridge: DocuReadyBridge = Object.freeze({
  platform: process.platform,
  version: "0.1.0",

  async getEngineHealth(): Promise<EngineHealth> {
    return await ipcRenderer.invoke("engine:get-health");
  },

  async listSchemes() {
    return await ipcRenderer.invoke("schemes:list");
  },

  async startApplication(schemeId: string, asOf?: string) {
    return await ipcRenderer.invoke("workflow:start", { schemeId, asOf });
  },

  async selectScheme(appId: string, schemeId: string) {
    return await ipcRenderer.invoke("workflow:select-scheme", { appId, schemeId });
  },

  async addWorkflowDocuments(appId: string, documentIds: string[]) {
    return await ipcRenderer.invoke("workflow:add-documents", { appId, documentIds });
  },

  async validateWorkflowDocuments(appId: string, asOf?: string) {
    if (asOf !== undefined) {
      return await ipcRenderer.invoke("workflow:validate", { appId, asOf });
    }
    return await ipcRenderer.invoke("workflow:validate", appId);
  },

  async executeWorkflowScheme(appId: string, asOf?: string) {
    if (asOf !== undefined) {
      return await ipcRenderer.invoke("workflow:execute", { appId, asOf });
    }
    return await ipcRenderer.invoke("workflow:execute", appId);
  },

  async replaceWorkflowDocument(options: ReplaceWorkflowDocumentOptions) {
    if (!options || typeof options !== "object" || Array.isArray(options)) {
      throw new Error("replaceWorkflowDocument requires an options object.");
    }
    if (typeof options.appId !== "string" || !options.appId.trim()) {
      throw new Error("replaceWorkflowDocument requires a valid appId.");
    }
    if (typeof options.documentId !== "string" || !options.documentId.trim()) {
      throw new Error("replaceWorkflowDocument requires a valid documentId.");
    }
    if (options.reaudit !== undefined && typeof options.reaudit !== "boolean") {
      throw new Error("replaceWorkflowDocument reaudit must be a boolean.");
    }
    return await ipcRenderer.invoke("workflow:replace-document", options);
  },

  async getWorkflowSession(appId: string) {
    return await ipcRenderer.invoke("workflow:get-session", appId);
  },

  async selectDocuments(): Promise<DocumentDescriptor[]> {
    return await ipcRenderer.invoke("documents:select");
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
      schemeId: options.schemeId || "generic.demo",
      asOf: options.asOf
    });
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
