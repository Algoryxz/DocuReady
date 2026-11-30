import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/source-serif-4/400.css";
import "@fontsource/source-serif-4/600.css";
import "@fontsource/source-serif-4/700.css";
import "@fontsource/newsreader/400.css";
import "@fontsource/newsreader/400-italic.css";
import "@fontsource/newsreader/600.css";
import "@fontsource/source-sans-3/400.css";
import "@fontsource/source-sans-3/600.css";
import "@fontsource/source-sans-3/700.css";
import { normalizeFindingsAndEvidence } from "../shared/evidence.ts";
import type {
  AuditProgress,
  AuditRunRecordDTO,
  AuditStatusResponse,
  CheckMode,
  DiagnosticReport,
  DocumentDescriptor,
  DuplicateSummaryDTO,
  EngineHealth,
  EvidenceGraphDTO,
  NormalizedEvidenceItem,
  PacketDescriptor,
  RedactedAuditResult,
  RunComparisonDTO
} from "../shared/types.ts";
import { ResultsExperience } from "./components/ResultsExperience.tsx";
import { DocumentReviewView } from "./components/DocumentReviewView.tsx";
import { CrossDocComparison } from "./components/CrossDocComparison.tsx";
import { LiveVerificationView, type LiveDocumentRecord } from "./components/LiveVerificationView.tsx";
import { WorkflowStepper, type WorkflowStageId } from "./components/WorkflowStepper.tsx";
import { AboutModal, type ThemePreference } from "./components/SettingsAndAbout.tsx";
import {
  DocuReadyArchivalLogo,
  IconSettings,
  IconSun,
  IconMoon,
  IconCheckCircle,
  IconAlertTriangle
} from "./components/Icons.tsx";
import {
  SUPPORTED_SCHEMES,
  getSchemeById,
  matchDocumentToSlot,
  type SchemeDefinition
} from "./utils/schemeRequirements.ts";
import {
  DOCUMENT_GROUPS,
  DOCUMENT_TYPE_CATALOGUE,
  getDocumentGroupById,
  getDocumentTypeById,
  suggestDocumentTypeForFilename
} from "./utils/checkCatalogues.ts";
import { runClientPreflight } from "./utils/preflightValidator.ts";
import "./styles.css";

export type ScreenView =
  | "home"
  | "new_check"
  | "verifying"
  | "results"
  | "review"
  | "comparison"
  | "my_checks"
  | "help";

export type TypoMode = "A" | "B" | "C";

interface SavedCheckSummary {
  packetId: string;
  schemeName: string;
  date: string;
  docCount: number;
  overallStatus: string;
  score: number;
}

const VERIFICATION_STAGES = [
  { id: "prep", label: "Preparing documents", stages: ["staging", "intake"] },
  { id: "read", label: "Reading documents", stages: ["extraction"] },
  { id: "check", label: "Checking information", stages: ["validation"] },
  { id: "compare", label: "Comparing documents", stages: ["validation"] },
  { id: "results", label: "Preparing results", stages: ["completed"] }
];

function App(): React.JSX.Element {
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [documents, setDocuments] = useState<DocumentDescriptor[]>([]);
  const [checkMode, setCheckMode] = useState<CheckMode>("welfare_scheme");
  const [selectedDocType, setSelectedDocType] = useState<string>("INCOME_CERT");
  const [docTypeSearch, setDocTypeSearch] = useState<string>("");
  const [selectedGroupId, setSelectedGroupId] = useState<string>("student_scholarship");
  const [schemeId, setSchemeId] = useState<string>("odisha_post_matric");
  const [schemeSearch, setSchemeSearch] = useState<string>("");
  const [jurisdictionFilter, setJurisdictionFilter] = useState<string>("ALL");
  const [asOfDate, setAsOfDate] = useState<string>("2026-11-16");
  const [currentPacket, setCurrentPacket] = useState<PacketDescriptor | null>(null);
  const [auditStatus, setAuditStatus] = useState<string>("idle");
  const [progress, setProgress] = useState<AuditProgress | null>(null);
  const [auditResult, setAuditResult] = useState<RedactedAuditResult | null>(null);
  const [evidenceGraph, setEvidenceGraph] = useState<EvidenceGraphDTO | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateSummaryDTO | null>(null);
  const [auditHistory, setAuditHistory] = useState<AuditRunRecordDTO[]>([]);
  const [runComparison, setRunComparison] = useState<RunComparisonDTO | null>(null);
  const [previousScore, setPreviousScore] = useState<number | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [exportMessage, setExportMessage] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const [screen, setScreen] = useState<ScreenView>("home");
  const [checksFilter, setChecksFilter] = useState<"all" | "attention" | "clear">("all");
  const [checksHistory, setChecksHistory] = useState<SavedCheckSummary[]>(() => {
    try {
      const raw = localStorage.getItem("docuready.checksHistory");
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  });

  // Theme, Typography & Reduced Motion
  const [themePreference, setThemePreference] = useState<ThemePreference>(() => {
    try {
      const saved = localStorage.getItem("docuready.theme");
      return saved === "dark" || saved === "system" ? saved : "light";
    } catch {
      return "light";
    }
  });
  const [typoMode, setTypoMode] = useState<TypoMode>("B");
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    try {
      return localStorage.getItem("docuready.reducedMotion") === "true";
    } catch {
      return false;
    }
  });

  const [showSettings, setShowSettings] = useState<boolean>(false);
  const [showAbout, setShowAbout] = useState<boolean>(false);
  const [showDiagnostics, setShowDiagnostics] = useState<boolean>(false);
  const [diagnosticReport, setDiagnosticReport] = useState<DiagnosticReport | null>(null);
  const [liveDocs, setLiveDocs] = useState<Record<string, LiveDocumentRecord>>({});
  const [activeHighlightIndex, setActiveHighlightIndex] = useState<number>(0);
  const [hasExported, setHasExported] = useState<boolean>(false);

  // Document review state
  const [activeDocumentId, setActiveDocumentId] = useState<string | null>(null);
  const [activeDocumentBytes, setActiveDocumentBytes] = useState<Uint8Array | null>(null);
  const [selectedRuleId, setSelectedRuleId] = useState<string | null>(null);
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);
  const [targetPage, setTargetPage] = useState<number>(1);
  const [bytesCache, setBytesCache] = useState<Record<string, Uint8Array>>({});

  useEffect(() => {
    const applyTheme = () => {
      let resolved: "light" | "dark" = "light";
      if (themePreference === "dark") resolved = "dark";
      else if (themePreference === "system" && window.matchMedia) {
        resolved = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      }
      document.documentElement.setAttribute("data-theme", resolved);
    };
    applyTheme();
    try {
      localStorage.setItem("docuready.theme", themePreference);
    } catch {}
    if (themePreference === "system" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      mq.addEventListener("change", applyTheme);
      return () => mq.removeEventListener("change", applyTheme);
    }
  }, [themePreference]);

  useEffect(() => {
    document.documentElement.setAttribute("data-typo", typoMode);
  }, [typoMode]);

  useEffect(() => {
    document.documentElement.setAttribute("data-reduced-motion", reducedMotion ? "true" : "false");
    try {
      localStorage.setItem("docuready.reducedMotion", String(reducedMotion));
    } catch {}
  }, [reducedMotion]);

  useEffect(() => {
    if (window.docureadyDesktop) {
      window.docureadyDesktop.getEngineHealth().then(setHealth).catch(() => {});
      const unsubscribe = window.docureadyDesktop.onAuditProgress((prog) => {
        setProgress(prog);
        if (prog.fileName) {
          setDocuments((docs) => {
            const match = docs.find((d) => d.name === prog.fileName);
            if (match) setActiveDocumentId(match.id);
            return docs;
          });
          if (prog.substage === "document_extracted") {
            setLiveDocs((prev) => ({
              ...prev,
              [prog.fileName!]: {
                fileName: prog.fileName!,
                documentType: prog.documentType,
                pageCount: prog.pageCount,
                extractionMethod: prog.extractionMethod,
                highlights: prog.highlights || []
              }
            }));
            setActiveHighlightIndex(0);
          }
        }
      });
      return () => unsubscribe();
    }
  }, []);

  const currentScheme = useMemo<SchemeDefinition | null>(() => getSchemeById(schemeId), [schemeId]);
  const preflight = useMemo(
    () => runClientPreflight(documents, currentScheme, { checkMode, documentType: selectedDocType }),
    [documents, currentScheme, checkMode, selectedDocType]
  );

  const filteredDocTypes = useMemo(() => {
    const q = docTypeSearch.trim().toLowerCase();
    if (!q) return DOCUMENT_TYPE_CATALOGUE;
    return DOCUMENT_TYPE_CATALOGUE.filter(
      (d) =>
        d.label.toLowerCase().includes(q) ||
        d.category.toLowerCase().includes(q) ||
        d.description.toLowerCase().includes(q)
    );
  }, [docTypeSearch]);

  const filteredSchemes = useMemo(() => {
    const q = schemeSearch.trim().toLowerCase();
    return SUPPORTED_SCHEMES.filter((s) => {
      if (jurisdictionFilter !== "ALL" && s.jurisdiction !== jurisdictionFilter) return false;
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        s.authority.toLowerCase().includes(q) ||
        s.sector.toLowerCase().includes(q) ||
        s.jurisdiction.toLowerCase().includes(q)
      );
    });
  }, [schemeSearch, jurisdictionFilter]);
  const normalizedData = useMemo(
    () => normalizeFindingsAndEvidence(auditResult, documents),
    [auditResult, documents]
  );

  const activeDocument = useMemo(() => {
    if (!activeDocumentId && documents.length > 0) return documents[0];
    return documents.find((d) => d.id === activeDocumentId) || null;
  }, [activeDocumentId, documents]);

  // Step sequentially through real extracted highlights while running (respects reducedMotion)
  useEffect(() => {
    if (auditStatus !== "running" || screen !== "verifying" || !activeDocument) return;
    const rec = liveDocs[activeDocument.name];
    const validCount = rec
      ? rec.highlights.filter((h) => h.page !== null && h.page > 0 && Array.isArray(h.bounding_box) && h.bounding_box.length === 4).length
      : 0;
    if (validCount <= 1) return;
    const interval = setInterval(() => {
      setActiveHighlightIndex((idx) => (idx + 1) % validCount);
    }, reducedMotion ? 1800 : 1200);
    return () => clearInterval(interval);
  }, [auditStatus, screen, activeDocument, liveDocs, reducedMotion]);

  useEffect(() => {
    let cancelled = false;
    if (!activeDocument) {
      setActiveDocumentBytes(null);
      return;
    }
    if (bytesCache[activeDocument.id]) {
      setActiveDocumentBytes(bytesCache[activeDocument.id]);
      return;
    }
    window.docureadyDesktop?.getDocumentBinary(activeDocument.id).then((bytes) => {
      if (!cancelled && bytes) {
        setBytesCache((prev) => ({ ...prev, [activeDocument.id]: bytes }));
        setActiveDocumentBytes(bytes);
      }
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [activeDocument, bytesCache]);

  const handleSelectDocuments = async (explicitPaths?: string[]) => {
    try {
      setErrorMessage(null);
      const selected = await window.docureadyDesktop.selectDocuments(explicitPaths);
      if (selected.length > 0) {
        if (auditResult) {
          setPreviousScore(auditResult.readiness_score);
          setAuditResult(null);
          setCurrentPacket(null);
          setAuditStatus("idle");
        }
        setDocuments((prev) => {
          const ids = new Set(prev.map((d) => d.id));
          const next = [...prev, ...selected.filter((d) => !ids.has(d.id))];
          if (!activeDocumentId && next.length > 0) setActiveDocumentId(next[0].id);
          return next;
        });
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLoadSample = async (packetName: string) => {
    try {
      setErrorMessage(null);
      const loaded = await window.docureadyDesktop.loadSyntheticPacket(packetName);
      if (loaded.length > 0) {
        if (auditResult) {
          setPreviousScore(auditResult.readiness_score);
          setAuditResult(null);
          setCurrentPacket(null);
          setAuditStatus("idle");
        }
        setDocuments(loaded);
        setActiveDocumentId(loaded[0].id);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleReplaceDocument = async (docToReplace: DocumentDescriptor) => {
    try {
      setErrorMessage(null);
      const selected = await window.docureadyDesktop.selectDocuments();
      if (selected.length === 0) return;
      const newDoc = selected[0];
      const matchedSlot = currentScheme ? matchDocumentToSlot(docToReplace.name, currentScheme)?.slot : undefined;

      if (auditResult && currentPacket && matchedSlot && typeof window.docureadyDesktop.replaceDocument === "function") {
        setPreviousScore(auditResult.readiness_score);
        setAuditStatus("running");
        setDocuments((prev) => prev.map((d) => (d.id === docToReplace.id ? newDoc : d)));
        setActiveDocumentId(newDoc.id);
        const repRes = await window.docureadyDesktop.replaceDocument({
          packetId: currentPacket.packetId,
          slot: matchedSlot,
          documentId: newDoc.id,
          reason: "Replaced in desktop review"
        });
        if (repRes.status === "completed" && repRes.result) {
          setAuditStatus("completed");
          setAuditResult(repRes.result);
          setEvidenceGraph(repRes.evidenceGraph ?? null);
          setDuplicates(repRes.duplicates ?? null);
          setAuditHistory(repRes.auditHistory ?? []);
          setRunComparison(repRes.comparison ?? null);
          return;
        } else if (repRes.error) {
          setErrorMessage(repRes.error.message);
        }
      }

      if (auditResult) {
        setPreviousScore(auditResult.readiness_score);
        setAuditResult(null);
        setCurrentPacket(null);
        setAuditStatus("idle");
      }
      setDocuments((prev) => prev.map((d) => (d.id === docToReplace.id ? newDoc : d)));
      setActiveDocumentId(newDoc.id);
      setScreen("new_check");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleReplaceByName = (documentName: string) => {
    const target = documents.find(
      (d) => d.name === documentName || d.name.toLowerCase().includes(documentName.toLowerCase())
    );
    if (target) handleReplaceDocument(target);
    else handleSelectDocuments();
  };

  const handleRemoveDocument = (doc: DocumentDescriptor) => {
    setDocuments((prev) => prev.filter((d) => d.id !== doc.id));
    if (auditResult) {
      setAuditResult(null);
      setCurrentPacket(null);
      setAuditStatus("idle");
    }
  };

  const handleStartVerification = async () => {
    if (auditStatus === "running" || documents.length === 0 || !preflight.isReadyForAudit) return;
    try {
      setErrorMessage(null);
      setExportMessage(null);
      setAuditStatus("running");
      setLiveDocs({});
      setActiveHighlightIndex(0);
      setHasExported(false);
      setScreen("verifying");
      setProgress({ jobId: "init", stage: "intake", completed: 0, total: documents.length + 3, percent: 0 });

      const packet = await window.docureadyDesktop.createPacket({
        documentIds: documents.map((d) => d.id),
        schemeId,
        asOf: asOfDate,
        checkMode,
        ...(checkMode === "single_document" ? { documentType: selectedDocType } : {}),
        ...(checkMode === "grouped_documents" ? { groupId: selectedGroupId } : {})
      });
      setCurrentPacket(packet);

      const response: AuditStatusResponse = await window.docureadyDesktop.startAudit(packet.packetId);
      if (response.status === "completed" && response.result) {
        setAuditStatus("completed");
        setAuditResult(response.result);
        setEvidenceGraph(response.evidenceGraph ?? null);
        setDuplicates(response.duplicates ?? null);
        setAuditHistory(response.auditHistory ?? []);
        setRunComparison(response.comparison ?? null);

        const entry: SavedCheckSummary = {
          packetId: packet.packetId,
          schemeName: response.result.scheme_name,
          date: new Date().toLocaleString(),
          docCount: documents.length,
          overallStatus: response.result.overall_status,
          score: response.result.readiness_score
        };
        setChecksHistory((prev) => {
          const next = [entry, ...prev.filter((x) => x.packetId !== entry.packetId)].slice(0, 12);
          try { localStorage.setItem("docuready.checksHistory", JSON.stringify(next)); } catch {}
          return next;
        });
      } else if (response.status === "failed") {
        setAuditStatus("failed");
        setErrorMessage(response.error?.message || "We could not complete the document check.");
        setScreen("new_check");
      } else if (response.status === "cancelled") {
        setAuditStatus("cancelled");
        setScreen("new_check");
      }
    } catch (err) {
      setAuditStatus("failed");
      setErrorMessage(err instanceof Error ? err.message : String(err));
      setScreen("new_check");
    }
  };

  const handleCancelAudit = async () => {
    if (!currentPacket) return;
    await window.docureadyDesktop.cancelAudit(currentPacket.packetId).catch(() => {});
    setAuditStatus("cancelled");
    setScreen("new_check");
  };

  const handleExport = async (format: "markdown" | "json") => {
    if (!currentPacket) return;
    try {
      setErrorMessage(null);
      setExportMessage(null);
      const res = await window.docureadyDesktop.exportReport({
        packetId: currentPacket.packetId,
        format
      });
      if (res.ok && res.filePath) {
        setHasExported(true);
        setExportMessage(`Summary report saved to ${res.filePath}`);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleClearSession = async () => {
    await window.docureadyDesktop.clearSession().catch(() => {});
    setDocuments([]);
    setCurrentPacket(null);
    setAuditStatus("idle");
    setProgress(null);
    setAuditResult(null);
    setPreviousScore(null);
    setErrorMessage(null);
    setExportMessage(null);
    setActiveDocumentId(null);
    setActiveDocumentBytes(null);
    setSelectedRuleId(null);
    setSelectedEvidenceId(null);
    setBytesCache({});
    setScreen("home");
  };

  const handleSelectFindingForReview = (ruleId: string, evidence?: NormalizedEvidenceItem) => {
    setSelectedRuleId(ruleId);
    const targetEv =
      evidence ||
      normalizedData.evidenceItems.find(
        (ev) => ev.ruleId === ruleId && ev.hasProvenance && ev.pageNumber !== null && ev.pageNumber > 0
      );
    if (targetEv && targetEv.pageNumber !== null && targetEv.pageNumber > 0) {
      setSelectedEvidenceId(targetEv.id);
      const doc = documents.find(
        (d) =>
          d.name === targetEv.fileName ||
          d.name.toLowerCase().includes(targetEv.documentType.toLowerCase())
      );
      if (doc) setActiveDocumentId(doc.id);
      setTargetPage(targetEv.pageNumber);
    } else {
      setSelectedEvidenceId(null);
    }
    setScreen("review");
  };

  const handleOpenDiagnostics = async () => {
    try {
      const report = await window.docureadyDesktop.getDiagnosticReport();
      setDiagnosticReport(report);
      setShowDiagnostics(true);
      setShowSettings(false);
    } catch {}
  };

  const activeStageIndex = useMemo(() => {
    const st = progress?.stage || "staging";
    const idx = VERIFICATION_STAGES.findIndex((s) => s.stages.includes(st));
    return idx >= 0 ? idx : 0;
  }, [progress?.stage]);

  const filteredChecks = useMemo(() => {
    if (checksFilter === "all") return checksHistory;
    if (checksFilter === "clear") return checksHistory.filter((c) => c.overallStatus === "NO_ISSUES_FOUND");
    return checksHistory.filter((c) => c.overallStatus !== "NO_ISSUES_FOUND");
  }, [checksHistory, checksFilter]);

  const currentWorkflowStage: WorkflowStageId = useMemo(() => {
    if (screen === "verifying") return 4;
    if (screen === "review" || screen === "comparison") return 5;
    if (screen === "results") {
      if (hasExported) return 7;
      const hasIssues = normalizedData.findings.some((f) => f.status !== "PASS");
      return hasIssues ? 6 : 5;
    }
    if (documents.length === 0) return 1;
    if (!preflight.isReadyForAudit) return 2;
    return 3;
  }, [screen, hasExported, normalizedData.findings, documents.length, preflight.isReadyForAudit]);

  const handleSelectWorkflowStage = (st: WorkflowStageId) => {
    if (st <= 3) setScreen("new_check");
    else if (st === 4 && auditStatus === "running") setScreen("verifying");
    else if (st === 5 && auditResult) setScreen("review");
    else if (st >= 6 && auditResult) setScreen("results");
  };

  return (
    <div className="app-frame">
      {/* Minimal Top Navigation: Home · New document check · My checks · Help */}
      <header className="calm-topbar">
        <button type="button" className="brand-lockup" onClick={() => setScreen("home")}>
          <DocuReadyArchivalLogo size={28} />
          <span className="brand-name">DocuReady</span>
        </button>

        <nav className="primary-nav" aria-label="Primary Navigation">
          <button
            type="button"
            className={`nav-link ${screen === "home" ? "active" : ""}`}
            onClick={() => setScreen("home")}
          >
            Home
          </button>
          <button
            type="button"
            className={`nav-link ${screen === "new_check" || screen === "verifying" ? "active" : ""}`}
            onClick={() => setScreen(auditStatus === "running" ? "verifying" : "new_check")}
          >
            New document check
          </button>
          <button
            type="button"
            className={`nav-link ${screen === "my_checks" ? "active" : ""}`}
            onClick={() => setScreen("my_checks")}
          >
            My checks
          </button>
          <button
            type="button"
            className={`nav-link ${screen === "help" ? "active" : ""}`}
            onClick={() => setScreen("help")}
          >
            Help
          </button>
        </nav>

        <div className="utility-nav">
          <button
            type="button"
            className="btn btn-quiet"
            onClick={() => setThemePreference((t) => (t === "dark" ? "light" : "dark"))}
            aria-label="Toggle theme"
            title="Switch light or dark theme"
          >
            {themePreference === "dark" ? <IconSun size={16} /> : <IconMoon size={16} />}
          </button>
          <button
            type="button"
            className="btn btn-quiet"
            onClick={() => setShowSettings((o) => !o)}
            aria-expanded={showSettings}
          >
            <IconSettings size={15} />
            <span>Settings</span>
          </button>

          {showSettings && (
            <div className="settings-popover" role="dialog" aria-label="Settings">
              <div>
                <div className="finding-block-label">Appearance</div>
                <div className="theme-row">
                  <button
                    type="button"
                    className={`theme-choice ${themePreference === "light" ? "active" : ""}`}
                    onClick={() => setThemePreference("light")}
                  >
                    Reading Room
                  </button>
                  <button
                    type="button"
                    className={`theme-choice ${themePreference === "dark" ? "active" : ""}`}
                    onClick={() => setThemePreference("dark")}
                  >
                    After Hours
                  </button>
                  <button
                    type="button"
                    className={`theme-choice ${themePreference === "system" ? "active" : ""}`}
                    onClick={() => setThemePreference("system")}
                  >
                    System
                  </button>
                </div>
              </div>

              <div>
                <div className="finding-block-label">Editorial Typography Mode</div>
                <div className="theme-row">
                  {(["A", "B", "C"] as TypoMode[]).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      className={`theme-choice ${typoMode === mode ? "active" : ""}`}
                      onClick={() => setTypoMode(mode)}
                    >
                      Preview {mode}
                    </button>
                  ))}
                </div>
              </div>

              <label style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.88rem", cursor: "pointer" }}>
                <span>Reduce motion</span>
                <input
                  type="checkbox"
                  checked={reducedMotion}
                  onChange={() => setReducedMotion((r) => !r)}
                />
              </label>

              <div className="support-copy">
                Local Processing &middot; Ephemeral Workspace
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", paddingTop: "8px", borderTop: "1px solid var(--rule-subtle)" }}>
                <button type="button" className="btn btn-quiet btn-sm" onClick={handleOpenDiagnostics}>
                  Diagnostics
                </button>
                <button type="button" className="btn btn-quiet btn-sm" onClick={() => { setShowSettings(false); setShowAbout(true); }}>
                  About
                </button>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowSettings(false)}>
                  Done
                </button>
              </div>
            </div>
          )}
        </div>
      </header>

      {/* 7-Stage Workflow Stepper for active packet workflows */}
      {(screen === "new_check" ||
        screen === "verifying" ||
        screen === "results" ||
        screen === "review" ||
        screen === "comparison") && (
        <WorkflowStepper
          currentStage={currentWorkflowStage}
          documentsCount={documents.length}
          isPreflightReady={preflight.isReadyForAudit}
          auditStatus={auditStatus}
          hasIssues={normalizedData.findings.some((f) => f.status !== "PASS")}
          hasReplacedDocs={previousScore !== null}
          hasExported={hasExported}
          blockedReason={
            preflight.missingMandatorySlots.length > 0
              ? `Missing: ${preflight.missingMandatorySlots.map((s) => s.label).join(", ")}`
              : undefined
          }
          onSelectStage={handleSelectWorkflowStage}
        />
      )}

      {/* Main Content Area */}
      {screen === "review" ? (
        <DocumentReviewView
          documents={documents}
          activeDocument={activeDocument}
          activeDocumentBytes={activeDocumentBytes}
          evidenceItems={normalizedData.evidenceItems}
          findings={auditResult?.findings || []}
          selectedRuleId={selectedRuleId}
          selectedEvidenceId={selectedEvidenceId}
          targetPage={targetPage}
          onSelectDocument={(doc) => setActiveDocumentId(doc.id)}
          onSelectEvidence={(ev) => setSelectedEvidenceId(ev.id)}
          onSelectFinding={(ruleId) => handleSelectFindingForReview(ruleId)}
          onReplaceDocument={handleReplaceDocument}
          onBackToResults={() => setScreen("results")}
        />
      ) : screen === "verifying" ? (
        <LiveVerificationView
          documents={documents}
          activeDocument={activeDocument}
          activeDocumentBytes={activeDocumentBytes}
          progress={progress}
          auditStatus={auditStatus as any}
          liveDocs={liveDocs}
          activeHighlightIndex={activeHighlightIndex}
          errorMessage={errorMessage}
          issuesCount={auditResult ? auditResult.findings.filter((f) => f.status !== "PASS").length : undefined}
          onSelectDocument={(docId) => setActiveDocumentId(docId)}
          onCancelAudit={handleCancelAudit}
          onViewResults={() => setScreen("results")}
          onReturnToDocuments={() => setScreen("new_check")}
        />
      ) : (
        <main className="calm-main">
          {errorMessage && (
            <div className="page-container">
              <div className="notice-bar error" role="alert">{errorMessage}</div>
            </div>
          )}
          {exportMessage && (
            <div className="page-container">
              <div className="notice-bar success" role="status">{exportMessage}</div>
            </div>
          )}

          {/* 1. HOME */}
          {screen === "home" && (
            <div className="page-container home-hero">
              <div className="home-eyebrow">DocuReady &middot; Digital Records Room</div>
              <h1 className="h1-editorial">What would you like to do?</h1>
              <p className="lead-newsreader">
                Check your application documents before you submit. DocuReady reads your files locally on your computer, highlights missing pages or mismatched details, and explains what needs attention.
              </p>

              <div className="home-actions">
                <button
                  type="button"
                  className="btn btn-primary btn-lg"
                  onClick={() => setScreen("new_check")}
                >
                  Start a document check
                </button>

                {auditResult && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-lg"
                    onClick={() => setScreen("results")}
                  >
                    Continue previous check
                  </button>
                )}

                {checksHistory.length > 0 && (
                  <button
                    type="button"
                    className="btn btn-quiet"
                    onClick={() => setScreen("my_checks")}
                  >
                    View recent checks ({checksHistory.length})
                  </button>
                )}
              </div>

              <p className="home-quiet-note">
                Local Processing &middot; Ephemeral Workspace. DocuReady is an advisory preparation aid and does not replace official government review.
              </p>
            </div>
          )}

          {/* 2. NEW DOCUMENT CHECK */}
          {screen === "new_check" && (
            <div className="page-container">
              <h1 className="h1-editorial">New document check</h1>
              <p className="lead-newsreader">
                Choose how you want to check your documents: inspect one document on its own, check a group of related documents together, or check against a documented welfare scheme.
              </p>

              {/* Mode Selector */}
              <section className="step-section" aria-label="Check mode selection">
                <div className="step-kicker">Step 1 &middot; Choose check mode</div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "10px", marginTop: "8px" }}>
                  {(
                    [
                      {
                        id: "single_document" as CheckMode,
                        title: "Single Document Check",
                        desc: "Validate one document independently for file quality, OCR legibility, and document-specific rules."
                      },
                      {
                        id: "grouped_documents" as CheckMode,
                        title: "Grouped Document Check",
                        desc: "Check a collection of related documents together for consistency and duplicates without fixed scheme slots."
                      },
                      {
                        id: "welfare_scheme" as CheckMode,
                        title: "Welfare Scheme Check",
                        desc: "Check uploaded documents against a governed welfare scheme catalogue and its source record."
                      }
                    ]
                  ).map((m) => {
                    const active = checkMode === m.id;
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setCheckMode(m.id)}
                        aria-pressed={active}
                        style={{
                          textAlign: "left",
                          padding: "12px",
                          borderRadius: "4px",
                          border: active ? "2px solid var(--antique-brass, #B08A55)" : "1px solid var(--stone, #A69A84)",
                          background: active ? "var(--aged-parchment, #E9DFC9)" : "transparent",
                          cursor: "pointer"
                        }}
                      >
                        <div style={{ fontWeight: 600, fontSize: "0.95rem" }}>{m.title}</div>
                        <div className="support-copy" style={{ marginTop: "4px", fontSize: "0.82rem" }}>{m.desc}</div>
                      </button>
                    );
                  })}
                </div>
              </section>

              {/* Mode-specific Configuration */}
              {checkMode === "single_document" && (
                <section className="step-section">
                  <div className="step-kicker">Step 2 &middot; Select document type</div>
                  <input
                    type="search"
                    value={docTypeSearch}
                    onChange={(e) => setDocTypeSearch(e.target.value)}
                    placeholder="Search document types (e.g. Aadhaar, Income, PAN, Marksheet)..."
                    aria-label="Search document types"
                    style={{ width: "100%", padding: "8px 10px", border: "1px solid var(--stone, #A69A84)", borderRadius: "4px", marginBottom: "8px" }}
                  />
                  <select
                    className="scheme-select-lg"
                    value={selectedDocType}
                    onChange={(e) => setSelectedDocType(e.target.value)}
                    aria-label="Document type"
                  >
                    {filteredDocTypes.map((d) => (
                      <option key={d.id} value={d.id}>
                        [{d.category}] {d.label} — {d.validationCapability === "full_rules" ? "Full rules" : d.validationCapability === "basic_ocr_only" ? "Basic OCR/file only" : "Unsupported rules"}
                      </option>
                    ))}
                  </select>
                  {(() => {
                    const dt = getDocumentTypeById(selectedDocType);
                    if (!dt) return null;
                    return (
                      <p className="support-copy" style={{ margin: "6px 0 0" }}>
                        <strong>Capability ({dt.validationCapability}):</strong> {dt.capabilityNote}
                      </p>
                    );
                  })()}
                </section>
              )}

              {checkMode === "grouped_documents" && (
                <section className="step-section">
                  <div className="step-kicker">Step 2 &middot; Choose document group</div>
                  <select
                    className="scheme-select-lg"
                    value={selectedGroupId}
                    onChange={(e) => setSelectedGroupId(e.target.value)}
                    aria-label="Document group"
                  >
                    {DOCUMENT_GROUPS.map((g) => (
                      <option key={g.id} value={g.id}>{g.name}</option>
                    ))}
                  </select>
                  {(() => {
                    const grp = getDocumentGroupById(selectedGroupId);
                    if (!grp) return null;
                    return (
                      <p className="support-copy" style={{ margin: "6px 0 0" }}>
                        {grp.description} <em>(Grouping choice only — does not impose mandatory government requirements.)</em>
                      </p>
                    );
                  })()}
                </section>
              )}

              {checkMode === "welfare_scheme" && (
                <section className="step-section">
                  <div className="step-kicker">Step 2 &middot; Choose welfare scheme</div>
                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "8px" }}>
                    <input
                      type="search"
                      value={schemeSearch}
                      onChange={(e) => setSchemeSearch(e.target.value)}
                      placeholder="Search welfare schemes, authorities, or sectors..."
                      aria-label="Search welfare schemes"
                      style={{ flex: "1 1 220px", padding: "8px 10px", border: "1px solid var(--stone, #A69A84)", borderRadius: "4px" }}
                    />
                    <select
                      value={jurisdictionFilter}
                      onChange={(e) => setJurisdictionFilter(e.target.value)}
                      aria-label="Filter by jurisdiction"
                      style={{ padding: "8px 10px", border: "1px solid var(--stone, #A69A84)", borderRadius: "4px" }}
                    >
                      <option value="ALL">All Jurisdictions</option>
                      <option value="Central Government">Central Government</option>
                      <option value="Odisha Government">Odisha Government</option>
                      <option value="Other State Governments">Other State Governments</option>
                    </select>
                  </div>
                  <select
                    className="scheme-select-lg"
                    value={schemeId}
                    onChange={(e) => setSchemeId(e.target.value)}
                    aria-label="Choose scheme"
                  >
                    {filteredSchemes.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} [{s.jurisdiction} · {s.sourceRecord.approval_state}]
                      </option>
                    ))}
                  </select>
                  {!currentScheme ? (
                    <div className="notice-bar error" role="alert" style={{ marginTop: "8px" }}>
                      Selected welfare scheme &lsquo;{schemeId}&rsquo; is unknown or unavailable in the governed catalogue.
                    </div>
                  ) : (
                    <>
                      <p className="support-copy" style={{ margin: "6px 0 0" }}>
                        {currentScheme.description}
                      </p>
                      <div style={{ marginTop: "8px", padding: "8px 10px", border: "1px solid var(--stone, #A69A84)", borderRadius: "4px", fontSize: "0.82rem" }}>
                        <strong>Source Governance ({currentScheme.sourceRecord.approval_state}):</strong>{" "}
                        {currentScheme.sourceRecord.issuing_authority} &middot; Rule{" "}
                        <span style={{ fontFamily: "var(--font-mono, monospace)" }}>{currentScheme.sourceRecord.rule_id}</span>{" "}
                        v{currentScheme.sourceRecord.rule_version} &middot; Recheck: {currentScheme.sourceRecord.next_recheck_at}
                      </div>
                      <ul className="needed-docs-list" aria-label="Documents needed">
                        {currentScheme.slots.map((slot) => {
                          const matched = preflight.matchedSlots.some((m) => m.slot.slot === slot.slot);
                          return (
                            <li key={slot.slot} className="needed-doc-row">
                              {matched ? (
                                <IconCheckCircle size={15} className="text-emerald" />
                              ) : (
                                <IconAlertTriangle size={15} className="text-amber" />
                              )}
                              <span>{slot.label} {slot.mandatory ? "(Required)" : "(Optional)"}</span>
                            </li>
                          );
                        })}
                      </ul>
                    </>
                  )}
                </section>
              )}

              <section className="step-section">
                <div className="step-kicker">Step 3 &middot; Add your documents</div>
                <div
                  className={`upload-zone ${isDragging ? "dragging" : ""}`}
                  onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
                  onDragLeave={(e) => { e.preventDefault(); setIsDragging(false); }}
                  onDrop={(e) => {
                    e.preventDefault();
                    setIsDragging(false);
                    const paths = Array.from(e.dataTransfer.files)
                      .map((f: any) => f.path)
                      .filter((p): p is string => typeof p === "string" && p.length > 0);
                    handleSelectDocuments(paths.length > 0 ? paths : undefined);
                  }}
                >
                  <div className="h2-editorial" style={{ fontSize: "1.35rem" }}>
                    Drop your PDF, PNG, or JPG files here
                  </div>
                  <p className="support-copy" style={{ margin: "6px 0 0" }}>
                    Up to 25 MB per file. Once added, we check file quality and compare details across your documents.
                  </p>
                  <div className="upload-zone-actions">
                    <button type="button" className="btn btn-primary" onClick={() => handleSelectDocuments()}>
                      Browse files on your computer
                    </button>
                  </div>
                  <div className="sample-links">
                    Want to try it first? Load a sample:{" "}
                    <button type="button" className="link-btn" onClick={() => handleLoadSample("pkt_01_clean")}>
                      Clean sample packet
                    </button>{" "}
                    &middot;{" "}
                    <button type="button" className="link-btn" onClick={() => handleLoadSample("pkt_02_name_conflict")}>
                      Name difference sample
                    </button>
                  </div>
                </div>
              </section>

              {documents.length > 0 && (
                <section className="step-section">
                  <div className="step-kicker">Step 3 &middot; Your uploaded documents ({documents.length})</div>
                  <ul className="uploaded-list">
                    {documents.map((doc) => {
                      const slot =
                        checkMode === "welfare_scheme" && currentScheme
                          ? matchDocumentToSlot(doc.name, currentScheme)
                          : null;
                      const suggested = suggestDocumentTypeForFilename(doc.name);
                      const typeLabel =
                        checkMode === "single_document"
                          ? getDocumentTypeById(selectedDocType)?.label || selectedDocType
                          : slot
                          ? slot.label
                          : suggested
                          ? `Suggested: ${suggested.label}`
                          : "Supporting document";
                      return (
                        <li key={doc.id} className="uploaded-row">
                          <div className="uploaded-row-info">
                            <strong>{doc.name}</strong>
                            <span className="support-copy">
                              {typeLabel} &middot; {(doc.size / 1024).toFixed(1)} KB
                            </span>
                          </div>
                          <div className="uploaded-row-actions">
                            <button type="button" className="link-btn" onClick={() => handleReplaceDocument(doc)}>
                              Replace
                            </button>
                            <button type="button" className="link-btn" onClick={() => handleRemoveDocument(doc)}>
                              Remove
                            </button>
                          </div>
                        </li>
                      );
                    })}
                  </ul>

                  {preflight.missingMandatorySlots.length > 0 && (
                    <div className="missing-note" role="status">
                      <strong>Still needed:</strong>{" "}
                      {preflight.missingMandatorySlots.map((s) => s.label).join(", ")}
                    </div>
                  )}

                  {preflight.issues.length > 0 && (
                    <div className="missing-note" role="status" style={{ marginTop: "8px", borderLeftColor: "var(--ox-blood, #704C43)" }}>
                      <strong>Preflight Notices:</strong>{" "}
                      {preflight.issues.map((iss) => iss.title).join(" · ")}
                    </div>
                  )}

                  <div style={{ marginTop: "12px", display: "flex", alignItems: "center", gap: "10px", fontSize: "0.875rem" }}>
                    <label htmlFor="as-of-date-input"><strong>Audit reference date (as-of):</strong></label>
                    <input
                      id="as-of-date-input"
                      type="date"
                      value={asOfDate}
                      onChange={(e) => setAsOfDate(e.target.value)}
                      style={{ fontFamily: "var(--font-mono, monospace)", padding: "4px 8px", border: "1px solid var(--stone, #A69A84)", borderRadius: "4px" }}
                    />
                  </div>

                  <div style={{ marginTop: "28px", display: "flex", alignItems: "center", gap: "16px" }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-lg"
                      onClick={handleStartVerification}
                      disabled={!preflight.isReadyForAudit}
                    >
                      Check my documents
                    </button>
                    {!preflight.isReadyForAudit && (
                      <span className="support-copy">
                        Add all required documents above to begin checking.
                      </span>
                    )}
                  </div>
                  <p className="home-quiet-note" style={{ marginTop: "16px" }}>
                    DocuReady assists with document preparation and consistency checks. It does not authenticate documents, decide official eligibility, or approve, reject, or submit government applications. Uncertain results require human review.
                  </p>
                </section>
              )}
            </div>
          )}

          {/* 4. RESULTS */}
          {screen === "results" && auditResult && (
            <ResultsExperience
              auditResult={auditResult}
              documents={documents}
              evidenceItems={normalizedData.evidenceItems}
              previousScore={previousScore}
              evidenceGraph={evidenceGraph}
              duplicates={duplicates}
              auditHistory={auditHistory}
              runComparison={runComparison}
              onInspectDocument={handleSelectFindingForReview}
              onOpenComparison={() => setScreen("comparison")}
              onReplaceDocumentByName={handleReplaceByName}
              onExportReport={handleExport}
              onStartNewCheck={() => setScreen("new_check")}
              onClearSession={handleClearSession}
            />
          )}

          {/* 5. CROSS-DOCUMENT COMPARISON */}
          {screen === "comparison" && (
            <div className="page-container-wide">
              <div style={{ marginBottom: "20px" }}>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setScreen("results")}>
                  ← Back to results
                </button>
              </div>
              <CrossDocComparison
                auditResult={auditResult}
                evidenceItems={normalizedData.evidenceItems}
                onInspectEvidence={(ev) => handleSelectFindingForReview(ev.ruleId, ev)}
                onSelectRule={(ruleId) => handleSelectFindingForReview(ruleId)}
              />
            </div>
          )}

          {/* 6. MY CHECKS */}
          {screen === "my_checks" && (
            <div className="page-container">
              <h1 className="h1-editorial">My checks</h1>
              <p className="lead-newsreader">
                Recent document checks performed on this device.
              </p>

              <div style={{ display: "flex", gap: "8px", marginBottom: "24px" }}>
                {(["all", "attention", "clear"] as const).map((f) => (
                  <button
                    key={f}
                    type="button"
                    className={`btn btn-sm ${checksFilter === f ? "btn-primary" : "btn-secondary"}`}
                    onClick={() => setChecksFilter(f)}
                  >
                    {f === "all" ? "All" : f === "attention" ? "Needs attention" : "Everything looks okay"}
                  </button>
                ))}
              </div>

              {filteredChecks.length === 0 ? (
                <p className="body-copy">
                  No checks recorded yet. Start a document check to see your history here.
                </p>
              ) : (
                <ul className="uploaded-list">
                  {filteredChecks.map((chk) => (
                    <li key={chk.packetId} className="uploaded-row">
                      <div className="uploaded-row-info">
                        <strong>{chk.schemeName}</strong>
                        <span className="support-copy">
                          {chk.date} &middot; {chk.docCount} documents &middot;{" "}
                          {chk.overallStatus === "NO_ISSUES_FOUND" ? "Everything looks consistent" : "Needs attention"}
                        </span>
                      </div>
                      <div>
                        {currentPacket?.packetId === chk.packetId && auditResult ? (
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setScreen("results")}>
                            Open results
                          </button>
                        ) : (
                          <span className="support-copy">Completed ({chk.score}/100)</span>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* 7. HELP */}
          {screen === "help" && (
            <div className="page-container">
              <h1 className="h1-editorial">Help &amp; Guidance</h1>
              <p className="lead-newsreader">
                Plain answers about how DocuReady works and what its results mean.
              </p>

              <div className="step-section">
                <h2 className="h2-editorial">What does DocuReady check?</h2>
                <p className="body-copy">
                  DocuReady checks whether your required documents are present, whether details like names, dates of birth, and income figures match across documents, and whether any pages are difficult to read.
                </p>
              </div>

              <div className="step-section">
                <h2 className="h2-editorial">Why does it sometimes ask for human review?</h2>
                <p className="body-copy">
                  If a scan is slightly blurry or a name uses an abbreviation (for example, an initial instead of a full middle name), DocuReady pauses and asks you to confirm it yourself rather than guessing.
                </p>
              </div>

              <div className="step-section">
                <h2 className="h2-editorial">What DocuReady cannot decide</h2>
                <p className="body-copy">
                  DocuReady is a preparation aid. It does not decide official scheme eligibility, authenticate identities, or replace review by the government portal or welfare department.
                </p>
              </div>
            </div>
          )}
        </main>
      )}

      <AboutModal
        isOpen={showAbout}
        appVersion={diagnosticReport?.appVersion || "0.1.0"}
        onClose={() => setShowAbout(false)}
      />

      {showDiagnostics && diagnosticReport && (
        <div className="modal-backdrop" onClick={() => setShowDiagnostics(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 className="h2-editorial">System &amp; Runtime Diagnostics</h2>
            <p className="support-copy">
              Version {diagnosticReport.appVersion} &middot; {diagnosticReport.platform} ({diagnosticReport.arch}) &middot; Python {diagnosticReport.pythonVersion} &middot; Tesseract {diagnosticReport.ocrAvailable ? diagnosticReport.tesseractVersion || "Active" : "Unavailable"}
            </p>
            <p className="support-copy">
              Zero applicant data is included in this diagnostic summary.
            </p>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowDiagnostics(false)}>
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

class RendererErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { hasError: boolean; errorText: string }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorText: "" };
  }
  static getDerivedStateFromError(error: unknown) {
    return { hasError: true, errorText: error instanceof Error ? error.message : String(error) };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: "48px", maxWidth: "600px", margin: "48px auto" }}>
          <h2>DocuReady Recovery</h2>
          <p>{this.state.errorText}</p>
          <button type="button" onClick={() => window.location.reload()}>Reload</button>
        </div>
      );
    }
    return this.props.children;
  }
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <RendererErrorBoundary>
      <App />
    </RendererErrorBoundary>
  </React.StrictMode>
);
