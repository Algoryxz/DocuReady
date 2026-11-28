import React, { useMemo, useState } from "react";
import type {
  AuditJobStatus,
  AuditProgress,
  DocumentDescriptor,
  LiveHighlightEvent,
  NormalizedEvidenceItem
} from "../../shared/types.ts";
import { EvidenceViewer } from "./EvidenceViewer.tsx";

export interface LiveDocumentRecord {
  fileName: string;
  documentType?: string;
  pageCount?: number;
  extractionMethod?: string;
  highlights: LiveHighlightEvent[];
}

export interface LiveVerificationViewProps {
  documents: DocumentDescriptor[];
  activeDocument: DocumentDescriptor | null;
  activeDocumentBytes: Uint8Array | null;
  progress: AuditProgress | null;
  auditStatus: AuditJobStatus;
  liveDocs: Record<string, LiveDocumentRecord>;
  activeHighlightIndex: number;
  errorMessage: string | null;
  issuesCount?: number;
  onSelectDocument: (docId: string) => void;
  onCancelAudit: () => void;
  onViewResults: () => void;
  onReturnToDocuments: () => void;
}

type TimelineState = "waiting" | "in_progress" | "completed" | "failed" | "cancelled";

interface TimelineStep {
  id: string;
  label: string;
  state: TimelineState;
}

const FIELD_PLAIN_LABELS: Record<string, string> = {
  applicant_name: "Looking for the applicant's name",
  name: "Looking for the applicant's name",
  date_of_birth: "Checking the date of birth",
  dob: "Checking the date of birth",
  issue_date: "Checking the document issue date",
  annual_income: "Reading the annual income figure",
  income: "Reading the annual income figure",
  caste_category: "Identifying the category or certificate detail",
  category: "Identifying the category or certificate detail",
  institution_name: "Identifying the institution name",
  account_number: "Checking the bank account details",
  ifsc_code: "Checking the bank branch code",
  address: "Checking the residence details",
  percentage: "Reading the academic score"
};

function describeFieldPlain(fieldName: string): string {
  const key = fieldName.toLowerCase();
  for (const [k, label] of Object.entries(FIELD_PLAIN_LABELS)) {
    if (key.includes(k)) return label;
  }
  return `Checking ${fieldName.replace(/_/g, " ")}`;
}

export const LiveVerificationView: React.FC<LiveVerificationViewProps> = ({
  documents,
  activeDocument,
  activeDocumentBytes,
  progress,
  auditStatus,
  liveDocs,
  activeHighlightIndex,
  errorMessage,
  issuesCount,
  onSelectDocument,
  onCancelAudit,
  onViewResults,
  onReturnToDocuments
}) => {
  const [showTechnical, setShowTechnical] = useState(false);

  const stage = progress?.stage || "staging";
  const substage = progress?.substage;
  const extractedCount = Object.keys(liveDocs).length;
  const isRunning = auditStatus === "running";
  const isCompleted = auditStatus === "completed";
  const isFailed = auditStatus === "failed";
  const isCancelled = auditStatus === "cancelled";

  // Build real 6-step timeline from actual sidecar stages (never premature)
  const timeline: TimelineStep[] = useMemo(() => {
    const terminalFail: TimelineState | null = isFailed ? "failed" : isCancelled ? "cancelled" : null;

    const getStepState = (stepIdx: number): TimelineState => {
      if (isCompleted) return "completed";

      // Map real stage to 0..5 index
      let currentIdx = 0;
      if (stage === "intake") currentIdx = 1;
      else if (stage === "extraction" && substage === "document_started") currentIdx = 2;
      else if (stage === "extraction" && substage === "document_extracted") currentIdx = 3;
      else if (stage === "extraction") currentIdx = 2;
      else if (stage === "validation") currentIdx = 4;
      else if (stage === "completed") currentIdx = 5;

      if (terminalFail) {
        if (stepIdx < currentIdx) return "completed";
        if (stepIdx === currentIdx) return terminalFail;
        return "waiting";
      }

      if (stepIdx < currentIdx) return "completed";
      if (stepIdx === currentIdx) return "in_progress";
      return "waiting";
    };

    return [
      { id: "received", label: "Document received", state: getStepState(0) },
      { id: "prepared", label: "Document prepared", state: getStepState(1) },
      { id: "reading", label: "Text reading", state: getStepState(2) },
      { id: "identifying", label: "Information identification", state: getStepState(3) },
      { id: "cross_doc", label: "Cross-document checks", state: getStepState(4) },
      { id: "results", label: "Results preparation", state: getStepState(5) }
    ];
  }, [stage, substage, isCompleted, isFailed, isCancelled]);

  // Real bounding-box highlights for the currently previewed document (never invented)
  const activeLiveRecord = activeDocument ? liveDocs[activeDocument.name] : undefined;
  const validHighlights = useMemo(() => {
    if (!activeLiveRecord) return [];
    return activeLiveRecord.highlights.filter(
      (h) => h.page !== null && h.page > 0 && Array.isArray(h.bounding_box) && h.bounding_box.length === 4
    );
  }, [activeLiveRecord]);

  const evidenceOverlayItems: NormalizedEvidenceItem[] = useMemo(() => {
    if (!activeDocument) return [];
    return validHighlights.map((h, idx) => ({
      id: `live-${activeDocument.name}-${h.field}-${idx}`,
      ruleId: h.field.replace(/_/g, " ").toUpperCase(),
      ruleName: describeFieldPlain(h.field),
      ruleStatus: "LIVE",
      severity: "INFO",
      field: h.field,
      documentType: activeLiveRecord?.documentType || "DOCUMENT",
      fileName: activeDocument.name,
      pageNumber: h.page,
      boundingBox: h.bounding_box,
      rawSnippet: "",
      extractedField: h.field,
      extractionMethod: activeLiveRecord?.extractionMethod || "local",
      ocrConfidence: null,
      hasProvenance: true
    }));
  }, [activeDocument, activeLiveRecord, validHighlights]);

  const activeHighlightItem =
    evidenceOverlayItems.length > 0
      ? evidenceOverlayItems[Math.min(activeHighlightIndex, evidenceOverlayItems.length - 1)]
      : null;

  const completedHighlightIds = useMemo(() => {
    if (isCompleted) return evidenceOverlayItems.map((e) => e.id);
    return evidenceOverlayItems.slice(0, activeHighlightIndex).map((e) => e.id);
  }, [evidenceOverlayItems, activeHighlightIndex, isCompleted]);

  // Plain-language explanation based strictly on real engine events
  const explanation = useMemo(() => {
    if (isFailed) {
      return {
        what: errorMessage || "The document check stopped because an error occurred.",
        why: "Stopping early prevents incomplete or misleading results.",
        next: "Return to your documents to inspect or replace the affected file."
      };
    }
    if (isCancelled) {
      return {
        what: "You cancelled the document check before it finished.",
        why: "No incomplete results are saved when a check is stopped early.",
        next: "Return to your documents whenever you are ready to run the check again."
      };
    }
    if (isCompleted) {
      const attentionSummary =
        typeof issuesCount === "number" && issuesCount > 0
          ? `We found ${issuesCount} item${issuesCount === 1 ? "" : "s"} to review.`
          : "No discrepancies or missing requirements were flagged.";
      return {
        what: `DocuReady finished reading your documents and checking them against the selected rules. ${attentionSummary}`,
        why: "Reviewing the summary helps you inspect each highlighted detail before submitting.",
        next: "Click View results to inspect the full summary and source pages."
      };
    }
    if (stage === "validation") {
      return {
        what: "Comparing information across your documents and checking scheme requirements.",
        why: "Even small differences in names, dates, or income figures across pages can delay review.",
        next: "Preparing your plain-language summary."
      };
    }
    if (stage === "extraction" && substage === "document_extracted" && progress?.fileName) {
      const highlightLabel = activeHighlightItem
        ? describeFieldPlain(activeHighlightItem.field)
        : `Finished reading ${progress.fileName}`;
      return {
        what: `${highlightLabel} in ${progress.fileName}.`,
        why: "Identifying where each detail appears lets you verify it directly on the page later.",
        next: extractedCount < documents.length
          ? "Moving to the next document in your packet."
          : "Comparing details across all documents."
      };
    }
    if (stage === "extraction" && progress?.fileName) {
      return {
        what: `Opening and reading the text in ${progress.fileName}.`,
        why: "Accurate text reading ensures details are captured faithfully from scans and PDFs.",
        next: "Identifying key applicant and certificate details on the page."
      };
    }
    return {
      what: "Opening your documents in a private local workspace.",
      why: "Everything stays on your computer while pages are prepared for reading.",
      next: "Reading the text on each page."
    };
  }, [
    isFailed,
    isCancelled,
    isCompleted,
    errorMessage,
    stage,
    substage,
    progress?.fileName,
    activeHighlightItem,
    extractedCount,
    documents.length
  ]);

  const stateBadgeLabel = (s: TimelineState): string => {
    switch (s) {
      case "completed":
        return "Completed";
      case "in_progress":
        return "In progress";
      case "failed":
        return "Failed";
      case "cancelled":
        return "Cancelled";
      default:
        return "Waiting";
    }
  };

  return (
    <div className="live-intel-layout">
      {/* Left/Center: Large PDF / Image Preview with Real Highlight Overlays */}
      <div className="live-intel-viewer">
        <div className="live-intel-doc-tabs" role="tablist" aria-label="Packet documents">
          {documents.map((doc) => {
            const isSelected = activeDocument?.id === doc.id;
            const isExtracted = Boolean(liveDocs[doc.name]);
            return (
              <button
                key={doc.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                className={`filter-rect ${isSelected ? "active" : ""}`}
                onClick={() => onSelectDocument(doc.id)}
              >
                {doc.name} {isExtracted ? "✓" : ""}
              </button>
            );
          })}
        </div>

        <EvidenceViewer
          document={activeDocument}
          documentBytes={activeDocumentBytes}
          evidenceItems={evidenceOverlayItems}
          selectedEvidenceId={activeHighlightItem?.id || null}
          activeLiveHighlightId={isRunning ? activeHighlightItem?.id || null : null}
          completedLiveHighlightIds={completedHighlightIds}
          targetPage={activeHighlightItem?.pageNumber || undefined}
          onSelectEvidence={() => {}}
          onSelectFinding={() => {}}
        />
      </div>

      {/* Right: Plain-Language Engine Explanation & Real Activity Timeline */}
      <aside className="live-intel-panel" aria-label="Live document intelligence">
        <div>
          <div className="step-kicker">
            {isCompleted
              ? "Check complete"
              : isFailed
              ? "Check stopped"
              : isCancelled
              ? "Check cancelled"
              : "Live document check"}
          </div>
          <h2 className="h2-editorial" style={{ fontSize: "1.45rem", marginBottom: "6px" }}>
            {isCompleted
              ? "Your documents are checked"
              : isFailed
              ? "Could not finish checking"
              : isCancelled
              ? "Document check cancelled"
              : "Reading your documents…"}
          </h2>
          <p className="support-copy" style={{ margin: 0 }}>
            Processed locally on this device.{" "}
            {progress && progress.total > 0
              ? `Step ${progress.completed} of ${progress.total}.`
              : ""}
          </p>
        </div>

        {progress && progress.total > 0 && (
          <div>
            <div className="live-progress-track" role="progressbar" aria-valuenow={progress.percent} aria-valuemin={0} aria-valuemax={100}>
              <div className="live-progress-fill" style={{ width: `${progress.percent}%` }} />
            </div>
          </div>
        )}

        <div className="live-explain-card" aria-live="polite">
          <div>
            <div className="live-explain-block-label">What is happening</div>
            <div className="body-copy" style={{ fontSize: "0.94rem" }}>{explanation.what}</div>
          </div>
          <div>
            <div className="live-explain-block-label">Why this is important</div>
            <div className="support-copy">{explanation.why}</div>
          </div>
          <div>
            <div className="live-explain-block-label">What happens next</div>
            <div className="support-copy">{explanation.next}</div>
          </div>
        </div>

        <div>
          <div className="step-kicker" style={{ marginBottom: "10px" }}>Activity timeline</div>
          <ul className="live-timeline">
            {timeline.map((step) => (
              <li key={step.id} className={`live-timeline-item state-${step.state}`}>
                <span style={{ fontSize: "0.9rem", fontWeight: 600 }}>{step.label}</span>
                <span className="support-copy" style={{ fontSize: "0.78rem" }}>
                  {stateBadgeLabel(step.state)}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <button
            type="button"
            className="btn btn-text btn-sm"
            aria-expanded={showTechnical}
            onClick={() => setShowTechnical((v) => !v)}
          >
            {showTechnical ? "▾ Hide technical details" : "▸ Show technical details"}
          </button>
          {showTechnical && (
            <div className="tech-meta" style={{ marginTop: "8px", padding: "10px", background: "var(--bg-inset)", borderRadius: "4px" }}>
              <div>Stage: {stage}{substage ? ` / ${substage}` : ""}</div>
              <div>Document: {activeDocument?.name || "None"}</div>
              <div>Method: {activeLiveRecord?.extractionMethod || "pending"}</div>
              <div>Located regions on document: {validHighlights.length}</div>
            </div>
          )}
        </div>

        <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", marginTop: "auto" }}>
          {isRunning && (
            <button type="button" className="btn btn-outline" onClick={onCancelAudit}>
              Cancel check
            </button>
          )}
          {isCompleted && (
            <button type="button" className="btn btn-primary" onClick={onViewResults}>
              View results
            </button>
          )}
          {(isFailed || isCancelled) && (
            <button type="button" className="btn btn-primary" onClick={onReturnToDocuments}>
              Return to documents
            </button>
          )}
        </div>
      </aside>
    </div>
  );
};
