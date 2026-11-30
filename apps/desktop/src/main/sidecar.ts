import { ChildProcess, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { EventEmitter } from "node:events";
import { fileURLToPath } from "node:url";
import type {
  AuditProgress,
  AuditStatusResponse,
  EngineHealth,
  RedactedAuditResult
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
  };
}

export class SidecarManager extends EventEmitter {
  private child: ChildProcess | null = null;
  private pendingRequests: Map<
    string,
    {
      resolve: (value: SidecarResponse) => void;
      reject: (reason: Error) => void;
      timeoutTimer: NodeJS.Timeout;
    }
  > = new Map();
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
      this.rejectAllPending(new Error(`Sidecar process error: ${err.message}`));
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
      if (!this.isShuttingDown && isCurrentChild) {
        console.warn(`[sidecar:exit] Process exited with code ${code}, signal ${signal}`);
        this.rejectAllPending(
          new Error(`Sidecar process exited unexpectedly (code: ${code}, signal: ${signal})`)
        );
      }
    });
  }

  private rejectAllPending(err: Error): void {
    for (const [id, req] of Array.from(this.pendingRequests.entries())) {
      clearTimeout(req.timeoutTimer);
      req.reject(err);
      this.pendingRequests.delete(id);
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
          ...(data.substage ? { substage: String(data.substage) } : {}),
          ...(data.file_name ? { fileName: String(data.file_name) } : {}),
          ...(data.document_type ? { documentType: String(data.document_type) } : {}),
          ...(typeof data.page_count === "number" ? { pageCount: data.page_count } : {}),
          ...(data.extraction_method ? { extractionMethod: String(data.extraction_method) } : {}),
          ...(Array.isArray(data.highlights) ? { highlights: data.highlights } : {}),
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
        pending.resolve(data as SidecarResponse);
        return;
      }
    } catch {
      console.error("[sidecar:parse_error] Invalid JSON from sidecar stdout");
    }
  }

  public async sendRequest(
    method: string,
    params: Record<string, unknown> = {},
    timeoutMs: number = 60000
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
      const timeoutTimer = setTimeout(() => {
        this.pendingRequests.delete(id);
        reject(new Error(`Sidecar request '${method}' timed out after ${timeoutMs}ms`));
      }, timeoutMs);

      this.pendingRequests.set(id, { resolve, reject, timeoutTimer });

      try {
        this.child!.stdin!.write(JSON.stringify(payload) + "\n");
      } catch (err) {
        clearTimeout(timeoutTimer);
        this.pendingRequests.delete(id);
        reject(err instanceof Error ? err : new Error(String(err)));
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

  public async executeAudit(
    packetDir: string,
    packetId: string,
    asOf: string,
    schemeId?: string,
    checkMode?: string,
    documentType?: string
  ): Promise<AuditStatusResponse> {
    const jobId = `audit-${crypto.randomUUID()}`;
    this.currentAuditJobId = jobId;

    try {
      const response = await this.sendRequest(
        "audit_packet",
        {
          packet_dir: packetDir,
          packet_id: packetId,
          as_of: asOf,
          ...(schemeId ? { scheme_id: schemeId } : {}),
          ...(checkMode ? { check_mode: checkMode } : {}),
          ...(documentType ? { document_type: documentType } : {})
        },
        120000 // 2 min timeout for packet audit
      );

      this.currentAuditJobId = null;

      if (!response.ok) {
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

      const auditData = response.result?.audit as RedactedAuditResult;
      return {
        jobId,
        packetId,
        status: "completed",
        result: auditData,
        documents: (response.result?.documents as any[]) || undefined,
        evidenceGraph: (response.result?.evidence_graph as any) ?? null,
        duplicates: (response.result?.duplicates as any) ?? null,
        currentRun: (response.result?.current_run as any) ?? null,
        auditHistory: (response.result?.audit_history as any[]) || undefined,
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

  public async executeReplacement(
    packetDir: string,
    packetId: string,
    slot: string,
    fileName: string,
    asOf: string,
    schemeId?: string,
    reason?: string
  ): Promise<AuditStatusResponse> {
    const jobId = `audit-rep-${crypto.randomUUID()}`;
    try {
      const response = await this.sendRequest(
        "replace_document",
        {
          packet_dir: packetDir,
          packet_id: packetId,
          slot,
          file_name: fileName,
          as_of: asOf,
          ...(schemeId ? { scheme_id: schemeId } : {}),
          ...(reason ? { reason } : {})
        },
        120000
      );

      if (!response.ok) {
        return {
          jobId,
          packetId,
          status: "failed",
          error: {
            code: response.error?.code || "REPLACE_FAILED",
            message: response.error?.message || "Document replacement re-audit failed."
          }
        };
      }

      const auditData = response.result?.audit as RedactedAuditResult;
      return {
        jobId,
        packetId,
        status: "completed",
        result: auditData,
        documents: (response.result?.documents as any[]) || undefined,
        evidenceGraph: (response.result?.evidence_graph as any) ?? null,
        duplicates: (response.result?.duplicates as any) ?? null,
        currentRun: (response.result?.current_run as any) ?? null,
        comparison: (response.result?.comparison as any) ?? null,
        auditHistory: (response.result?.audit_history as any[]) || undefined,
        progress: {
          jobId,
          stage: "completed",
          completed: 5,
          total: 5,
          percent: 100
        }
      };
    } catch (err) {
      return {
        jobId,
        packetId,
        status: "failed",
        error: {
          code: "SIDECAR_REPLACE_ERROR",
          message: err instanceof Error ? err.message : String(err)
        }
      };
    }
  }

  public async clearSession(): Promise<void> {
    if (!this.child || this.child.killed) return;
    await this.sendRequest("clear_session", {}, 5000).catch(() => {});
  }

  public async cancelAudit(packetId: string): Promise<AuditStatusResponse> {
    const activeJobId = this.currentAuditJobId || `job-${packetId}`;
    this.currentAuditJobId = null;

    // Reject all in-flight audit requests
    this.rejectAllPending(new Error("Audit was cancelled by user."));

    // Hard kill and respawn to guarantee immediate cancellation of heavy Python loops
    if (this.child) {
      try {
        this.child.kill("SIGTERM");
      } catch {
        // Ignore kill errors
      }
      this.child = null;
    }

    // Respawn cleanly
    await this.start().catch(() => {});

    return {
      jobId: activeJobId,
      packetId,
      status: "cancelled"
    };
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
  }
}
