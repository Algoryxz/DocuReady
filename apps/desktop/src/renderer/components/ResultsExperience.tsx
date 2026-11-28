import React, { useMemo, useState } from "react";
import type {
  AuditRunRecordDTO,
  DocumentDescriptor,
  DuplicateSummaryDTO,
  EvidenceGraphDTO,
  NormalizedEvidenceItem,
  RedactedAuditResult,
  RedactedFinding,
  RunComparisonDTO
} from "../../shared/types.ts";
import { toPlainFinding } from "../utils/plainLanguage.ts";

export interface ResultsExperienceProps {
  auditResult: RedactedAuditResult;
  documents: DocumentDescriptor[];
  evidenceItems: NormalizedEvidenceItem[];
  previousScore: number | null;
  evidenceGraph?: EvidenceGraphDTO | null;
  duplicates?: DuplicateSummaryDTO | null;
  auditHistory?: AuditRunRecordDTO[];
  runComparison?: RunComparisonDTO | null;
  onInspectDocument: (ruleId: string, evidence?: NormalizedEvidenceItem) => void;
  onOpenComparison: () => void;
  onReplaceDocumentByName: (documentName: string) => void;
  onExportReport: (format: "markdown" | "json") => void;
  onStartNewCheck: () => void;
  onClearSession: () => void;
}

export const ResultsExperience: React.FC<ResultsExperienceProps> = ({
  auditResult,
  documents,
  evidenceItems,
  previousScore,
  evidenceGraph,
  duplicates,
  auditHistory,
  runComparison,
  onInspectDocument,
  onOpenComparison,
  onReplaceDocumentByName,
  onExportReport,
  onStartNewCheck,
  onClearSession
}) => {
  const [showOkayGroup, setShowOkayGroup] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);

  const grouped = useMemo(() => {
    const attention: { finding: RedactedFinding; plain: ReturnType<typeof toPlainFinding> }[] = [];
    const missing: { finding: RedactedFinding; plain: ReturnType<typeof toPlainFinding> }[] = [];
    const possible: { finding: RedactedFinding; plain: ReturnType<typeof toPlainFinding> }[] = [];
    const okay: { finding: RedactedFinding; plain: ReturnType<typeof toPlainFinding> }[] = [];

    for (const finding of auditResult.findings) {
      const plain = toPlainFinding(finding, evidenceItems);
      if (plain.group === "attention") attention.push({ finding, plain });
      else if (plain.group === "missing") missing.push({ finding, plain });
      else if (plain.group === "possible") possible.push({ finding, plain });
      else okay.push({ finding, plain });
    }

    return { attention, missing, possible, okay };
  }, [auditResult.findings, evidenceItems]);

  const verdict = useMemo(() => {
    const issueCount = grouped.attention.length + grouped.missing.length + grouped.possible.length;
    if (auditResult.overall_status === "NO_ISSUES_FOUND" && issueCount === 0) {
      return {
        tone: "pass",
        badge: "Check complete · Everything looks consistent",
        headline: "Your documents look ready for review.",
        summary: `We checked ${documents.length} document${documents.length === 1 ? "" : "s"} and found no discrepancies or missing requirements.`,
        nextStep: "You can save a summary report for your records or review individual pages if you wish."
      };
    }
    if (grouped.attention.length === 0 && grouped.missing.length === 0 && grouped.possible.length > 0) {
      return {
        tone: "warn",
        badge: "Check complete · Needs a quick look",
        headline: "A few details could use your confirmation.",
        summary: `We reviewed ${documents.length} document${documents.length === 1 ? "" : "s"} and noticed ${grouped.possible.length} item${grouped.possible.length === 1 ? "" : "s"} that look slightly different or were hard to read clearly.`,
        nextStep: "Read the items below and open the document preview to confirm everything is accurate."
      };
    }
    return {
      tone: "fail",
      badge: "Check complete · Attention needed",
      headline: "Some details need attention before you submit.",
      summary: `We reviewed ${documents.length} document${documents.length === 1 ? "" : "s"} and found ${issueCount} item${issueCount === 1 ? "" : "s"} to check or replace.`,
      nextStep: "Start with the items under Needs your attention or Missing information below."
    };
  }, [auditResult.overall_status, documents.length, grouped]);

  const renderFindingArticle = (
    item: { finding: RedactedFinding; plain: ReturnType<typeof toPlainFinding> }
  ) => {
    const { finding, plain } = item;
    const ruleEv = evidenceItems.filter((ev) => ev.ruleId === finding.rule_id);
    const primaryLocatedEv = ruleEv.find(
      (ev) => ev.hasProvenance && ev.pageNumber !== null && ev.pageNumber > 0
    );
    const classCss =
      plain.group === "attention" || plain.group === "missing"
        ? "attention"
        : plain.group === "possible"
        ? "possible"
        : "okay";

    return (
      <article key={finding.rule_id} className="finding-article" id={`finding-${finding.rule_id}`}>
        <span className={`classification-label ${classCss}`}>{plain.classification}</span>
        <h3 className="finding-article-title">{plain.title}</h3>

        <div className="finding-detail-grid">
          <div>
            <div className="finding-block-label">What we noticed</div>
            <div className="body-copy">{plain.whatWeNoticed}</div>
          </div>

          <div>
            <div className="finding-block-label">Where we found it</div>
            <div className="body-copy">{plain.whereFound}</div>
          </div>

          <div>
            <div className="finding-block-label">Why this matters</div>
            <div className="body-copy">{plain.whyItMatters}</div>
          </div>

          {plain.whatYouCanDo.length > 0 && (
            <div>
              <div className="finding-block-label">What you can do</div>
              <ul style={{ margin: "4px 0 0", paddingLeft: "20px" }} className="body-copy">
                {plain.whatYouCanDo.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ul>
            </div>
          )}

          <div>
            <div className="finding-block-label">What happens next</div>
            <div className="support-copy">{plain.whatHappensNext}</div>
          </div>
        </div>

        <div className="finding-action-bar">
          {primaryLocatedEv && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onInspectDocument(finding.rule_id, primaryLocatedEv)}
            >
              View in document
            </button>
          )}
          {finding.documents_involved && finding.documents_involved.length > 0 && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onReplaceDocumentByName(finding.documents_involved[0])}
            >
              Replace {finding.documents_involved[0].toLowerCase().replace(/_/g, " ")}
            </button>
          )}
        </div>

        <details className="tech-disclosure">
          <summary>Technical &amp; source details</summary>
          <div className="tech-disclosure-body">
            <div className="tech-meta">
              Rule: {finding.rule_id} &middot; Status: {finding.status}
              {finding.reason_code ? ` · Reason: ${finding.reason_code}` : ""}
              {finding.statutory_reference ? ` · Reference: ${finding.statutory_reference}` : ""}
            </div>
            {ruleEv.length > 0 && (
              <div style={{ marginTop: "8px", display: "flex", flexDirection: "column", gap: "6px" }}>
                {ruleEv.map((ev) => (
                  <div key={ev.id} className="support-copy">
                    <strong>{ev.fileName || ev.documentType}</strong>{" "}
                    ({ev.pageNumber !== null ? `Page ${ev.pageNumber}` : "Page unavailable"}) &middot;{" "}
                    {ev.extractionMethod === "TESSERACT_OCR"
                      ? "Text read from image"
                      : ev.extractionMethod === "NONE"
                      ? "Unlocated"
                      : "Digital PDF text"}
                    {ev.ocrConfidence !== null ? ` (${Math.round(ev.ocrConfidence * 100)}% legibility)` : ""}
                    {ev.rawSnippet && !ev.rawSnippet.includes("[REDACTED")
                      ? ` — “${ev.rawSnippet}”`
                      : ev.rawSnippet.includes("[REDACTED")
                      ? " — Personal details masked for privacy"
                      : ""}
                  </div>
                ))}
              </div>
            )}
          </div>
        </details>
      </article>
    );
  };

  return (
    <div className="page-container">
      {/* Overall Verdict */}
      <header className="verdict-header">
        <span className={`verdict-badge ${verdict.tone}`}>{verdict.badge}</span>
        <h1 className="h1-editorial">{verdict.headline}</h1>
        <p className="lead-newsreader">{verdict.summary}</p>
        <p className="body-copy">
          <strong>Next step:</strong> {verdict.nextStep}
        </p>

        {previousScore !== null && previousScore !== auditResult.readiness_score && (
          <div className="callout-newsreader" role="status">
            Updated after replacing a document: readiness score changed from{" "}
            <strong>{previousScore}/100</strong> to <strong>{auditResult.readiness_score}/100</strong>.
          </div>
        )}

        {duplicates && duplicates.duplicate_count > 0 && (
          <div className="callout-newsreader" role="status" style={{ borderLeftColor: "var(--ox-blood, #704C43)" }}>
            <strong>Duplicate Evidence Indicator ({duplicates.duplicate_count}):</strong>{" "}
            {duplicates.matches.filter((m) => m.is_duplicate).map((m) => m.basis).join(" ")}
          </div>
        )}

        {runComparison && (
          <div className="callout-newsreader" role="status" style={{ marginTop: "10px" }}>
            <strong>Re-Audit Comparison:</strong>{" "}
            Score delta <span style={{ fontVariantNumeric: "tabular-nums" }}>{runComparison.score_delta >= 0 ? `+${runComparison.score_delta}` : runComparison.score_delta}</span>{" "}
            · Resolved: {runComparison.resolved_findings.length} · New: {runComparison.new_findings.length} · Persisting: {runComparison.persisting_findings.length}
          </div>
        )}

        <div className="verdict-actions">
          <button type="button" className="btn btn-primary" onClick={() => onExportReport("markdown")}>
            Save summary report
          </button>
          <button type="button" className="btn btn-outline" onClick={onOpenComparison}>
            Compare details across documents
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => onInspectDocument(auditResult.findings[0]?.rule_id || "")}
          >
            Open document viewer
          </button>
          <button type="button" className="btn btn-text" onClick={() => onExportReport("json")}>
            Export JSON
          </button>
          <button type="button" className="btn btn-text" onClick={onStartNewCheck}>
            Check another packet
          </button>
          {!confirmClear ? (
            <button type="button" className="btn btn-danger-quiet" onClick={() => setConfirmClear(true)}>
              Clear this check
            </button>
          ) : (
            <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
              <button type="button" className="btn btn-destructive btn-sm" onClick={() => { setConfirmClear(false); onClearSession(); }}>
                Confirm clear
              </button>
              <button type="button" className="btn btn-text btn-sm" onClick={() => setConfirmClear(false)}>
                Keep
              </button>
            </span>
          )}
        </div>
      </header>

      {/* Group 1: Needs your attention */}
      {grouped.attention.length > 0 && (
        <section className="finding-group" aria-label="Needs your attention">
          <h2 className="finding-group-title">Needs your attention ({grouped.attention.length})</h2>
          {grouped.attention.map(renderFindingArticle)}
        </section>
      )}

      {/* Group 2: Missing information */}
      {grouped.missing.length > 0 && (
        <section className="finding-group" aria-label="Missing information">
          <h2 className="finding-group-title">Missing information ({grouped.missing.length})</h2>
          {grouped.missing.map(renderFindingArticle)}
        </section>
      )}

      {/* Group 3: Possible differences */}
      {grouped.possible.length > 0 && (
        <section className="finding-group" aria-label="Possible differences">
          <h2 className="finding-group-title">Possible differences ({grouped.possible.length})</h2>
          {grouped.possible.map(renderFindingArticle)}
        </section>
      )}

      {/* Group 4: Everything else looks okay */}
      {grouped.okay.length > 0 && (
        <section className="finding-group" aria-label="Everything else looks okay">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
            <h2 className="finding-group-title" style={{ flex: 1 }}>
              Everything else looks okay ({grouped.okay.length})
            </h2>
            <button
              type="button"
              className="btn btn-quiet"
              onClick={() => setShowOkayGroup((s) => !s)}
            >
              {showOkayGroup ? "Hide details" : "Show details"}
            </button>
          </div>
          {showOkayGroup ? (
            grouped.okay.map(renderFindingArticle)
          ) : (
            <p className="support-copy">
              {grouped.okay.length} check{grouped.okay.length === 1 ? "" : "s"} passed without discrepancies. Click “Show details” if you would like to inspect them.
            </p>
          )}
        </section>
      )}
      {/* Evidence Graph & Audit Run History (B6 / B7) */}
      {(evidenceGraph || (auditHistory && auditHistory.length > 0)) && (
        <section className="results-group" style={{ marginTop: "24px", borderTop: "1px solid var(--sand, #C9B99A)", paddingTop: "16px" }}>
          <h2 className="group-heading">Evidence Traceability &amp; Audit History</h2>
          {evidenceGraph && (
            <div style={{ fontSize: "0.875rem", marginBottom: "12px", fontFamily: "var(--font-mono, monospace)" }}>
              Graph Run: {evidenceGraph.run_id} · Nodes: {evidenceGraph.nodes.length} · Edges: {evidenceGraph.edges.length} (
              {Object.entries(evidenceGraph.edge_counts).map(([k, v]) => `${k}:${v}`).join(", ")})
            </div>
          )}
          {auditHistory && auditHistory.length > 0 && (
            <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: "8px" }}>
              {auditHistory.map((run) => (
                <li
                  key={run.run_id}
                  style={{
                    border: "1px solid var(--stone, #A69A84)",
                    borderRadius: "4px",
                    padding: "8px 12px",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    fontSize: "0.875rem"
                  }}
                >
                  <span>
                    <strong style={{ fontFamily: "var(--font-mono, monospace)" }}>{run.run_id}</strong>{" "}
                    [{run.status}] · {run.overall_status} ({run.readiness_score}/100)
                    {run.replacement_event ? ` · Replaced ${run.replacement_event.slot}` : ""}
                  </span>
                  <span style={{ fontFamily: "var(--font-mono, monospace)", opacity: 0.75 }}>{run.as_of}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
};
