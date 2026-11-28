import React, { useMemo, useState } from "react";
import type {
  NormalizedEvidenceItem,
  RedactedAuditResult
} from "../../shared/types.ts";
import { IconCompare, IconEye, IconAlertTriangle, IconCheckCircle, IconInfo } from "./Icons.tsx";

export type ComparisonStatus =
  | "Exact match"
  | "Possible match"
  | "Discrepancy"
  | "Unable to compare"
  | "Needs human review";

export interface ComparisonRow {
  id: string;
  fieldLabel: string;
  docA: string;
  valueA: string;
  pageA: number | null;
  evidenceA?: NormalizedEvidenceItem;
  docB: string;
  valueB: string;
  pageB: number | null;
  evidenceB?: NormalizedEvidenceItem;
  status: ComparisonStatus;
  explanation: string;
  ruleId: string;
}

export interface CrossDocComparisonProps {
  auditResult: RedactedAuditResult | null;
  evidenceItems: NormalizedEvidenceItem[];
  onInspectEvidence: (evidence: NormalizedEvidenceItem) => void;
  onSelectRule: (ruleId: string) => void;
}

function deriveComparisonStatus(findingStatus: string, matchGrade?: string): ComparisonStatus {
  const s = findingStatus.toUpperCase();
  const g = (matchGrade || "").toUpperCase();
  if (s === "PASS") {
    return g.includes("FUZZY") || g.includes("SOFT") ? "Possible match" : "Exact match";
  }
  if (s === "FAIL") return "Discrepancy";
  if (s === "REVIEW" || s === "MANUAL_REVIEW") return "Needs human review";
  if (s === "WARN") return "Possible match";
  return "Unable to compare";
}

export const CrossDocComparison: React.FC<CrossDocComparisonProps> = ({
  auditResult,
  evidenceItems,
  onInspectEvidence,
  onSelectRule
}) => {
  const [statusFilter, setStatusFilter] = useState<string>("ALL");

  const rows = useMemo<ComparisonRow[]>(() => {
    if (!auditResult || !Array.isArray(auditResult.findings)) return [];

    return auditResult.findings
      .filter((f) => (f.documents_involved?.length || 0) >= 2 || (f.evidence?.length || 0) >= 2 || f.field.includes("CONSISTENCY") || f.field.includes("NAME") || f.field.includes("DOB") || f.field.includes("INCOME"))
      .map((f, idx) => {
        const ruleEv = evidenceItems.filter((ev) => ev.ruleId === f.rule_id);
        const evA = ruleEv[0];
        const evB = ruleEv[1];
        const docA = evA?.fileName || f.documents_involved?.[0] || "Primary Record";
        const docB = evB?.fileName || f.documents_involved?.[1] || "Secondary Record";

        return {
          id: `cmp-${f.rule_id}-${idx}`,
          fieldLabel: f.rule_name || f.field,
          docA,
          valueA: evA?.rawSnippet || "See source record",
          pageA: evA?.pageNumber ?? null,
          evidenceA: evA,
          docB,
          valueB: evB?.rawSnippet || (f.documents_involved?.length && f.documents_involved.length > 1 ? "See compared record" : "Not extracted"),
          pageB: evB?.pageNumber ?? null,
          evidenceB: evB,
          status: deriveComparisonStatus(f.status, f.match_grade),
          explanation: f.message || "Deterministic cross-document rule evaluation.",
          ruleId: f.rule_id
        };
      });
  }, [auditResult, evidenceItems]);

  const filteredRows = useMemo(() => {
    if (statusFilter === "ALL") return rows;
    return rows.filter((r) => r.status === statusFilter);
  }, [rows, statusFilter]);

  return (
    <section className="archive-panel" aria-label="Cross-Document Comparison">
      <div className="archive-panel-header">
        <div>
          <span className="archive-kicker">Cross-Document Verification</span>
          <h2 className="archive-page-title">Cross-Document Comparison</h2>
          <p className="archive-subtitle">
            Side-by-side trace of extracted values compared across applicant records. OCR similarity does not establish legal identity; discrepancies always require human review.
          </p>
        </div>
      </div>

      {!auditResult ? (
        <div className="archive-empty-card">
          <IconCompare size={28} className="text-muted" />
          <h3>Comparison Unavailable Before Verification</h3>
          <p>Run the verification audit on your staged documents to inspect cross-document comparisons with source page links.</p>
        </div>
      ) : (
        <>
          <div className="archive-filter-bar">
            <div className="scrollable-filter-strip" role="tablist" aria-label="Filter comparisons">
              {["ALL", "Exact match", "Possible match", "Discrepancy", "Needs human review", "Unable to compare"].map((st) => (
                <button
                  key={st}
                  type="button"
                  role="tab"
                  aria-selected={statusFilter === st}
                  className={`filter-rect ${statusFilter === st ? "active" : ""}`}
                  onClick={() => setStatusFilter(st)}
                >
                  {st === "ALL" ? `All Comparisons (${rows.length})` : st}
                </button>
              ))}
            </div>
          </div>

          <div className="comparison-grid">
            {filteredRows.map((row) => (
              <article key={row.id} className="comparison-card">
                <div className="comparison-card-header">
                  <div>
                    <span className="mono-id">{row.ruleId}</span>
                    <h3 className="comparison-field-title">{row.fieldLabel}</h3>
                  </div>
                  <span
                    className={`status-tag-rect ${
                      row.status === "Exact match"
                        ? "pass"
                        : row.status === "Discrepancy"
                        ? "fail"
                        : row.status === "Needs human review" || row.status === "Possible match"
                        ? "warn"
                        : "neutral"
                    }`}
                  >
                    {row.status === "Exact match" ? <IconCheckCircle size={12} /> : row.status === "Discrepancy" ? <IconAlertTriangle size={12} /> : <IconInfo size={12} />}
                    {row.status}
                  </span>
                </div>

                <div className="comparison-sides">
                  <div className="comparison-side">
                    <div className="side-label">Document A &middot; {row.docA}</div>
                    <div className="side-value">
                      {row.valueA.includes("[REDACTED") ? (
                        <span className="redacted-privacy-pill">Confidential identity token (masked for privacy)</span>
                      ) : (
                        row.valueA
                      )}
                    </div>
                    <div className="side-footer">
                      <span>{row.pageA !== null ? `Page ${row.pageA}` : "Page unavailable"}</span>
                      {row.evidenceA && row.evidenceA.hasProvenance && row.pageA !== null && (
                        <button
                          type="button"
                          className="btn btn-outline btn-xs"
                          onClick={() => onInspectEvidence(row.evidenceA!)}
                        >
                          <IconEye size={12} /> View Source
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="comparison-side">
                    <div className="side-label">Document B &middot; {row.docB}</div>
                    <div className="side-value">
                      {row.valueB.includes("[REDACTED") ? (
                        <span className="redacted-privacy-pill">Confidential identity token (masked for privacy)</span>
                      ) : (
                        row.valueB
                      )}
                    </div>
                    <div className="side-footer">
                      <span>{row.pageB !== null ? `Page ${row.pageB}` : "Page unavailable"}</span>
                      {row.evidenceB && row.evidenceB.hasProvenance && row.pageB !== null && (
                        <button
                          type="button"
                          className="btn btn-outline btn-xs"
                          onClick={() => onInspectEvidence(row.evidenceB!)}
                        >
                          <IconEye size={12} /> View Source
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                <div className="comparison-explanation">
                  <span>{row.explanation}</span>
                  <button
                    type="button"
                    className="btn btn-outline btn-xs"
                    onClick={() => onSelectRule(row.ruleId)}
                  >
                    Inspect Finding
                  </button>
                </div>
              </article>
            ))}
          </div>
        </>
      )}
    </section>
  );
};
