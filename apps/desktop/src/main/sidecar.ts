import { ChildProcess, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { EventEmitter } from "node:events";
import { fileURLToPath } from "node:url";
import {
  assertRedactedAuditResult,
  type AuditProgress,
  type AuditStatusResponse,
  type EngineHealth,
  type RedactedAuditResult
} from "../shared/types.ts";

// Electron Forge/Vite emits the main process as CommonJS (.cjs).
// In that runtime import.meta.url is undefined; __dirname is the bundle path.
// When running in Node ESM (e.g. tests), __dirname is undefined; import.meta.url is used.
function getCurrentDir(): string {
  if (typeof __dirname !== "undefined" && __dirname) {
    return __dirname;
  }
  if (typeof import.meta !== "undefined" && import.meta && import.meta.url) {
    try {
      return path.dirname(fileURLToPath(import.meta.url));
    } catch {
      // Fallback if import.meta.url cannot be converted
    }
  }
  return process.cwd();
}

const currentDir = getCurrentDir();

function getIsPackaged(): boolean {
  if (typeof process !== "undefined" && process.versions && process.versions.electron) {
    try {
      if (typeof require !== "undefined") {
        const electron = require("electron");
        const app = electron?.app || electron?.default?.app;
        return Boolean(app?.isPackaged);
      }
    } catch {
      return false;
    }
  }
  return false;
}

export interface SidecarRequest {
  protocol: number;
  id: string;
  method: string;
  params: Record<string, unknown>;
}

export interface SidecarResponse {
  protocol: number;
  id?: string;
  ok: boolean;
  result?: Record<string, unknown>;
  error?: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export class UnconfirmedWorkflowUploadError extends Error {}

export type ReplacementOutcome =
  | "REJECTED_BEFORE_COMMIT"
  | "COMMITTED_REAUDITED"
  | "COMMITTED_NO_REAUDIT"
  | "COMMITTED_REAUDIT_FAILED"
  | "COMMITTED_REAUDIT_CANCELLED"
  | "OUTCOME_UNKNOWN";

export class ReplacementOutcomeError extends Error {
  public readonly outcome: ReplacementOutcome;
  public readonly session?: unknown;
  public readonly code?: string;

  constructor(
    message: string,
    outcome: ReplacementOutcome,
    options?: { session?: unknown; code?: string; cause?: unknown }
  ) {
    super(message, options?.cause !== undefined ? { cause: options.cause } : undefined);
    this.name = "ReplacementOutcomeError";
    this.outcome = outcome;
    this.session = options?.session;
    this.code = options?.code;
  }
}

export class SidecarManager extends EventEmitter {
  private child: ChildProcess | null = null;
  private pendingRequests: Map<
    string,
    {
      resolve: (value: SidecarResponse) => void;
      reject: (reason: Error) => void;
      timeoutTimer: NodeJS.Timeout;
      markSettled: (reason: "replied" | "exited") => void;
    }
  > = new Map();
  private pendingAuditsByReqId: Map<
    string,
    {
      targetId: string;
      jobId: string;
      settled: Promise<"replied" | "exited">;
      markSettled: (reason: "replied" | "exited") => void;
      cancelling?: boolean;
      timedOutError?: Error;
    }
  > = new Map();
  private activeAuditReqIdsByTarget: Map<string, string[]> = new Map();
  private lateSettlersByReqId: Map<string, (reason: "replied" | "exited") => void> = new Map();
  private sidecarScriptPath: string;
  private sidecarBinaryPath: string | null = null;
  private workspaceRoot: string;
  private isShuttingDown: boolean = false;
  private currentAuditJobId: string | null = null;
  private startPromise: Promise<void> | null = null;
  private requireBundledRuntime: boolean;

  constructor(workspaceRoot: string, customSidecarPath?: string, requireBundledRuntime: boolean = false) {
    super();
    this.workspaceRoot = workspaceRoot;
    this.requireBundledRuntime = requireBundledRuntime;
    if (customSidecarPath) {
      if (customSidecarPath.endsWith(".py")) {
        this.sidecarScriptPath = customSidecarPath;
        this.sidecarBinaryPath = null;
      } else {
        this.sidecarBinaryPath = customSidecarPath;
        this.sidecarScriptPath = "";
      }
    } else {
      const target = this.resolveSidecarTarget();
      this.sidecarBinaryPath = target.binaryPath;
      this.sidecarScriptPath = target.scriptPath;
    }
  }

  private resolveSidecarTarget(): { binaryPath: string | null; scriptPath: string } {
    const isWindows = process.platform === "win32";
    const exeName = isWindows ? "docuready_sidecar.exe" : "docuready_sidecar";

    // 1. Explicit env var override
    if (process.env.DOCUREADY_SIDECAR_EXECUTABLE) {
      const explicit = path.resolve(process.env.DOCUREADY_SIDECAR_EXECUTABLE);
      if (fs.existsSync(explicit)) {
        return { binaryPath: explicit, scriptPath: "" };
      }
    }

    // 2. Electron packaged resources
    const resourcesPath = (process as any).resourcesPath;
    if (resourcesPath) {
      const candidates = [
        path.join(resourcesPath, "sidecar", exeName),
        path.join(resourcesPath, "docuready_sidecar", exeName),
        path.join(resourcesPath, exeName),
      ];
      for (const cand of candidates) {
        if (fs.existsSync(cand)) {
          return { binaryPath: cand, scriptPath: "" };
        }
      }
    }

    // 3. Search up from currentDir
    let cur = currentDir;
    let foundBinary: string | null = null;
    let foundScript: string | null = null;

    while (cur !== path.dirname(cur)) {
      const binaryCandidate1 = path.join(cur, "sidecar", "dist", "docuready_sidecar", exeName);
      const binaryCandidate2 = path.join(cur, "dist", "docuready_sidecar", exeName);
      if (!foundBinary && fs.existsSync(binaryCandidate1)) {
        foundBinary = binaryCandidate1;
      } else if (!foundBinary && fs.existsSync(binaryCandidate2)) {
        foundBinary = binaryCandidate2;
      }
      const scriptCandidate = path.join(cur, "sidecar", "docuready_sidecar.py");
      if (!foundScript && fs.existsSync(scriptCandidate)) {
        foundScript = scriptCandidate;
      }
      cur = path.dirname(cur);
    }

    return {
      binaryPath: foundBinary,
      scriptPath: foundScript || path.resolve(currentDir, "../../../sidecar/docuready_sidecar.py")
    };
  }

  public getSidecarType(): "packaged_binary" | "python_script" {
    return this.sidecarBinaryPath && fs.existsSync(this.sidecarBinaryPath)
      ? "packaged_binary"
      : "python_script";
  }

  public getSidecarBinaryPath(): string | null {
    return this.sidecarBinaryPath;
  }

  public getScriptPath(): string {
    return this.sidecarScriptPath;
  }

  public async start(): Promise<void> {
    if (this.child && !this.child.killed) return;
    if (this.startPromise) return this.startPromise;

    this.startPromise = this.startInternal();
    try {
      await this.startPromise;
    } finally {
      this.startPromise = null;
    }
  }

  private async startInternal(): Promise<void> {
    this.isShuttingDown = false;
    const isBinary = Boolean(this.sidecarBinaryPath && fs.existsSync(this.sidecarBinaryPath));

    // Packaged builds must be self-contained. A host-Python fallback makes a
    // broken installer appear to launch but fail later on clean machines.
    if ((this.requireBundledRuntime || getIsPackaged()) && !isBinary) {
      throw new Error(
        `The packaged DocuReady sidecar was not found. Expected ${process.platform === "win32" ? "docuready_sidecar.exe" : "docuready_sidecar"} under the application resources directory.`
      );
    }

    const command = isBinary
      ? this.sidecarBinaryPath!
      : (process.env.PYTHON_EXECUTABLE || "python");

    const args = isBinary ? [] : ["-u", this.sidecarScriptPath];

    const resourcesPath = (process as any).resourcesPath;
    let bundledTesseractPath: string | undefined;
    let bundledTessdataPath: string | undefined;

    const tesseractCandidates = [
      resourcesPath ? path.join(resourcesPath, "docuready_sidecar", "tesseract", process.platform === "win32" ? "tesseract.exe" : "tesseract") : null,
      resourcesPath ? path.join(resourcesPath, "tesseract", process.platform === "win32" ? "tesseract.exe" : "tesseract") : null,
      this.sidecarBinaryPath ? path.join(path.dirname(this.sidecarBinaryPath), "tesseract", process.platform === "win32" ? "tesseract.exe" : "tesseract") : null,
      path.resolve(currentDir, "../../sidecar/dist/docuready_sidecar/tesseract/tesseract.exe"),
      path.resolve(currentDir, "../../../sidecar/dist/docuready_sidecar/tesseract/tesseract.exe"),
    ];

    for (const cand of tesseractCandidates) {
      if (cand && fs.existsSync(cand)) {
        bundledTesseractPath = cand;
        const tessdata = path.join(path.dirname(cand), "tessdata");
        if (fs.existsSync(tessdata)) {
          bundledTessdataPath = tessdata;
        }
        break;
      }
    }

    const child = spawn(command, args, {
      env: {
        ...process.env,
        PYTHONUNBUFFERED: "1",
        PYTHONIOENCODING: "utf-8",
        PYTHONUTF8: "1",
        DOCUREADY_WORKSPACE_ROOT: this.workspaceRoot,
        DOCUREADY_RESOURCES_DIR: resourcesPath || path.resolve(currentDir, "../../.."),
        ...(bundledTesseractPath ? { DOCUREADY_TESSERACT_PATH: bundledTesseractPath } : {}),
        ...(bundledTessdataPath ? { TESSDATA_PREFIX: bundledTessdataPath } : {}),
        ...(this.requireBundledRuntime ? { DOCUREADY_REQUIRE_BUNDLED_OCR: "1" } : {})
      },
      stdio: ["pipe", "pipe", "pipe"]
    });

    this.child = child;

    if (!child.stdout || !child.stdin) {
      this.child = null;
      child.kill();
      throw new Error("Failed to initialize sidecar process stdio.");
    }

    const rl = readline.createInterface({
      input: child.stdout,
      terminal: false
    });

    rl.on("line", (line: string) => {
      this.handleStdoutLine(line);
    });

    child.stderr?.on("data", (chunk: Buffer) => {
      // Diagnostics only, no raw PII logged
      const msg = chunk.toString("utf-8").trim();
      if (msg) {
        console.error(`[sidecar:stderr] ${msg}`);
      }
    });

    child.on("error", (err: Error) => {
      console.error("[sidecar:process error]", err);
      this.rejectAllPending(new Error(`Sidecar process error: ${err.message}`), { childExited: false });
    });

    await new Promise<void>((resolve, reject) => {
      const onSpawn = () => {
        child.removeListener("error", onSpawnError);
        resolve();
      };
      const onSpawnError = (err: Error) => {
        child.removeListener("spawn", onSpawn);
        if (this.child === child) this.child = null;
        reject(new Error(`Unable to start DocuReady sidecar '${command}': ${err.message}`));
      };
      child.once("spawn", onSpawn);
      child.once("error", onSpawnError);
    });

    child.on("exit", (code: number | null, signal: string | null) => {
      const isCurrentChild = this.child === child;
      if (isCurrentChild) {
        this.child = null;
      }
      if (isCurrentChild) {
        if (!this.isShuttingDown) {
          console.warn(`[sidecar:exit] Process exited with code ${code}, signal ${signal}`);
          const exitErr = new Error(`Sidecar process exited unexpectedly (code: ${code}, signal: ${signal})`);
          this.rejectAllPending(exitErr, { childExited: true });
          this.emit("sidecar-exited", exitErr);
        } else {
          this.settleLateRequests("exited");
        }
      }
    });
  }

  private settleLateRequests(reason: "replied" | "exited"): void {
    for (const markSettled of Array.from(this.lateSettlersByReqId.values())) {
      markSettled(reason);
    }
    this.lateSettlersByReqId.clear();
  }

  private rejectAllPending(err: Error, options: { childExited?: boolean } = {}): void {
    const childExited = options.childExited ?? true;
    for (const [id, req] of Array.from(this.pendingRequests.entries())) {
      clearTimeout(req.timeoutTimer);
      this.pendingRequests.delete(id);
      if (childExited) {
        this.clearActiveAuditByReqId(id, "exited");
        req.reject(err);
        req.markSettled("exited");
      } else {
        this.lateSettlersByReqId.set(id, req.markSettled);
        req.reject(err);
      }
    }
    if (childExited) {
      for (const entry of Array.from(this.pendingAuditsByReqId.values())) {
        entry.markSettled("exited");
      }
      this.pendingAuditsByReqId.clear();
      this.activeAuditReqIdsByTarget.clear();
      this.settleLateRequests("exited");
    }
  }

  private handleStdoutLine(line: string): void {
    const trimmed = line.trim();
    if (!trimmed) return;

    try {
      const data = JSON.parse(trimmed);

      // Handle Progress event
      if (data.event === "progress") {
        const progress: AuditProgress = {
          jobId: data.job_id,
          stage: data.stage || "processing",
          completed: data.completed || 0,
          total: data.total || 1,
          percent: Math.min(
            100,
            Math.round(((data.completed || 0) / (data.total || 1)) * 100)
          )
        };
        this.emit("progress", progress);
        return;
      }

      // Handle correlated response
      const reqId = data.id;
      if (reqId && this.pendingRequests.has(reqId)) {
        const pending = this.pendingRequests.get(reqId)!;
        clearTimeout(pending.timeoutTimer);
        this.pendingRequests.delete(reqId);
        this.lateSettlersByReqId.delete(reqId);
        this.clearActiveAuditByReqId(reqId, "replied");
        pending.resolve(data as SidecarResponse);
        pending.markSettled("replied");
        return;
      }
      if (reqId && this.pendingAuditsByReqId.has(reqId)) {
        this.lateSettlersByReqId.delete(reqId);
        this.clearActiveAuditByReqId(reqId, "replied");
        return;
      }
      if (reqId && this.lateSettlersByReqId.has(reqId)) {
        const markSettled = this.lateSettlersByReqId.get(reqId)!;
        this.lateSettlersByReqId.delete(reqId);
        markSettled("replied");
        return;
      }
    } catch {
      console.error("[sidecar:parse_error] Invalid JSON from sidecar stdout");
    }
  }

  public isRunning(): boolean {
    return Boolean(this.child && !this.child.killed);
  }

  private clearActiveAuditByReqId(reqId: string, reason: "replied" | "exited" = "exited"): void {
    const entry = this.pendingAuditsByReqId.get(reqId);
    if (!entry) {
      return;
    }
    this.pendingAuditsByReqId.delete(reqId);
    const list = this.activeAuditReqIdsByTarget.get(entry.targetId);
    if (list) {
      const next = list.filter((id) => id !== reqId);
      if (next.length > 0) {
        this.activeAuditReqIdsByTarget.set(entry.targetId, next);
      } else {
        this.activeAuditReqIdsByTarget.delete(entry.targetId);
      }
    }
    entry.markSettled(reason);
  }

  private rejectPendingRequest(reqId: string, error: Error): boolean {
    const pending = this.pendingRequests.get(reqId);
    if (!pending) {
      return false;
    }
    clearTimeout(pending.timeoutTimer);
    this.pendingRequests.delete(reqId);
    this.clearActiveAuditByReqId(reqId, "exited");
    pending.reject(error);
    pending.markSettled("exited");
    return true;
  }

  public async sendRequest(
    method: string,
    params: Record<string, unknown> = {},
    timeoutMs: number = 60000,
    options?: {
      cancelTargetId?: string;
      jobId?: string;
      onDispatched?: (settled: Promise<"replied" | "exited">) => void;
    }
  ): Promise<SidecarResponse> {
    if (!this.child || this.child.killed) {
      await this.start();
    }

    if (!this.child || !this.child.stdin || !this.child.stdin.writable) {
      throw new Error("Sidecar child process is not writable.");
    }

    const id = `req-${crypto.randomUUID()}`;
    const payload: SidecarRequest = {
      protocol: 1,
      id,
      method,
      params
    };

    return new Promise((resolve, reject) => {
      let markSettled!: (reason: "replied" | "exited") => void;
      const settled = new Promise<"replied" | "exited">((r) => {
        markSettled = r;
      });

      const timeoutTimer = setTimeout(() => {
        const auditEntry = this.pendingAuditsByReqId.get(id);
        const timeoutErr = new Error(`Sidecar request '${method}' timed out after ${timeoutMs}ms`);
        if (auditEntry) {
          if (auditEntry.cancelling) {
            auditEntry.timedOutError = timeoutErr;
            return;
          }
          this.pendingRequests.delete(id);
          reject(timeoutErr);
          return;
        }
        this.pendingRequests.delete(id);
        this.lateSettlersByReqId.set(id, markSettled);
        reject(timeoutErr);
      }, timeoutMs);

      this.pendingRequests.set(id, { resolve, reject, timeoutTimer, markSettled });
      if (options?.cancelTargetId) {
        const targetId = options.cancelTargetId;
        this.pendingAuditsByReqId.set(id, {
          targetId,
          jobId: options.jobId || `job-${targetId}`,
          settled,
          markSettled
        });
        const existingList = this.activeAuditReqIdsByTarget.get(targetId) || [];
        existingList.push(id);
        this.activeAuditReqIdsByTarget.set(targetId, existingList);
      }

      try {
        this.child!.stdin!.write(JSON.stringify(payload) + "\n");
        options?.onDispatched?.(settled);
      } catch (err) {
        clearTimeout(timeoutTimer);
        this.pendingRequests.delete(id);
        this.clearActiveAuditByReqId(id, "exited");
        reject(err instanceof Error ? err : new Error(String(err)));
        markSettled("exited");
      }
    });
  }

  public async getHealth(timeoutMs: number = 30000): Promise<EngineHealth> {
    try {
      const res = await this.sendRequest("health", {}, timeoutMs);
      if (res.ok && res.result) {
        return {
          ok: true,
          sidecar: String(res.result.sidecar || "docuready-python"),
          protocol: Number(res.result.protocol || 1),
          engineVersion: String(res.result.engine_version || "0.1.0"),
          pythonVersion: String(res.result.python || "unknown"),
          pdfBackend: String(res.result.pdf_backend || "pymupdf"),
          ocrAvailable: Boolean(res.result.ocr_available),
          ocrLanguages: Array.isArray(res.result.ocr_languages)
            ? (res.result.ocr_languages as string[])
            : ["eng"],
          ocrSource: String(res.result.ocr_source || "none"),
          isBundled: Boolean(res.result.is_bundled),
          ocrError: res.result.ocr_error ? String(res.result.ocr_error) : undefined,
          tesseractVersion: res.result.tesseract_version
            ? String(res.result.tesseract_version)
            : undefined,
          tesseractPath: res.result.tesseract_path
            ? String(res.result.tesseract_path)
            : undefined,
          status: "healthy"
        };
      }
      return {
        ok: false,
        sidecar: "unknown",
        protocol: 1,
        engineVersion: "unknown",
        pythonVersion: "unknown",
        pdfBackend: "unknown",
        ocrAvailable: false,
        status: "unhealthy",
        error: res.error?.message || "Health check failed."
      };
    } catch (err) {
      return {
        ok: false,
        sidecar: "unknown",
        protocol: 1,
        engineVersion: "unknown",
        pythonVersion: "unknown",
        pdfBackend: "unknown",
        ocrAvailable: false,
        status: "error",
        error: err instanceof Error ? err.message : String(err)
      };
    }
  }

  public async listSchemes(): Promise<unknown[]> {
    const response = await this.sendRequest("list_schemes", {}, 15000);
    if (!response.ok) {
      throw new Error(response.error?.message || "Failed to list available schemes.");
    }
    return Array.isArray(response.result?.schemes) ? response.result.schemes : [];
  }

  private validateWorkflowSession(session: unknown): unknown {
    if (!session || typeof session !== "object" || Array.isArray(session)) {
      throw new Error("Invalid workflow session payload received from sidecar.");
    }
    const auditResult = (session as { audit_result?: unknown }).audit_result;
    if (auditResult !== undefined && auditResult !== null) {
      assertRedactedAuditResult(auditResult);
    }
    return session;
  }

  public async startApplication(schemeId: string, asOf?: string): Promise<unknown> {
    const response = await this.sendRequest(
      "workflow_start",
      { scheme_id: schemeId, ...(asOf ? { as_of: asOf } : {}) },
      15000
    );
    if (!response.ok || !response.result?.session) {
      throw new Error(response.error?.message || "Failed to start application.");
    }
    return this.validateWorkflowSession(response.result.session);
  }

  public async selectScheme(appId: string, schemeId: string): Promise<unknown> {
    const response = await this.sendRequest(
      "workflow_select_scheme",
      { app_id: appId, scheme_id: schemeId },
      15000
    );
    if (!response.ok || !response.result?.session) {
      throw new Error(response.error?.message || "Failed to select scheme.");
    }
    return this.validateWorkflowSession(response.result.session);
  }

  public async addWorkflowDocuments(
    appId: string,
    filePaths: string[],
    options?: { onDispatched?: (settled: Promise<"replied" | "exited">) => void }
  ): Promise<unknown> {
    let dispatched = false;
    let response: SidecarResponse;
    try {
      response = await this.sendRequest(
        "workflow_add_documents",
        { app_id: appId, file_paths: filePaths },
        30000,
        {
          onDispatched: (settled) => {
            dispatched = true;
            options?.onDispatched?.(settled);
          }
        }
      );
    } catch (err) {
      if (dispatched) {
        throw new UnconfirmedWorkflowUploadError((err as Error).message, { cause: err });
      }
      throw err;
    }

    if (response.ok === false) {
      const { code, message } = response.error ?? {};
      // These errors reject the request before Python starts writing files.
      const ErrorType = code && [
        "SESSION_EXPIRED", "WORKSPACE_VIOLATION", "AUDIT_CANCELLED",
        "INVALID_PROTOCOL_VERSION", "INVALID_REQUEST", "UNSUPPORTED_METHOD"
      ].includes(code) ? Error : UnconfirmedWorkflowUploadError;
      throw new ErrorType(message || "Failed to add workflow documents.");
    }

    const accepted = (response.result?.upload as { accepted?: unknown } | undefined)?.accepted;
    if (response.ok !== true || !Array.isArray(accepted) || accepted.some((name) => typeof name !== "string")) {
      throw new UnconfirmedWorkflowUploadError("Invalid workflow upload result received from sidecar.");
    }
    try {
      this.validateWorkflowSession(response.result?.session);
    } catch (err) {
      throw new UnconfirmedWorkflowUploadError((err as Error).message, { cause: err });
    }
    return response.result;
  }

  public async validateWorkflowDocuments(appId: string, asOf?: string): Promise<unknown> {
    const response = await this.sendRequest(
      "workflow_validate",
      { app_id: appId, ...(asOf ? { as_of: asOf } : {}) },
      60000,
      { cancelTargetId: appId }
    );
    if (!response.ok || !response.result?.session) {
      throw new Error(response.error?.message || "Failed to validate workflow documents.");
    }
    return this.validateWorkflowSession(response.result.session);
  }

  public async executeWorkflowScheme(appId: string, asOf?: string): Promise<unknown> {
    const response = await this.sendRequest(
      "workflow_execute",
      { app_id: appId, ...(asOf ? { as_of: asOf } : {}) },
      120000,
      { cancelTargetId: appId }
    );
    if (!response.ok || !response.result?.session) {
      throw new Error(response.error?.message || "Failed to execute scheme.");
    }
    return this.validateWorkflowSession(response.result.session);
  }

  public async replaceWorkflowDocument(
    appId: string,
    filePath: string,
    options: {
      targetDocId?: string;
      slotId?: string;
      reaudit?: boolean;
      onDispatched?: (settled: Promise<"replied" | "exited">) => void;
    }
  ): Promise<unknown> {
    const reaudit = options.reaudit ?? true;
    const payload: Record<string, unknown> = {
      app_id: appId,
      file_path: filePath,
      reaudit
    };
    if (options.targetDocId !== undefined) {
      payload.target_doc_id = options.targetDocId;
    }
    if (options.slotId !== undefined) {
      payload.slot_id = options.slotId;
    }

    let dispatched = false;
    let response: SidecarResponse;
    try {
      response = await this.sendRequest(
        "workflow_replace_document",
        payload,
        120000,
        {
          ...(reaudit ? { cancelTargetId: appId } : {}),
          onDispatched: (settled) => {
            dispatched = true;
            options.onDispatched?.(settled);
          }
        }
      );
    } catch (err) {
      if (dispatched) {
        throw new ReplacementOutcomeError(
          err instanceof Error ? err.message : String(err),
          "OUTCOME_UNKNOWN",
          { cause: err }
        );
      }
      throw err;
    }

    if (!response.ok || !response.result?.session) {
      const code = response.error?.code;
      const msg = response.error?.message || "Failed to replace workflow document.";
      const details = response.error?.details as
        | { replacement_outcome?: string; committed?: boolean; session?: unknown }
        | undefined;
      if (
        details?.committed === true ||
        details?.replacement_outcome === "COMMITTED_REAUDIT_FAILED" ||
        details?.replacement_outcome === "COMMITTED_REAUDIT_CANCELLED"
      ) {
        const outcome: ReplacementOutcome =
          details.replacement_outcome === "COMMITTED_REAUDIT_CANCELLED" || code === "AUDIT_CANCELLED"
            ? "COMMITTED_REAUDIT_CANCELLED"
            : "COMMITTED_REAUDIT_FAILED";
        let validatedSession: unknown;
        if (details.session != null) {
          try {
            validatedSession = this.validateWorkflowSession(details.session);
          } catch {
            validatedSession = undefined;
          }
        }
        throw new ReplacementOutcomeError(msg, outcome, {
          session: validatedSession,
          code
        });
      }

      if (
        details?.committed === false ||
        details?.replacement_outcome === "REJECTED_BEFORE_COMMIT" ||
        (code != null &&
          [
            "SESSION_EXPIRED",
            "WORKSPACE_VIOLATION",
            "INVALID_REQUEST",
            "UNSUPPORTED_METHOD",
            "INVALID_PROTOCOL_VERSION",
            "VALIDATION_ERROR",
            "VALUE_ERROR",
            "KEY_ERROR",
            "AUDIT_CANCELLED"
          ].includes(code))
      ) {
        throw new ReplacementOutcomeError(msg, "REJECTED_BEFORE_COMMIT", { code });
      }

      throw new ReplacementOutcomeError(
        msg,
        dispatched ? "OUTCOME_UNKNOWN" : "REJECTED_BEFORE_COMMIT",
        { code }
      );
    }
    const committedOutcome: ReplacementOutcome =
      response.result.replacement_outcome === "COMMITTED_NO_REAUDIT"
        ? "COMMITTED_NO_REAUDIT"
        : "COMMITTED_REAUDITED";
    try {
      return this.validateWorkflowSession(response.result.session);
    } catch (err) {
      throw new ReplacementOutcomeError(
        err instanceof Error ? err.message : String(err),
        committedOutcome,
        { cause: err }
      );
    }
  }

  public async getWorkflowSession(appId: string): Promise<unknown> {
    const response = await this.sendRequest(
      "workflow_get_session",
      { app_id: appId },
      15000
    );
    if (!response.ok || !response.result?.session) {
      throw new Error(response.error?.message || "Failed to retrieve application session.");
    }
    return this.validateWorkflowSession(response.result.session);
  }

  public async clearWorkflowSessions(): Promise<void> {
    if (!this.child || this.child.killed) {
      return;
    }
    const response = await this.sendRequest("workflow_clear_sessions", {}, 5000);
    if (!response.ok) {
      throw new Error(response.error?.message || "Failed to clear workflow sessions.");
    }
  }

  public async executeAudit(
    packetDir: string,
    packetId: string,
    asOf: string,
    schemeId?: string
  ): Promise<AuditStatusResponse> {
    const jobId = `audit-${crypto.randomUUID()}`;
    this.currentAuditJobId = jobId;

    try {
      const payload: Record<string, unknown> = {
        packet_dir: packetDir,
        packet_id: packetId,
        as_of: asOf
      };
      if (schemeId) {
        payload.scheme_id = schemeId;
      }
      const response = await this.sendRequest(
        "audit_packet",
        payload,
        120000, // 2 min timeout for packet audit
        { cancelTargetId: packetId, jobId }
      );

      this.currentAuditJobId = null;

      if (!response.ok) {
        if (response.error?.code === "AUDIT_CANCELLED") {
          return {
            jobId,
            packetId,
            status: "cancelled"
          };
        }
        return {
          jobId,
          packetId,
          status: "failed",
          error: {
            code: response.error?.code || "AUDIT_FAILED",
            message: response.error?.message || "Audit execution failed."
          }
        };
      }

      const auditData = assertRedactedAuditResult(response.result?.audit);
      return {
        jobId,
        packetId,
        status: "completed",
        result: auditData,
        progress: {
          jobId,
          stage: "completed",
          completed: 5,
          total: 5,
          percent: 100
        }
      };
    } catch (err) {
      this.currentAuditJobId = null;
      const isCancelled =
        err instanceof Error &&
        (err.message.toLowerCase().includes("cancelled") ||
          err.message.toLowerCase().includes("abort") ||
          err.message.includes("SIGTERM"));

      if (isCancelled) {
        return {
          jobId,
          packetId,
          status: "cancelled"
        };
      }

      return {
        jobId,
        packetId,
        status: "failed",
        error: {
          code: "AUDIT_EXCEPTION",
          message: err instanceof Error ? err.message : String(err)
        }
      };
    }
  }

  private async waitForChildExit(child: ChildProcess, timeoutMs: number = 1500): Promise<void> {
    if (child.exitCode !== null || child.signalCode !== null) {
      return;
    }
    await new Promise<void>((resolve) => {
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        clearTimeout(killTimer);
        clearTimeout(hardTimer);
        child.removeListener("exit", finish);
        child.removeListener("close", finish);
        resolve();
      };
      child.once("exit", finish);
      child.once("close", finish);
      const killTimer = setTimeout(() => {
        try {
          child.kill("SIGKILL");
        } catch {
          // Ignore kill errors
        }
      }, timeoutMs);
      const hardTimer = setTimeout(finish, timeoutMs + 1000);
    });
  }

  private async cancelSingleRequest(
    targetId: string,
    activeReqId?: string
  ): Promise<AuditStatusResponse> {
    const activeInfo = activeReqId ? this.pendingAuditsByReqId.get(activeReqId) : undefined;
    const activeJobId = activeInfo?.jobId || this.currentAuditJobId || `job-${targetId}`;
    if (this.currentAuditJobId === activeJobId) {
      this.currentAuditJobId = null;
    }

    const recoveringChild = this.child;
    if (!recoveringChild || recoveringChild.killed) {
      if (activeInfo) {
        await Promise.race([activeInfo.settled, new Promise((r) => setTimeout(r, 1000))]);
        return {
          jobId: activeJobId,
          packetId: targetId,
          status: "failed",
          error: {
            code: "SIDECAR_EXITED",
            message: "Sidecar process exited before confirming audit cancellation."
          }
        };
      }
      return {
        jobId: activeJobId,
        packetId: targetId,
        status: "failed",
        error: {
          code: "NO_ACTIVE_AUDIT",
          message: "No matching active or queued audit found."
        }
      };
    }

    if (activeInfo) {
      activeInfo.cancelling = true;
    }

    // Cooperatively cancel the matching active/queued Python operation without killing the persistent sidecar
    // and without prematurely rejecting the pending request before Python finishes touching staged files.
    let cooperativeOk = false;
    let noMatchingOperation = false;
    try {
      const res = await this.sendRequest(
        "cancel_audit",
        { target_id: targetId, ...(activeReqId ? { request_id: activeReqId } : {}) },
        8000
      );
      if (res.ok && res.result?.cancelled) {
        cooperativeOk = true;
        this.emit("cancel-acknowledged", { targetId, requestId: activeReqId });
      } else if (!res.ok && res.error?.code === "NO_ACTIVE_AUDIT") {
        noMatchingOperation = true;
      }
    } catch {
      cooperativeOk = false;
    }

    if (noMatchingOperation) {
      if (activeInfo) {
        activeInfo.cancelling = false;
        await Promise.race([activeInfo.settled, new Promise((r) => setTimeout(r, 1000))]);
        if (activeReqId && activeInfo.timedOutError && this.pendingRequests.has(activeReqId)) {
          this.rejectPendingRequest(activeReqId, activeInfo.timedOutError);
        }
      }
      return {
        jobId: activeJobId,
        packetId: targetId,
        status: "failed",
        error: {
          code: "NO_ACTIVE_AUDIT",
          message: "No matching active or queued audit found."
        }
      };
    }

    if (cooperativeOk && activeInfo) {
      const settleOutcome = await Promise.race([
        activeInfo.settled,
        new Promise<"timeout">((r) => setTimeout(() => r("timeout"), 10000))
      ]);
      if (settleOutcome === "replied") {
        return {
          jobId: activeJobId,
          packetId: targetId,
          status: "cancelled"
        };
      }
      if (settleOutcome === "exited") {
        return {
          jobId: activeJobId,
          packetId: targetId,
          status: "failed",
          error: {
            code: "SIDECAR_EXITED",
            message: "Sidecar process exited before confirming audit cancellation."
          }
        };
      }
      cooperativeOk = false;
    }

    if (!cooperativeOk && recoveringChild) {
      try {
        if (this.child === recoveringChild && !recoveringChild.killed) {
          await this.sendRequest("shutdown", {}, 1500).catch(() => {});
        }
      } finally {
        try {
          recoveringChild.kill("SIGTERM");
        } catch {
          // Ignore kill errors
        }
        await this.waitForChildExit(recoveringChild);
        if (this.child === recoveringChild) {
          this.child = null;
        }
        if (activeReqId) {
          this.rejectPendingRequest(activeReqId, new Error("Audit was cancelled via sidecar recovery."));
        }
        if (!this.child && !this.isShuttingDown) {
          await this.start().catch(() => {});
        }
      }
      return {
        jobId: activeJobId,
        packetId: targetId,
        status: "failed",
        error: {
          code: "CANCEL_RECOVERY",
          message: "Sidecar did not acknowledge terminal cancellation in time and was restarted."
        }
      };
    }

    return {
      jobId: activeJobId,
      packetId: targetId,
      status: "cancelled"
    };
  }

  private aggregateCancelResults(
    packetId: string,
    jobId: string,
    outcomes: AuditStatusResponse[]
  ): AuditStatusResponse {
    const hardFailure = outcomes.find(
      (res) => res.status === "failed" && res.error?.code !== "NO_ACTIVE_AUDIT"
    );
    if (hardFailure) {
      return {
        jobId,
        packetId,
        status: "failed",
        error: hardFailure.error || {
          code: "CANCEL_FAILED",
          message: "Failed to cancel one or more active audits."
        }
      };
    }
    const anyCancelled = outcomes.some((res) => res.status === "cancelled");
    if (!anyCancelled) {
      return {
        jobId,
        packetId,
        status: "failed",
        error: {
          code: "NO_ACTIVE_AUDIT",
          message: "No matching active or queued audit found."
        }
      };
    }
    return {
      jobId,
      packetId,
      status: "cancelled"
    };
  }

  public async cancelAudit(packetId: string): Promise<AuditStatusResponse> {
    if (packetId === "all") {
      const reqSnapshot = Array.from(this.pendingAuditsByReqId.entries()).map(
        ([reqId, info]) => ({ reqId, targetId: info.targetId })
      );
      if (reqSnapshot.length === 0) {
        return {
          jobId: "job-all",
          packetId: "all",
          status: "failed",
          error: {
            code: "NO_ACTIVE_AUDIT",
            message: "No matching active or queued audit found."
          }
        };
      }
      const outcomes: AuditStatusResponse[] = [];
      for (const item of reqSnapshot) {
        outcomes.push(await this.cancelSingleRequest(item.targetId, item.reqId));
      }
      return this.aggregateCancelResults("all", "job-all", outcomes);
    }

    const reqIds = [...(this.activeAuditReqIdsByTarget.get(packetId) || [])];
    if (reqIds.length <= 1) {
      return await this.cancelSingleRequest(packetId, reqIds[0]);
    }
    const outcomes: AuditStatusResponse[] = [];
    for (const reqId of reqIds) {
      outcomes.push(await this.cancelSingleRequest(packetId, reqId));
    }
    return this.aggregateCancelResults(packetId, `job-${packetId}`, outcomes);
  }

  public async shutdown(): Promise<void> {
    this.isShuttingDown = true;
    if (this.child && !this.child.killed) {
      try {
        await this.sendRequest("shutdown", {}, 2000);
      } catch {
        // If timeout or error, force kill
        this.child.kill("SIGKILL");
      }
      this.child = null;
    }
    this.rejectAllPending(new Error("Sidecar shut down."), { childExited: true });
  }
}
