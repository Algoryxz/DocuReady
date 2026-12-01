import { BrowserWindow, dialog, ipcMain, IpcMainInvokeEvent } from "electron";
import fs from "node:fs/promises";
import {
  assertRedactedAuditResult,
  type AuditProgress,
  type AuditStatusResponse,
  type ClearSessionResult,
  type CreatePacketOptions,
  type DiagnosticReport,
  type DocumentDescriptor,
  type EngineHealth,
  type ExportReportOptions,
  type ExportReportResult,
  type PacketDescriptor,
  type RedactedAuditResult,
  type WorkflowUploadResponse
} from "../shared/types.ts";
import { validateIpcSender } from "./security.ts";
import {
  ReplacementOutcomeError,
  SidecarManager,
  UnconfirmedWorkflowUploadError
} from "./sidecar.ts";
import { WorkspaceManager } from "./workspace.ts";

export class IpcHandlerRegistry {
  private workspaceManager: WorkspaceManager;
  private sidecarManager: SidecarManager;
  private isDevelopment: boolean;
  private devServerUrl?: string;
  private mainWindowName?: string;
  private auditResults: Map<string, AuditStatusResponse> = new Map();
  private workflowAuditGenerations: Map<string, number> = new Map();
  private workflowAsOfByApp: Map<string, string> = new Map();

  private bumpWorkflowAuditGeneration(appId: string): number {
    const next = (this.workflowAuditGenerations.get(appId) ?? 0) + 1;
    this.workflowAuditGenerations.set(appId, next);
    this.auditResults.delete(appId);
    return next;
  }

  private getWorkflowAuditGeneration(appId: string): number {
    return this.workflowAuditGenerations.get(appId) ?? 0;
  }

  constructor(
    workspaceManager: WorkspaceManager,
    sidecarManager: SidecarManager,
    isDevelopment: boolean,
    devServerUrl?: string,
    mainWindowName?: string
  ) {
    this.workspaceManager = workspaceManager;
    this.sidecarManager = sidecarManager;
    this.isDevelopment = isDevelopment;
    this.devServerUrl = devServerUrl;
    this.mainWindowName = mainWindowName;
  }

  private validateSender(event: IpcMainInvokeEvent): void {
    validateIpcSender(
      event,
      this.isDevelopment,
      this.devServerUrl,
      this.mainWindowName
    );
  }

  public registerAll(): void {
    // 1. Engine Health
    ipcMain.handle("engine:get-health", async (event): Promise<EngineHealth> => {
      this.validateSender(event);
      return await this.sidecarManager.getHealth();
    });

    // 1b. List Available Schemes
    ipcMain.handle("schemes:list", async (event) => {
      this.validateSender(event);
      return await this.sidecarManager.listSchemes();
    });

    // 1c. A6 Applicant Workflow Operations
    ipcMain.handle("workflow:start", async (event, options: unknown) => {
      this.validateSender(event);
      if (!options || typeof options !== "object") {
        throw new Error("Invalid workflow:start options.");
      }
      const { schemeId, asOf } = options as { schemeId?: string; asOf?: string };
      if (typeof schemeId !== "string" || !schemeId.trim()) {
        throw new Error("schemeId is required.");
      }
      return await this.sidecarManager.startApplication(schemeId.trim(), asOf);
    });

    ipcMain.handle("workflow:select-scheme", async (event, options: unknown) => {
      this.validateSender(event);
      if (!options || typeof options !== "object") {
        throw new Error("Invalid workflow:select-scheme options.");
      }
      const { appId, schemeId } = options as { appId?: string; schemeId?: string };
      if (typeof appId !== "string" || !appId.trim() || typeof schemeId !== "string" || !schemeId.trim()) {
        throw new Error("appId and schemeId are required.");
      }
      this.bumpWorkflowAuditGeneration(appId.trim());
      return await this.sidecarManager.selectScheme(appId.trim(), schemeId.trim());
    });

    ipcMain.handle("workflow:add-documents", async (event, options: unknown) => {
      this.validateSender(event);
      if (!options || typeof options !== "object") {
        throw new Error("Invalid workflow:add-documents options.");
      }
      const { appId, documentIds } = options as { appId?: string; documentIds?: string[] };
      if (typeof appId !== "string" || !appId.trim() || !Array.isArray(documentIds) || documentIds.length === 0) {
        throw new Error("appId and non-empty documentIds are required.");
      }
      const cleanAppId = appId.trim();
      const staged = await this.workspaceManager.stageWorkflowDocuments(cleanAppId, documentIds);
      let keepReservation = false;
      let keepFiles = false;
      let workerSettled: Promise<"replied" | "exited"> | undefined;
      try {
        // Linearize generation bump at actual mutation dispatch (after async staging completes)
        this.bumpWorkflowAuditGeneration(cleanAppId);
        const res = (await this.sidecarManager.addWorkflowDocuments(cleanAppId, staged.stagedPaths, {
          onDispatched: (settled) => {
            workerSettled = settled;
          }
        })) as Pick<
          WorkflowUploadResponse, "session" | "upload"
        >;
        const acceptedSet = new Set(res?.upload?.accepted ?? []);
        const acceptedByStagedName = new Map<string, string>();
        staged.stagedFilenames.forEach((filename, index) => {
          if (acceptedSet.has(filename)) {
            acceptedByStagedName.set(filename, staged.stagedDocIds[index]);
          }
        });
        const acceptedDocumentIds = [...acceptedByStagedName.values()];
        staged.commit(acceptedDocumentIds);

        // The backend stores accepted uploads under their exact staged filenames.
        const desktopDocIdByBackendDocId = Object.fromEntries(
          (res.session?.documents ?? []).flatMap((doc) => {
            const desktopId = acceptedByStagedName.get(doc.stored_name);
            return doc.state === "ACTIVE" && desktopId ? [[doc.doc_id, desktopId]] : [];
          })
        );
        return {
          ...res,
          acceptedDocumentIds,
          desktopDocIdByBackendDocId
        };
      } catch (err) {
        // A lost response can leave Python with an accepted upload.
        keepReservation = err instanceof UnconfirmedWorkflowUploadError;
        if (keepReservation && workerSettled) {
          keepFiles = true;
          void workerSettled.finally(() => {
            void staged.cleanup({ keepReservation: true, keepFiles: false });
          });
        }
        throw err;
      } finally {
        await staged.cleanup({ keepReservation, keepFiles });
      }
    });

    ipcMain.handle("workflow:validate", async (event, arg: unknown) => {
      this.validateSender(event);
      const { appId, asOf } =
        typeof arg === "string"
          ? { appId: arg, asOf: undefined }
          : (arg as { appId?: unknown; asOf?: unknown }) || {};
      if (typeof appId !== "string" || !appId.trim()) {
        throw new Error("Valid appId is required.");
      }
      if (asOf !== undefined && (typeof asOf !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(asOf))) {
        throw new Error("Valid ISO asOf date (YYYY-MM-DD) is required.");
      }
      const cleanAppId = appId.trim();
      const knownAsOf = this.workflowAsOfByApp.get(cleanAppId) ?? this.auditResults.get(cleanAppId)?.result?.as_of;
      const isDateChange = asOf !== undefined && knownAsOf !== undefined && knownAsOf !== asOf;
      const valGeneration = isDateChange
        ? this.bumpWorkflowAuditGeneration(cleanAppId)
        : this.getWorkflowAuditGeneration(cleanAppId);
      if (asOf !== undefined) {
        this.workflowAsOfByApp.set(cleanAppId, asOf);
      }
      const session = (await this.sidecarManager.validateWorkflowDocuments(cleanAppId, asOf)) as {
        as_of?: string;
        audit_stale?: boolean;
        audit_result?: unknown;
      };
      if (this.getWorkflowAuditGeneration(cleanAppId) === valGeneration) {
        if (session?.as_of) {
          this.workflowAsOfByApp.set(cleanAppId, session.as_of);
        }
        if (session?.audit_result != null && session.audit_stale !== true) {
          const validated = assertRedactedAuditResult(session.audit_result);
          this.auditResults.set(cleanAppId, {
            jobId: `job-${cleanAppId}`,
            packetId: cleanAppId,
            status: "completed",
            result: validated
          });
        } else {
          this.auditResults.delete(cleanAppId);
        }
      }
      return session;
    });

    ipcMain.handle("workflow:execute", async (event, arg: unknown) => {
      this.validateSender(event);
      const { appId, asOf } =
        typeof arg === "string"
          ? { appId: arg, asOf: undefined }
          : (arg as { appId?: unknown; asOf?: unknown }) || {};
      if (typeof appId !== "string" || !appId.trim()) {
        throw new Error("Valid appId is required.");
      }
      if (asOf !== undefined && (typeof asOf !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(asOf))) {
        throw new Error("Valid ISO asOf date (YYYY-MM-DD) is required.");
      }
      const cleanAppId = appId.trim();
      const execGeneration = this.bumpWorkflowAuditGeneration(cleanAppId);
      if (asOf !== undefined) {
        this.workflowAsOfByApp.set(cleanAppId, asOf);
      }
      const session = (await this.sidecarManager.executeWorkflowScheme(cleanAppId, asOf)) as {
        as_of?: string;
        audit_stale?: boolean;
        audit_result?: unknown;
      };
      if (this.getWorkflowAuditGeneration(cleanAppId) === execGeneration) {
        if (session?.as_of) {
          this.workflowAsOfByApp.set(cleanAppId, session.as_of);
        }
        if (session?.audit_result != null && session.audit_stale !== true) {
          const validated = assertRedactedAuditResult(session.audit_result);
          this.auditResults.set(cleanAppId, {
            jobId: `job-${cleanAppId}`,
            packetId: cleanAppId,
            status: "completed",
            result: validated
          });
        } else {
          this.auditResults.delete(cleanAppId);
        }
      }
      return session;
    });

    ipcMain.handle("workflow:replace-document", async (event, options: unknown) => {
      this.validateSender(event);
      if (!options || typeof options !== "object" || Array.isArray(options)) {
        throw new Error("Invalid workflow:replace-document options.");
      }
      const { appId, documentId, targetDocId, slotId, reaudit } = options as {
        appId?: unknown;
        documentId?: unknown;
        targetDocId?: unknown;
        slotId?: unknown;
        reaudit?: unknown;
      };
      if (typeof appId !== "string" || !appId.trim()) {
        throw new Error("Valid appId is required.");
      }
      const cleanAppId = this.workspaceManager.validateAppId(appId);

      if (typeof documentId !== "string" || !documentId.trim() || !documentId.trim().startsWith("doc-")) {
        throw new Error("Valid documentId is required.");
      }
      if (reaudit !== undefined && typeof reaudit !== "boolean") {
        throw new Error("reaudit must be a boolean.");
      }

      const hasTargetDocId = targetDocId !== undefined;
      const hasSlotId = slotId !== undefined;
      if (hasTargetDocId === hasSlotId) {
        throw new Error("Exactly one of targetDocId or slotId must be provided.");
      }
      let cleanTargetDocId: string | undefined;
      if (hasTargetDocId) {
        if (typeof targetDocId !== "string" || !targetDocId.trim() || targetDocId.trim().length > 128) {
          throw new Error("Valid targetDocId is required.");
        }
        cleanTargetDocId = targetDocId.trim();
      }
      let cleanSlotId: string | undefined;
      if (hasSlotId) {
        if (typeof slotId !== "string" || !slotId.trim() || slotId.trim().length > 128 || !/^[a-zA-Z0-9._-]+$/.test(slotId.trim())) {
          throw new Error("Valid slotId is required.");
        }
        cleanSlotId = slotId.trim();
      }

      const staged = await this.workspaceManager.stageWorkflowDocuments(cleanAppId, [documentId.trim()]);
      let keepReservation = false;
      let keepFiles = false;
      let workerSettled: Promise<"replied" | "exited"> | undefined;
      try {
        // Linearize generation bump at actual mutation dispatch (after async staging completes)
        const replaceGeneration = this.bumpWorkflowAuditGeneration(cleanAppId);
        const session = (await this.sidecarManager.replaceWorkflowDocument(cleanAppId, staged.stagedPaths[0], {
          targetDocId: cleanTargetDocId,
          slotId: cleanSlotId,
          reaudit: reaudit === undefined ? true : reaudit,
          onDispatched: (settled) => {
            workerSettled = settled;
          }
        })) as { audit_result?: unknown };
        staged.commit([documentId.trim()]);
        if (this.getWorkflowAuditGeneration(cleanAppId) === replaceGeneration) {
          if (session?.audit_result != null) {
            const validated = assertRedactedAuditResult(session.audit_result);
            this.auditResults.set(cleanAppId, {
              jobId: `job-${cleanAppId}`,
              packetId: cleanAppId,
              status: "completed",
              result: validated
            });
          } else {
            this.auditResults.delete(cleanAppId);
          }
        }
        return session;
      } catch (err) {
        if (err instanceof ReplacementOutcomeError) {
          if (
            err.outcome === "COMMITTED_REAUDITED" ||
            err.outcome === "COMMITTED_NO_REAUDIT" ||
            err.outcome === "COMMITTED_REAUDIT_FAILED" ||
            err.outcome === "COMMITTED_REAUDIT_CANCELLED"
          ) {
            // Backend committed the new active version
            staged.commit([documentId.trim()]);
          } else if (err.outcome === "OUTCOME_UNKNOWN") {
            // Worker failed/timed out after dispatch; keep safe reservation until reconciled
            keepReservation = true;
            if (workerSettled) {
              keepFiles = true;
              void workerSettled.finally(() => {
                void staged.cleanup({ keepReservation: true, keepFiles: false });
              });
            }
          }
        }
        throw err;
      } finally {
        await staged.cleanup({ keepReservation, keepFiles });
      }
    });

    ipcMain.handle("workflow:get-session", async (event, appId: unknown) => {
      this.validateSender(event);
      if (typeof appId !== "string" || !appId.trim()) {
        throw new Error("Valid appId is required.");
      }
      return await this.sidecarManager.getWorkflowSession(appId.trim());
    });

    // 2. Select Documents
    ipcMain.handle(
      "documents:select",
      async (event): Promise<DocumentDescriptor[]> => {
        this.validateSender(event);

        const focusedWindow = BrowserWindow.getFocusedWindow();
        const result = await dialog.showOpenDialog(focusedWindow || undefined as any, {
          title: "Select Document Files",
          properties: ["openFile", "multiSelections"],
          filters: [
            {
              name: "Supported Documents (*.pdf, *.png, *.jpg, *.jpeg)",
              extensions: ["pdf", "png", "jpg", "jpeg"]
            }
          ]
        });

        if (result.canceled || result.filePaths.length === 0) {
          return [];
        }

        const descriptors: DocumentDescriptor[] = [];
        for (const filePath of result.filePaths) {
          try {
            const descriptor = await this.workspaceManager.registerDocument(filePath);
            if (descriptor) {
              descriptors.push(descriptor);
            }
          } catch (err) {
            console.warn(`[documents:select] Skipped '${filePath}':`, err);
          }
        }

        return descriptors;
      }
    );

    // 2b. Retrieve Document Binary Safely
    ipcMain.handle(
      "documents:get-binary",
      async (event, documentId: unknown): Promise<Uint8Array | null> => {
        this.validateSender(event);

        if (typeof documentId !== "string" || !documentId || documentId.length > 256) {
          throw new Error("Invalid document identifier.");
        }

        const buffer = await this.workspaceManager.getDocumentContent(documentId);
        if (!buffer) {
          return null;
        }

        return new Uint8Array(buffer);
      }
    );

    // 3. Create Packet
    ipcMain.handle(
      "packet:create",
      async (event, options: unknown): Promise<PacketDescriptor> => {
        this.validateSender(event);

        if (!options || typeof options !== "object") {
          throw new Error("Invalid parameters: options object is required.");
        }

        const { documentIds, schemeId, asOf } = options as CreatePacketOptions;
        if (!Array.isArray(documentIds) || documentIds.length === 0) {
          throw new Error("Invalid parameters: documentIds must be a non-empty array.");
        }

        for (const id of documentIds) {
          if (typeof id !== "string" || !id.startsWith("doc-")) {
            throw new Error(`Invalid document ID format: '${id}'`);
          }
        }

        const scheme = typeof schemeId === "string" && schemeId.trim() ? schemeId.trim() : "generic.demo";
        const dateStr =
          typeof asOf === "string" && /^\d{4}-\d{2}-\d{2}$/.test(asOf)
            ? asOf
            : undefined;

        return await this.workspaceManager.createPacket(documentIds, scheme, dateStr);
      }
    );

    // 4. Start Audit
    ipcMain.handle(
      "audit:start",
      async (event, packetId: unknown): Promise<AuditStatusResponse> => {
        this.validateSender(event);

        if (typeof packetId !== "string" || !packetId.startsWith("pkt-")) {
          throw new Error("Invalid packetId parameter.");
        }

        const existing = this.auditResults.get(packetId);
        if (existing && existing.status === "running") {
          return existing;
        }

        const packet = this.workspaceManager.getStoredPacket(packetId);
        if (!packet) {
          throw new Error(`Packet '${packetId}' does not exist or has expired.`);
        }

        // Set initial running status
        const initialStatus: AuditStatusResponse = {
          jobId: `job-${packetId}`,
          packetId,
          status: "running",
          progress: {
            jobId: `job-${packetId}`,
            stage: "intake",
            completed: 1,
            total: 5,
            percent: 20
          }
        };
        this.auditResults.set(packetId, initialStatus);

        // Execute audit in sidecar
        const finalStatus = await this.sidecarManager.executeAudit(
          packet.workspaceDir,
          packetId,
          packet.asOf,
          packet.schemeId
        );

        // Concurrency guard: check if the packet was cancelled in flight
        const currentStored = this.auditResults.get(packetId);
        if (currentStored && currentStored.status === "cancelled") {
          return currentStored;
        }

        this.auditResults.set(packetId, finalStatus);
        return finalStatus;
      }
    );

    // 5. Cancel Audit
    ipcMain.handle(
      "audit:cancel",
      async (event, packetId: unknown): Promise<AuditStatusResponse> => {
        this.validateSender(event);

        if (
          typeof packetId !== "string" ||
          (!packetId.startsWith("pkt-") && !packetId.startsWith("app-"))
        ) {
          throw new Error("Invalid packetId parameter.");
        }

        const cancelGen = packetId.startsWith("app-")
          ? this.getWorkflowAuditGeneration(packetId)
          : undefined;
        const cancelledStatus = await this.sidecarManager.cancelAudit(packetId);
        if (cancelledStatus.status === "cancelled") {
          this.auditResults.set(packetId, cancelledStatus);
          if (packetId.startsWith("pkt-")) {
            await this.workspaceManager.cleanPacket(packetId);
          } else if (
            packetId.startsWith("app-") &&
            this.getWorkflowAuditGeneration(packetId) === cancelGen
          ) {
            try {
              const session = (await this.sidecarManager.getWorkflowSession(packetId)) as {
                as_of?: string;
                audit_stale?: boolean;
                audit_result?: unknown;
              } | null;
              if (
                this.getWorkflowAuditGeneration(packetId) === cancelGen &&
                session?.audit_result != null &&
                session.audit_stale !== true
              ) {
                const validated = assertRedactedAuditResult(session.audit_result);
                if (session.as_of) {
                  this.workflowAsOfByApp.set(packetId, session.as_of);
                }
                this.auditResults.set(packetId, {
                  jobId: cancelledStatus.jobId,
                  packetId,
                  status: "completed",
                  result: validated
                });
              }
            } catch {
              // Keep cancelledStatus if session inspection fails
            }
          }
        }

        return cancelledStatus;
      }
    );

    // 6. Get Audit Status
    ipcMain.handle(
      "audit:get-status",
      async (event, packetId: unknown): Promise<AuditStatusResponse> => {
        this.validateSender(event);

        if (typeof packetId !== "string") {
          throw new Error("Invalid packetId parameter.");
        }

        const existing = this.auditResults.get(packetId);
        if (existing) {
          return existing;
        }

        const packet = this.workspaceManager.getStoredPacket(packetId);
        if (packet) {
          return {
            jobId: `job-${packetId}`,
            packetId,
            status: "staged"
          };
        }

        return {
          jobId: `job-unknown`,
          packetId,
          status: "idle"
        };
      }
    );

    // 7. Export Report
    ipcMain.handle(
      "report:export",
      async (event, options: unknown): Promise<ExportReportResult> => {
        this.validateSender(event);

        if (!options || typeof options !== "object" || Array.isArray(options)) {
          throw new Error("Invalid export options.");
        }

        const { packetId, format } = options as ExportReportOptions;
        if (typeof packetId !== "string" || !packetId.trim()) {
          throw new Error("Invalid packetId.");
        }
        if (format !== "json" && format !== "markdown") {
          throw new Error("Invalid export format. Expected 'json' or 'markdown'.");
        }

        const statusResponse = this.auditResults.get(packetId);
        if (!statusResponse || !statusResponse.result) {
          throw new Error("No completed audit result available to export.");
        }

        const result: RedactedAuditResult = assertRedactedAuditResult(statusResponse.result);
        const extension = format === "markdown" ? "md" : "json";

        const focusedWindow = BrowserWindow.getFocusedWindow();
        const saveDialog = await dialog.showSaveDialog(focusedWindow || undefined as any, {
          title: `Export Audit Report (${format.toUpperCase()})`,
          defaultPath: `docuready_report_${packetId}.${extension}`,
          filters: [
            format === "markdown"
              ? { name: "Markdown (*.md)", extensions: ["md"] }
              : { name: "JSON (*.json)", extensions: ["json"] }
          ]
        });

        if (saveDialog.canceled || !saveDialog.filePath) {
          return { ok: false, cancelled: true };
        }

        let content = "";
        if (format === "markdown") {
          content = this.generateMarkdownReport(result);
        } else {
          content = JSON.stringify(result, null, 2);
        }

        await fs.writeFile(saveDialog.filePath, content, "utf-8");
        return { ok: true, filePath: saveDialog.filePath };
      }
    );

    // 7b. Get Diagnostic Report
    ipcMain.handle(
      "diagnostics:get-report",
      async (event): Promise<DiagnosticReport> => {
        this.validateSender(event);

        const health = await this.sidecarManager.getHealth();
        const sidecarType = this.sidecarManager.getSidecarType();
        const isPackaged = !this.isDevelopment;

        return {
          timestamp: new Date().toISOString(),
          appVersion: "0.1.0",
          platform: process.platform,
          arch: process.arch,
          isPackaged,
          sidecarType,
          protocolVersion: health.protocol || 1,
          engineVersion: health.engineVersion || "0.1.0",
          pythonVersion: health.pythonVersion || "unknown",
          pdfBackend: health.pdfBackend || "pymupdf",
          ocrAvailable: health.ocrAvailable,
          ocrLanguages: health.ocrLanguages || ["eng"],
          ocrSource: health.ocrSource,
          isBundled: health.isBundled,
          tesseractVersion: health.tesseractVersion,
          tesseractPath: health.tesseractPath,
          workspaceHealth: {
            status: "healthy",
            staleWorkspacesCleaned: 0,
            activeWorkspacesCount: this.workspaceManager.getActiveWorkspaceCount()
          },
          resourceStatus: {
            sidecarExecutableFound: sidecarType === "packaged_binary",
            tesseractFound: health.ocrAvailable
          }
        };
      }
    );

    // 8. Clear Session
    ipcMain.handle("session:clear", async (event): Promise<ClearSessionResult> => {
      this.validateSender(event);

      if (this.sidecarManager.isRunning()) {
        const cancelRes = await this.sidecarManager.cancelAudit("all");
        if (cancelRes.status === "failed" && cancelRes.error?.code !== "NO_ACTIVE_AUDIT") {
          throw new Error(cancelRes.error?.message || "Failed to cancel active audits before clearing session.");
        }
        await this.sidecarManager.clearWorkflowSessions();
      }

      this.auditResults.clear();
      this.workflowAuditGenerations.clear();
      this.workflowAsOfByApp.clear();
      const cleaned = await this.workspaceManager.clearAll();

      return {
        ok: true,
        cleanedWorkspaces: cleaned
      };
    });

    // Forward progress events from sidecar to all open windows
    this.sidecarManager.on("progress", (progress: AuditProgress) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) {
          window.webContents.send("audit:progress", progress);
        }
      }
    });

    this.sidecarManager.on("sidecar-exited", () => {
      this.workspaceManager.releaseAllPendingReservations?.();
    });
  }

  private generateMarkdownReport(result: RedactedAuditResult): string {
    const lines: string[] = [];
    lines.push(`# DocuReady Pre-Flight Audit Report`);
    lines.push(``);
    lines.push(`**Generated:** \`${new Date().toISOString()}\`  `);
    lines.push(`**Packet ID:** \`${result.packet_id}\`  `);
    lines.push(`**Scheme:** ${result.scheme_name}  `);
    lines.push(`**Effective Date:** ${result.as_of || "N/A"}  `);
    lines.push(`**Readiness Score:** **${result.readiness_score}/100**  `);
    lines.push(`**Overall Status:** \`${result.overall_status}\`  `);
    lines.push(``);
    lines.push(`---`);
    lines.push(``);
    lines.push(`## Statutory Notice & Disclaimer`);
    lines.push(``);
    lines.push(
      `> **IMPORTANT NOTICE:** This report is an applicant-side clerical pre-flight check executed entirely on local hardware. DocuReady is an offline assistive tool and does NOT represent official government approval, statutory eligibility verification, or guaranteed admission/disbursement by any government authority or portal.`
    );
    lines.push(``);
    lines.push(`## Findings Summary`);
    lines.push(``);
    lines.push(`| Status | Count | Description |`);
    lines.push(`|---|---|---|`);
    for (const [k, v] of Object.entries(result.summary_counts || {})) {
      let desc = "Evaluated requirement";
      if (k === "FAIL" || k === "MISSING") desc = "Critical defect or missing document requiring resolution";
      else if (k === "WARN") desc = "Warning or soft advisory requiring attention";
      else if (k === "REVIEW") desc = "Clerical review item; automated engine conservatively abstained";
      else if (k === "PASS") desc = "Fully verified against statutory rules";
      lines.push(`| **${k}** | ${v} | ${desc} |`);
    }
    lines.push(``);
    lines.push(`## Detailed Rule Evaluations`);
    lines.push(``);

    for (const finding of result.findings) {
      const statusIcon =
        finding.status === "PASS"
          ? "✅"
          : finding.status === "WARN"
          ? "⚠️"
          : finding.status === "REVIEW"
          ? "🔍"
          : "❌";

      lines.push(`### ${statusIcon} ${finding.rule_name} (\`${finding.rule_id}\`)`);
      lines.push(`- **Status:** \`${finding.status}\` | **Severity:** ${finding.severity}`);
      lines.push(`- **Field:** \`${finding.field}\``);
      if (finding.documents_involved && finding.documents_involved.length > 0) {
        lines.push(`- **Documents Involved:** ${finding.documents_involved.join(", ")}`);
      }
      if (finding.reason_code) {
        lines.push(`- **Reason Code:** \`${finding.reason_code}\``);
      }
      if (finding.match_grade) {
        lines.push(`- **Match Grade:** \`${finding.match_grade}\``);
      }
      if (finding.message) {
        lines.push(`- **Explanation:** ${finding.message}`);
      }
      if (finding.remediation) {
        lines.push(`- **Remediation Action:** ${finding.remediation}`);
      }
      if (finding.statutory_reference) {
        lines.push(`- **Statutory Reference:** ${finding.statutory_reference}`);
      }
      lines.push(``);
    }

    lines.push(`---`);
    lines.push(`*Report compiled by DocuReady Offline Pre-Flight Engine. Zero applicant data transmitted.*`);
    return lines.join("\n");
  }
}
