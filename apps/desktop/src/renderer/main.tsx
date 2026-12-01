import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { findMatchingDocumentForEvidence, normalizeFindingsAndEvidence } from "../shared/evidence.ts";
import type {
  ApplicantSessionState,
  AuditProgress,
  AuditStatusResponse,
  DiagnosticReport,
  DocumentDescriptor,
  EngineHealth,
  NormalizedEvidenceItem,
  PacketDescriptor,
  RedactedAuditResult,
  SchemeMetadata,
  SlotStatusSummary,
  WorkflowStage
} from "../shared/types.ts";
import { DocumentNav } from "./components/DocumentNav.tsx";
import { DocumentReplacementPanel } from "./components/DocumentReplacementPanel.tsx";
import { EvidenceViewer } from "./components/EvidenceViewer.tsx";
import { FindingPanel } from "./components/FindingPanel.tsx";
import { reconcileRefreshSession } from "./workflowHelpers.ts";
import "./styles.css";

function App(): React.JSX.Element {
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [schemes, setSchemes] = useState<SchemeMetadata[]>([]);
  const [appSession, setAppSession] = useState<ApplicantSessionState | null>(null);
  const [documents, setDocuments] = useState<DocumentDescriptor[]>([]);
  const [schemeId, setSchemeId] = useState<string>("generic.demo");
  const [workflowStage, setWorkflowStage] = useState<WorkflowStage>("SCHEME_SELECTED");
  const [asOfDate, setAsOfDate] = useState<string>("2026-11-16");
  const [currentPacket, setCurrentPacket] = useState<PacketDescriptor | null>(null);
  const [auditSourceId, setAuditSourceId] = useState<string | null>(null);
  const [auditStatus, setAuditStatus] = useState<string>("idle");
  const [progress, setProgress] = useState<AuditProgress | null>(null);
  const [auditResult, setAuditResult] = useState<RedactedAuditResult | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [exportMessage, setExportMessage] = useState<string | null>(null);

  // Evidence & Workspace inspection state
  const [activeDocumentId, setActiveDocumentId] = useState<string | null>(null);
  const [activeDocumentBytes, setActiveDocumentBytes] = useState<Uint8Array | null>(null);
  const [selectedRuleId, setSelectedRuleId] = useState<string | null>(null);
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);
  const [targetPage, setTargetPage] = useState<number>(1);
  const [bytesCache, setBytesCache] = useState<Record<string, Uint8Array>>({});
  const [diagnosticReport, setDiagnosticReport] = useState<DiagnosticReport | null>(null);
  const [showDiagnosticsModal, setShowDiagnosticsModal] = useState<boolean>(false);

  // A7 Phase 2: Document replacement state
  const [replacementTargetDocId, setReplacementTargetDocId] = useState<string>("");
  const [replacementCandidate, setReplacementCandidate] = useState<DocumentDescriptor | null>(null);
  const [replacementReaudit, setReplacementReaudit] = useState<boolean>(true);
  const [isReplacing, setIsReplacing] = useState<boolean>(false);
  const [replacementStatus, setReplacementStatus] = useState<"idle" | "running" | "succeeded" | "failed">("idle");
  const [replacementMessage, setReplacementMessage] = useState<string | null>(null);
  const [desktopDocIdByBackendDocId, setDesktopDocIdByBackendDocId] = useState<Record<string, string>>({});
  const [isRefreshingSession, setIsRefreshingSession] = useState<boolean>(false);
  const [isStartingSession, setIsStartingSession] = useState<boolean>(true);
  const sessionGenerationRef = useRef<number>(0);
  const documentsRef = useRef<DocumentDescriptor[]>(documents);
  documentsRef.current = documents;

  useEffect(() => {
    // Initial health check
    if (window.docureadyDesktop) {
      window.docureadyDesktop
        .getEngineHealth()
        .then(setHealth)
        .catch((err) => {
          setHealth({
            ok: false,
            sidecar: "error",
            protocol: 1,
            engineVersion: "unknown",
            pythonVersion: "unknown",
            pdfBackend: "unknown",
            ocrAvailable: false,
            status: "error",
            error: String(err)
          });
        });

      window.docureadyDesktop
        .listSchemes()
        .then(async (loaded) => {
          let activeScheme = schemeId;
          if (Array.isArray(loaded) && loaded.length > 0) {
            setSchemes(loaded);
            if (!loaded.some((s) => s.scheme_id === schemeId)) {
              activeScheme = loaded[0].scheme_id;
              setSchemeId(activeScheme);
            }
          }
          const session = await window.docureadyDesktop.startApplication(activeScheme, asOfDate);
          setAppSession(session);
          setWorkflowStage(session.stage);
        })
        .catch((err) => {
          setWorkflowStage("RECOVERABLE_ERROR");
          setErrorMessage(err instanceof Error ? err.message : String(err));
        })
        .finally(() => {
          setIsStartingSession(false);
        });

      // Subscribe to progress events
      const unsubscribe = window.docureadyDesktop.onAuditProgress((p) => {
        setProgress(p);
      });

      return () => {
        unsubscribe();
      };
    }
  }, []);

  // Compute normalized findings and evidence
  const normalizedData = useMemo(() => {
    return normalizeFindingsAndEvidence(auditResult, documents);
  }, [auditResult, documents]);

  // Compute finding counts per document
  const findingCountsByDocument = useMemo(() => {
    const counts: Record<string, { pass: number; fail: number; warn: number }> = {};
    for (const doc of documents) {
      counts[doc.name] = { pass: 0, fail: 0, warn: 0 };
    }

    if (auditResult && Array.isArray(auditResult.findings)) {
      for (const finding of auditResult.findings) {
        const involved = finding.documents_involved || [];
        const isFail = finding.status === "FAIL" || finding.status === "MISSING";
        const isWarn = finding.status === "WARN";
        const isPass = finding.status === "PASS";

        for (const doc of documents) {
          const matches =
            involved.includes(doc.name) ||
            involved.some((inv) => doc.name.toLowerCase().includes(inv.toLowerCase()));
          if (matches) {
            if (isFail) counts[doc.name].fail++;
            else if (isWarn) counts[doc.name].warn++;
            else if (isPass) counts[doc.name].pass++;
          }
        }
      }
    }
    return counts;
  }, [documents, auditResult]);

  // Get active document object
  const activeDocument = useMemo(() => {
    if (!activeDocumentId && documents.length > 0) {
      return documents[0];
    }
    return documents.find((d) => d.id === activeDocumentId) || null;
  }, [activeDocumentId, documents]);

  // Fetch binary bytes when active document changes
  useEffect(() => {
    let isCancelled = false;

    if (!activeDocument) {
      setActiveDocumentBytes(null);
      return;
    }

    if (bytesCache[activeDocument.id]) {
      setActiveDocumentBytes(bytesCache[activeDocument.id]);
      return;
    }

    if (window.docureadyDesktop) {
      window.docureadyDesktop
        .getDocumentBinary(activeDocument.id)
        .then((bytes) => {
          if (!isCancelled && bytes) {
            setBytesCache((prev) => ({ ...prev, [activeDocument.id]: bytes }));
            setActiveDocumentBytes(bytes);
          }
        })
        .catch((err) => {
          console.error(`Failed to load document binary for '${activeDocument.name}':`, err);
        });
    }

    return () => {
      isCancelled = true;
    };
  }, [activeDocument, bytesCache]);

  useEffect(() => {
    // Keyboard listener for Escape to close modal
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && showDiagnosticsModal) {
        setShowDiagnosticsModal(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [showDiagnosticsModal]);

  const handleSelectDocuments = async () => {
    const opGen = sessionGenerationRef.current;
    try {
      setErrorMessage(null);
      const selected = await window.docureadyDesktop.selectDocuments();
      if (sessionGenerationRef.current !== opGen) return;
      if (selected.length > 0) {
        // If an audit was already run, invalidate old audit results since documents changed
        if (auditResult) {
          setAuditResult(null);
          setCurrentPacket(null);
          setAuditSourceId(null);
          setAuditStatus("idle");
          setProgress(null);
          setSelectedRuleId(null);
          setSelectedEvidenceId(null);
        }

        if (appSession) {
          const wfRes = await window.docureadyDesktop.addWorkflowDocuments(
            appSession.app_id,
            selected.map((d) => d.id)
          );
          if (sessionGenerationRef.current !== opGen) return;
          setAppSession(wfRes.session);
          setWorkflowStage(wfRes.session.stage);
          const acceptedIdSet = wfRes.acceptedDocumentIds
            ? new Set(wfRes.acceptedDocumentIds)
            : null;
          const acceptedNames = new Set(wfRes.upload.accepted);
          const committedAdditions = acceptedIdSet
            ? selected.filter((d) => acceptedIdSet.has(d.id))
            : selected.filter((d) => acceptedNames.has(d.name));
          if (committedAdditions.length > 0) {
            setDocuments((prev) => {
              const existingIds = new Set(prev.map((d) => d.id));
              const additions = committedAdditions.filter((d) => !existingIds.has(d.id));
              const next = [...prev, ...additions];
              if (!activeDocumentId && next.length > 0) {
                setActiveDocumentId(next[0].id);
              }
              return next;
            });
            setDesktopDocIdByBackendDocId((prevMap) => ({
              ...prevMap,
              ...wfRes.desktopDocIdByBackendDocId
            }));
          }
          if (wfRes.upload.rejected.length > 0) {
            setErrorMessage(
              wfRes.upload.rejected.map((r) => `${r.file_name}: ${r.reason}`).join("; ")
            );
          }
        } else {
          setDocuments((prev) => {
            const existingIds = new Set(prev.map((d) => d.id));
            const additions = selected.filter((d) => !existingIds.has(d.id));
            const next = [...prev, ...additions];
            if (!activeDocumentId && next.length > 0) {
              setActiveDocumentId(next[0].id);
            }
            return next;
          });
        }
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDocumentSelect = (doc: DocumentDescriptor) => {
    setActiveDocumentId(doc.id);
  };

  const handleRunAudit = async () => {
    if (auditStatus === "running") {
      return; // Concurrency guard against double-clicks
    }

    if (documents.length === 0) {
      setErrorMessage("Please select at least one document to audit.");
      return;
    }

    const opGen = sessionGenerationRef.current;

    try {
      setErrorMessage(null);
      setExportMessage(null);
      setAuditStatus("running");
      setWorkflowStage("EXECUTING_SCHEME");
      setProgress({
        jobId: "init",
        stage: "staging",
        completed: 0,
        total: 5,
        percent: 0
      });

      // Execute via backend ApplicantWorkflowManager when session is active
      if (appSession) {
        setCurrentPacket(null);
        const executed = await window.docureadyDesktop.executeWorkflowScheme(appSession.app_id, asOfDate);
        if (sessionGenerationRef.current !== opGen) return;
        setAppSession(executed);
        setWorkflowStage(executed.stage);
        if (executed.audit_result) {
          setAuditStatus("completed");
          setAuditResult(executed.audit_result);
          setAuditSourceId(executed.app_id);
          if (executed.audit_result.findings.length > 0) {
            handleSelectFinding(executed.audit_result.findings[0].rule_id);
          }
        } else {
          setAuditResult(null);
          setAuditSourceId(null);
          setAuditStatus("failed");
          setErrorMessage(executed.last_error || "Scheme execution did not return results.");
        }
        return;
      }

      // Legacy packet fallback when session was not initialized
      const packet = await window.docureadyDesktop.createPacket({
        documentIds: documents.map((d) => d.id),
        schemeId,
        asOf: asOfDate
      });
      if (sessionGenerationRef.current !== opGen) return;
      setCurrentPacket(packet);
      setAuditSourceId(packet.packetId);

      // 2. Start audit
      const response: AuditStatusResponse = await window.docureadyDesktop.startAudit(
        packet.packetId
      );
      if (sessionGenerationRef.current !== opGen) return;

      if (response.status === "completed" && response.result) {
        setAuditStatus("completed");
        setAuditResult(response.result);
        setWorkflowStage(
          response.result.overall_status === "NO_ISSUES_FOUND"
            ? "RESULTS_AVAILABLE"
            : "REVIEW_REQUIRED"
        );
        if (response.result.findings.length > 0) {
          handleSelectFinding(response.result.findings[0].rule_id);
        }
      } else if (response.status === "failed") {
        setAuditStatus("failed");
        setWorkflowStage("RECOVERABLE_ERROR");
        setErrorMessage(response.error?.message || "Audit execution failed.");
      } else if (response.status === "cancelled") {
        setAuditStatus("cancelled");
        setWorkflowStage("READY_FOR_VALIDATION");
      }
    } catch (err) {
      if (sessionGenerationRef.current !== opGen) return;
      setAuditStatus("failed");
      setWorkflowStage("RECOVERABLE_ERROR");
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleValidateSlots = async () => {
    if (!appSession || auditStatus === "running") return;
    try {
      setErrorMessage(null);
      const validated = await window.docureadyDesktop.validateWorkflowDocuments(appSession.app_id, asOfDate);
      setAppSession(validated);
      setWorkflowStage(validated.stage);
      setAuditResult(validated.audit_result ?? null);
      setAuditSourceId(validated.audit_result ? validated.app_id : null);
      if (!validated.audit_result) {
        setAuditStatus("idle");
        setSelectedRuleId(null);
        setSelectedEvidenceId(null);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.toLowerCase().includes("expired") || msg.toLowerCase().includes("not found")) {
        setAppSession(null);
        setAuditResult(null);
        setAuditSourceId(null);
        setWorkflowStage("NO_APPLICATION");
      } else {
        setWorkflowStage("RECOVERABLE_ERROR");
        try {
          const refreshed = await window.docureadyDesktop.getWorkflowSession(appSession.app_id);
          setAppSession(refreshed);
          setWorkflowStage(refreshed.stage);
          setAuditResult(refreshed.audit_result ?? null);
          setAuditSourceId(refreshed.audit_result ? refreshed.app_id : null);
        } catch {
          // Preserve current error state if refresh fails
        }
      }
      setErrorMessage(msg);
    }
  };

  useEffect(() => {
    const activeDocs = (appSession?.documents || []).filter((d) => d.state === "ACTIVE");
    if (activeDocs.length === 0) {
      if (replacementTargetDocId) setReplacementTargetDocId("");
      return;
    }
    if (!activeDocs.some((d) => d.doc_id === replacementTargetDocId)) {
      setReplacementTargetDocId(activeDocs[0].doc_id);
    }
  }, [appSession, replacementTargetDocId]);

  const handleChooseReplacementFile = async () => {
    if (isReplacing || auditStatus === "running") return;
    try {
      setErrorMessage(null);
      const selected = await window.docureadyDesktop.selectDocuments();
      if (selected.length > 0) {
        setReplacementCandidate(selected[0]);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleConfirmReplacement = async () => {
    if (!appSession || !replacementCandidate || !replacementTargetDocId || isReplacing || auditStatus === "running") {
      return;
    }
    const targetDoc = (appSession.documents || []).find((d) => d.doc_id === replacementTargetDocId);
    if (!targetDoc || targetDoc.state !== "ACTIVE") {
      setErrorMessage("Selected target document is no longer active.");
      return;
    }

    setIsReplacing(true);
    setReplacementStatus("running");
    setReplacementMessage(null);
    setErrorMessage(null);
    setExportMessage(null);
    if (replacementReaudit) {
      setAuditStatus("running");
      setWorkflowStage("EXECUTING_SCHEME");
    }

    const opGen = sessionGenerationRef.current;
    const prevHistoryCount = (appSession.replacement_history || []).length;
    try {
      const updated = await window.docureadyDesktop.replaceWorkflowDocument({
        appId: appSession.app_id,
        documentId: replacementCandidate.id,
        targetDocId: replacementTargetDocId,
        reaudit: replacementReaudit
      });
      if (sessionGenerationRef.current !== opGen) {
        return;
      }
      setCurrentPacket(null);
      setAppSession(updated);
      setWorkflowStage(updated.stage);
      setAuditResult(updated.audit_result ?? null);
      setAuditSourceId(updated.audit_result ? updated.app_id : null);
      setAuditStatus(updated.audit_result ? "completed" : "idle");
      setSelectedRuleId(null);
      setSelectedEvidenceId(null);

      const replacedDesktopId = desktopDocIdByBackendDocId[targetDoc.doc_id];
      setDocuments((prev) => {
        const filtered = prev.filter(
          (d) => d.id !== replacedDesktopId && d.id !== replacementCandidate.id
        );
        return [...filtered, replacementCandidate];
      });
      const newBackendDocId = updated.replacement_history?.at(-1)?.replacement_doc_id;
      setDesktopDocIdByBackendDocId((prevMap) => {
        const nextMap = { ...prevMap };
        delete nextMap[targetDoc.doc_id];
        if (newBackendDocId) {
          nextMap[newBackendDocId] = replacementCandidate.id;
        }
        return nextMap;
      });
      setActiveDocumentId(replacementCandidate.id);
      setReplacementCandidate(null);
      setReplacementStatus("succeeded");
      setReplacementMessage(
        replacementReaudit
          ? `Replaced '${targetDoc.file_name}' and completed re-audit.`
          : `Replaced '${targetDoc.file_name}'. Re-audit required before relying on findings.`
      );
      if (updated.audit_result && updated.audit_result.findings.length > 0) {
        handleSelectFinding(updated.audit_result.findings[0].rule_id);
      }
    } catch (err) {
      if (sessionGenerationRef.current !== opGen) {
        return;
      }
      const msg = err instanceof Error ? err.message : String(err);
      setAuditResult(null);
      setAuditSourceId(null);
      setAuditStatus("failed");
      setReplacementStatus("failed");
      if (msg.toLowerCase().includes("expired") || msg.toLowerCase().includes("not found")) {
        setReplacementMessage(msg);
        setAppSession(null);
        setWorkflowStage("NO_APPLICATION");
      } else {
        setWorkflowStage("RECOVERABLE_ERROR");
        try {
          const refreshed = await window.docureadyDesktop.getWorkflowSession(appSession.app_id);
          if (sessionGenerationRef.current !== opGen) {
            return;
          }
          setAppSession(refreshed);
          setWorkflowStage(refreshed.stage);
          setAuditResult(refreshed.audit_result ?? null);
          setAuditSourceId(refreshed.audit_result ? refreshed.app_id : null);
          if ((refreshed.replacement_history || []).length > prevHistoryCount) {
            const replacedDesktopId = desktopDocIdByBackendDocId[targetDoc.doc_id];
            setDocuments((prev) => {
              const filtered = prev.filter(
                (d) => d.id !== replacedDesktopId && d.id !== replacementCandidate.id
              );
              return [...filtered, replacementCandidate];
            });
            const newBackendDocId = refreshed.replacement_history?.at(-1)?.replacement_doc_id;
            setDesktopDocIdByBackendDocId((prevMap) => {
              const nextMap = { ...prevMap };
              delete nextMap[targetDoc.doc_id];
              if (newBackendDocId) {
                nextMap[newBackendDocId] = replacementCandidate.id;
              }
              return nextMap;
            });
            setActiveDocumentId(replacementCandidate.id);
            setReplacementCandidate(null);
            setReplacementMessage(
              `Document '${targetDoc.file_name}' was replaced and committed, but re-audit did not complete: ${msg}`
            );
          } else {
            setReplacementMessage(`Replacement rejected before commit: ${msg}`);
          }
        } catch {
          setReplacementMessage(msg);
        }
      }
      setErrorMessage(msg);
    } finally {
      setIsReplacing(false);
    }
  };

  const handleRefreshSession = async () => {
    const opGen = sessionGenerationRef.current;
    setIsRefreshingSession(true);
    try {
      setErrorMessage(null);
      const reconciled = await reconcileRefreshSession(window.docureadyDesktop, {
        existingSession: appSession,
        schemeId,
        asOfDate,
        getCurrentDocuments: () => documentsRef.current,
        isStale: () => sessionGenerationRef.current !== opGen
      });
      if (!reconciled || sessionGenerationRef.current !== opGen) return;
      if (!appSession) {
        setDocuments(reconciled.acceptedDocs);
        if (Object.keys(reconciled.desktopDocIdByBackendDocId).length > 0) {
          setDesktopDocIdByBackendDocId(reconciled.desktopDocIdByBackendDocId);
        }
      }
      setCurrentPacket(null);
      setAppSession(reconciled.session);
      setWorkflowStage(reconciled.session.stage);
      setAuditResult(reconciled.session.audit_result ?? null);
      setAuditSourceId(reconciled.session.audit_result ? reconciled.session.app_id : null);
    } catch (err) {
      if (sessionGenerationRef.current !== opGen) return;
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.toLowerCase().includes("expired") || msg.toLowerCase().includes("not found")) {
        setAppSession(null);
        setAuditResult(null);
        setAuditSourceId(null);
        setWorkflowStage("NO_APPLICATION");
      } else {
        setWorkflowStage("RECOVERABLE_ERROR");
      }
      setErrorMessage(msg);
    } finally {
      if (sessionGenerationRef.current === opGen) {
        setIsRefreshingSession(false);
      }
    }
  };

  const handleCancelAudit = async () => {
    const targetId = appSession?.app_id || currentPacket?.packetId || auditSourceId;
    if (!targetId) return;
    try {
      const cancelRes = await window.docureadyDesktop.cancelAudit(targetId);
      if (cancelRes.status !== "cancelled") {
        if (cancelRes.error?.code === "CANCEL_RECOVERY" && appSession && targetId === appSession.app_id) {
          sessionGenerationRef.current += 1;
          setAppSession(null);
          setWorkflowStage("NO_APPLICATION");
          setAuditSourceId(null);
          setAuditStatus("idle");
          setAuditResult(null);
          setProgress(null);
          setErrorMessage(
            `${cancelRes.error.message} Your previous application session has ended; please refresh or clear the session.`
          );
          return;
        }
        setErrorMessage(cancelRes.error?.message || "Unable to cancel active audit.");
        return;
      }
      setAuditStatus("cancelled");
      setProgress(null);
      if (appSession && targetId === appSession.app_id) {
        try {
          const refreshed = await window.docureadyDesktop.getWorkflowSession(appSession.app_id);
          setAppSession(refreshed);
          setWorkflowStage(refreshed.stage);
          setAuditResult(refreshed.audit_result ?? null);
          setAuditSourceId(refreshed.audit_result ? refreshed.app_id : null);
        } catch {
          setWorkflowStage("READY_FOR_VALIDATION");
        }
      } else {
        setWorkflowStage("READY_FOR_VALIDATION");
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleExport = async (format: "json" | "markdown") => {
    const targetId = auditSourceId || auditResult?.packet_id || currentPacket?.packetId || appSession?.app_id;
    if (!targetId || !auditResult || appSession?.audit_stale) return;
    try {
      setExportMessage(null);
      const res = await window.docureadyDesktop.exportReport({
        packetId: targetId,
        format
      });
      if (res.ok && res.filePath) {
        setExportMessage(`Report exported successfully to: ${res.filePath}`);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleClearSession = async () => {
    try {
      await window.docureadyDesktop.clearSession();
      sessionGenerationRef.current += 1;
      setIsRefreshingSession(false);
      setDocuments([]);
      setCurrentPacket(null);
      setAppSession(null);
      setWorkflowStage("NO_APPLICATION");
      setReplacementTargetDocId("");
      setReplacementCandidate(null);
      setReplacementStatus("idle");
      setReplacementMessage(null);
      setIsReplacing(false);
      setDesktopDocIdByBackendDocId({});
      setAuditSourceId(null);
      setAuditStatus("idle");
      setProgress(null);
      setAuditResult(null);
      setErrorMessage(null);
      setExportMessage(null);
      setActiveDocumentId(null);
      setActiveDocumentBytes(null);
      setSelectedRuleId(null);
      setSelectedEvidenceId(null);
      setTargetPage(1);
      setBytesCache({});
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  const handleOpenDiagnostics = async () => {
    try {
      if (window.docureadyDesktop) {
        const report = await window.docureadyDesktop.getDiagnosticReport();
        setDiagnosticReport(report);
        setShowDiagnosticsModal(true);
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : String(err));
    }
  };

  // Inspect evidence callback from FindingPanel
  const handleInspectEvidence = (evidence: NormalizedEvidenceItem) => {
    setSelectedEvidenceId(evidence.id);
    setSelectedRuleId(evidence.ruleId);

    const matchingDoc = findMatchingDocumentForEvidence(documents, evidence);

    if (matchingDoc) {
      setActiveDocumentId(matchingDoc.id);
    }

    if (evidence.pageNumber !== null && evidence.pageNumber > 0) {
      setTargetPage(evidence.pageNumber);
    } else {
      setTargetPage(1);
    }
  };

  // Select finding callback (sync selection from Bounding Box or list, auto-navigating to evidence)
  const handleSelectFinding = (ruleId: string) => {
    setSelectedRuleId(ruleId);

    // Auto-navigate center viewer to the primary evidence item for this finding if present
    const firstEv = normalizedData.evidenceItems.find(
      (ev) => ev.ruleId === ruleId && ev.hasProvenance
    );

    if (firstEv) {
      setSelectedEvidenceId(firstEv.id);
      const matchingDoc = findMatchingDocumentForEvidence(documents, firstEv);
      if (matchingDoc) {
        setActiveDocumentId(matchingDoc.id);
      }
      if (firstEv.pageNumber !== null && firstEv.pageNumber > 0) {
        setTargetPage(firstEv.pageNumber);
      } else {
        setTargetPage(1);
      }
    } else {
      // If unlocated (missing doc or absent field), switch to the involved document if staged
      const finding = normalizedData.findings.find((f) => f.rule_id === ruleId);
      if (finding && finding.documents_involved && finding.documents_involved.length > 0) {
        const docName = finding.documents_involved[0];
        const matchingDoc = documents.find(
          (d) =>
            d.name === docName ||
            d.name.toLowerCase().includes(docName.toLowerCase())
        );
        if (matchingDoc) {
          setActiveDocumentId(matchingDoc.id);
        }
      }
      setSelectedEvidenceId(null);
      setTargetPage(1);
    }

    const element = document.getElementById(`finding-${ruleId}`);
    if (element) {
      element.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  };

  return (
    <main className="app-shell">
      {/* Sidebar Controls */}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">D</div>
          <div>
            <strong>DocuReady</strong>
            <span>EVIDENCE WORKSPACE</span>
          </div>
        </div>

        <div className="sidebar-section">
          <label className="section-title" htmlFor="scheme-select">SCHEME PACK</label>
          <select
            id="scheme-select"
            className="scheme-dropdown"
            value={schemeId}
            onChange={async (e) => {
              const nextScheme = e.target.value;
              setSchemeId(nextScheme);
              setAuditResult(null);
              setCurrentPacket(null);
              setAuditStatus("idle");
              if (appSession && window.docureadyDesktop) {
                try {
                  const updated = await window.docureadyDesktop.selectScheme(
                    appSession.app_id,
                    nextScheme
                  );
                  setAppSession(updated);
                  setWorkflowStage(updated.stage);
                } catch (err) {
                  setWorkflowStage("RECOVERABLE_ERROR");
                  setErrorMessage(err instanceof Error ? err.message : String(err));
                }
              } else {
                setWorkflowStage(documents.length > 0 ? "READY_FOR_VALIDATION" : "SCHEME_SELECTED");
              }
            }}
            disabled={auditStatus === "running" || isStartingSession || isRefreshingSession}
          >
            {schemes.length > 0 ? (
              schemes.map((s) => (
                <option key={s.scheme_id} value={s.scheme_id}>
                  {s.display_name}
                </option>
              ))
            ) : (
              <option value={schemeId}>{schemeId}</option>
            )}
          </select>
          <span className="workflow-stage-badge" data-stage={workflowStage}>
            Stage: {workflowStage}
          </span>
          {appSession && (
            <span className="app-id-badge">App: {appSession.app_id}</span>
          )}
        </div>

        <div className="sidebar-section">
          <label className="section-title" htmlFor="asof-input">EVALUATION DATE (AS-OF)</label>
          <input
            id="asof-input"
            type="date"
            className="date-input"
            value={asOfDate}
            onChange={(e) => setAsOfDate(e.target.value)}
            disabled={auditStatus === "running"}
          >
          </input>
        </div>

        <div className="sidebar-actions">
          <button
            className="btn btn-primary btn-block"
            type="button"
            onClick={handleSelectDocuments}
            disabled={auditStatus === "running" || isRefreshingSession || isStartingSession}
          >
            + Add Documents
          </button>

          <button
            className="btn btn-outline btn-block"
            type="button"
            onClick={handleValidateSlots}
            disabled={auditStatus === "running" || isRefreshingSession || !appSession || documents.length === 0}
          >
            Validate Slots
          </button>

          <button
            className="btn btn-outline btn-block"
            type="button"
            onClick={handleRefreshSession}
            disabled={auditStatus === "running" || isRefreshingSession}
          >
            Refresh Session
          </button>

          {auditStatus === "running" ? (
            <button
              className="btn btn-danger btn-block"
              type="button"
              onClick={handleCancelAudit}
            >
              Cancel Audit
            </button>
          ) : (
            <button
              className="btn btn-accent btn-block"
              type="button"
              onClick={handleRunAudit}
              disabled={documents.length === 0}
            >
              {auditStatus === "completed" ? "Re-Run Audit" : "Run Pre-Flight Audit"}
            </button>
          )}

          {auditResult && (
            <div className="export-sidebar-group">
              <span className="section-title">EXPORT REPORT</span>
              <div className="export-btn-row">
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => handleExport("json")}
                >
                  JSON
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => handleExport("markdown")}
                >
                  Markdown
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="sidebar-footer">
          <div className="engine-status">
            <span
              className={`status-dot ${
                health?.status === "healthy"
                  ? "dot-green"
                  : health?.status === "error"
                  ? "dot-red"
                  : "dot-yellow"
              }`}
            />
            <div className="engine-details">
              <strong>
                {health?.status === "healthy"
                  ? "Python Engine Online"
                  : "Engine Connecting..."}
              </strong>
              <span>
                v{health?.engineVersion || "0.1.0"} · Python {health?.pythonVersion || ""} ·{" "}
                {health?.pdfBackend || "pymupdf"}
              </span>
            </div>
          </div>
          <div className="privacy-badge">
            <span className="privacy-icon">🔒</span>
            <span>100% Offline · Local Workspace</span>
          </div>
        </div>
      </aside>

      {/* Main Panel */}
      <section className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <span className="topbar-breadcrumb">DOCUREADY DESKTOP / WORKSPACE</span>
            {auditResult && (
              <span className="packet-badge">Packet: {auditResult.packet_id}</span>
            )}
          </div>

          <div className="topbar-right">
            {auditResult && (
              <div className="readiness-header-pill">
                <span className="readiness-label">READINESS SCORE</span>
                <span className="readiness-score-val">
                  <strong>{auditResult.readiness_score}</strong>/100
                </span>
                <span
                  className={`status-pill ${
                    auditResult.overall_status === "NO_ISSUES_FOUND"
                      ? "pill-green"
                      : "pill-orange"
                  }`}
                >
                  {auditResult.overall_status}
                </span>
              </div>
            )}

            <button
              className="btn btn-outline btn-sm-top"
              type="button"
              onClick={handleOpenDiagnostics}
              title="System & Runtime Diagnostics"
            >
              Diagnostics ⚙
            </button>

            <button
              className="btn-clear"
              type="button"
              onClick={handleClearSession}
              disabled={auditStatus === "running"}
            >
              Clear Session
            </button>
          </div>
        </header>

        {/* Statutory Advisory Banner */}
        <div className="disclaimer-strip" role="note">
          <span className="disclaimer-icon">⚖️</span>
          <span className="disclaimer-text">
            <strong>Applicant Pre-Flight Verification:</strong> Offline clerical assistance only. Does not constitute official government certification or guaranteed portal acceptance.
          </span>
        </div>

        {/* Global Alerts / Messages */}
        {errorMessage && (
          <div className="alert alert-error" role="alert">
            <strong>Error:</strong> {errorMessage}
          </div>
        )}

        {exportMessage && (
          <div className="alert alert-success" role="status">
            <strong>Success:</strong> {exportMessage}
          </div>
        )}

        {/* Progress Bar when running */}
        {auditStatus === "running" && progress && (
          <div className="progress-banner">
            <div className="progress-label">
              <span>Audit in Progress — Stage: <strong>{progress.stage.toUpperCase()}</strong></span>
              <span>{progress.percent}%</span>
            </div>
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${progress.percent}%` }} />
            </div>
          </div>
        )}

        {/* Three-Panel Audit Workspace Layout */}
        <DocumentReplacementPanel
          session={appSession}
          selectedTargetDocId={replacementTargetDocId}
          onSelectTargetDocId={setReplacementTargetDocId}
          candidateFile={replacementCandidate}
          onChooseReplacementFile={handleChooseReplacementFile}
          reaudit={replacementReaudit}
          onToggleReaudit={setReplacementReaudit}
          onConfirmReplacement={handleConfirmReplacement}
          isReplacing={isReplacing}
          isAuditing={auditStatus === "running"}
          replacementStatus={replacementStatus}
          statusMessage={replacementMessage}
        />

        <div className="audit-workspace-layout">
          {/* Panel 1: Document Navigation (Left) */}
          <DocumentNav
            documents={documents}
            activeDocumentId={activeDocument?.id || null}
            onSelectDocument={handleDocumentSelect}
            findingCountsByDocument={findingCountsByDocument}
            slotStatuses={
              auditResult?.slot_statuses ||
              (appSession && appSession.slot_statuses.length > 0
                ? appSession.slot_statuses
                : undefined) ||
              schemes
                .find((s) => s.scheme_id === schemeId)
                ?.slots.map(
                  (slot): SlotStatusSummary => ({
                    slot_id: slot.slot_id,
                    display_name: slot.display_name,
                    scheme_id: schemeId,
                    required: slot.required,
                    state: slot.required ? "MISSING" : "OPTIONAL_ABSENT",
                    satisfied: false,
                    assigned_document: null,
                    detected_type: null,
                    duplicate_documents: [],
                    reason_code: null,
                    reason: slot.required
                      ? "Required document pending upload/audit."
                      : "Optional document.",
                    needs_review: false,
                    action_required: slot.required
                  })
                )
            }
            isAuditing={auditStatus === "running"}
          />

          {/* Panel 2: Central PDF Evidence Viewer */}
          <EvidenceViewer
            document={activeDocument}
            documentBytes={activeDocumentBytes}
            evidenceItems={normalizedData.evidenceItems}
            selectedEvidenceId={selectedEvidenceId}
            onSelectEvidence={(item) => setSelectedEvidenceId(item.id)}
            onSelectFinding={handleSelectFinding}
            targetPage={targetPage}
          />

          {/* Panel 3: Finding & Explainability Panel (Right) */}
          <FindingPanel
            findings={normalizedData.findings}
            evidenceItems={normalizedData.evidenceItems}
            selectedRuleId={selectedRuleId}
            onSelectFinding={handleSelectFinding}
            onInspectEvidence={handleInspectEvidence}
          />
        </div>
      </section>

      {/* Release Diagnostics Modal */}
      {showDiagnosticsModal && diagnosticReport && (
        <div className="modal-backdrop" onClick={() => setShowDiagnosticsModal(false)}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>System & Runtime Diagnostics</h3>
              <button
                type="button"
                className="btn-close"
                onClick={() => setShowDiagnosticsModal(false)}
              >
                ✕
              </button>
            </div>
            <div className="modal-body">
              <div className="diag-grid">
                <div className="diag-item">
                  <span className="diag-lbl">Desktop Application</span>
                  <span className="diag-val">v{diagnosticReport.appVersion} ({diagnosticReport.platform}-{diagnosticReport.arch})</span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">Sidecar Architecture</span>
                  <span className="diag-val">
                    {diagnosticReport.sidecarType === "packaged_binary"
                      ? "Packaged Standalone Binary (PyInstaller)"
                      : "Python Script Mode (Development)"}
                  </span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">Engine Version</span>
                  <span className="diag-val">v{diagnosticReport.engineVersion} (Protocol v{diagnosticReport.protocolVersion})</span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">Python Runtime</span>
                  <span className="diag-val">Python {diagnosticReport.pythonVersion}</span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">Active PDF Backend</span>
                  <span className="diag-val">{diagnosticReport.pdfBackend.toUpperCase()} (Top-Left Provenance Coordinates)</span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">OCR Runtime</span>
                  <span className="diag-val">
                    {diagnosticReport.ocrAvailable
                      ? `Tesseract ${diagnosticReport.tesseractVersion || "Active"} (${diagnosticReport.isBundled ? "Bundled Resource" : "System Prerequisite, Discovered"})`
                      : "Not Installed (System Prerequisite)"}
                  </span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">OCR Languages</span>
                  <span className="diag-val">
                    {diagnosticReport.ocrLanguages.length > 0
                      ? diagnosticReport.ocrLanguages.join(", ")
                      : "eng"}
                  </span>
                </div>
                <div className="diag-item">
                  <span className="diag-lbl">Workspace Isolation</span>
                  <span className="diag-val">Active ({diagnosticReport.workspaceHealth.activeWorkspacesCount} active session packets)</span>
                </div>
              </div>

              <div className="diag-privacy-notice">
                <span>🔒</span>
                <p>
                  Zero Applicant Data. This diagnostic report contains only system runtime metadata and no document text, filenames, or personal identifiers.
                </p>
              </div>
            </div>
            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setShowDiagnosticsModal(false)}
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
