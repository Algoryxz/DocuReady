import React, { useState } from "react";
import type {
  DocumentDescriptor,
  NormalizedEvidenceItem,
  RedactedFinding
} from "../../shared/types.ts";
import { EvidenceViewer } from "./EvidenceViewer.tsx";
import { toPlainFinding } from "../utils/plainLanguage.ts";

export interface DocumentReviewViewProps {
  documents: DocumentDescriptor[];
  activeDocument: DocumentDescriptor | null;
  activeDocumentBytes: Uint8Array | null;
  evidenceItems: NormalizedEvidenceItem[];
  findings: RedactedFinding[];
  selectedRuleId: string | null;
  selectedEvidenceId: string | null;
  targetPage: number;
  onSelectDocument: (doc: DocumentDescriptor) => void;
  onSelectEvidence: (ev: NormalizedEvidenceItem) => void;
  onSelectFinding: (ruleId: string) => void;
  onReplaceDocument: (doc: DocumentDescriptor) => void;
  onBackToResults: () => void;
}

export const DocumentReviewView: React.FC<DocumentReviewViewProps> = ({
  documents,
  activeDocument,
  activeDocumentBytes,
  evidenceItems,
  findings,
  selectedRuleId,
  selectedEvidenceId,
  targetPage,
  onSelectDocument,
  onSelectEvidence,
  onSelectFinding,
  onReplaceDocument,
  onBackToResults
}) => {
  const [drawerOpen, setDrawerOpen] = useState(true);

  const selectedIndex = findings.findIndex((f) => f.rule_id === selectedRuleId);
  const currentFinding =
    selectedIndex >= 0 ? findings[selectedIndex] : findings[0] || null;
  const plain = currentFinding ? toPlainFinding(currentFinding, evidenceItems) : null;

  const goPrevFinding = () => {
    if (findings.length === 0) return;
    const prevIdx = selectedIndex > 0 ? selectedIndex - 1 : findings.length - 1;
    onSelectFinding(findings[prevIdx].rule_id);
  };

  const goNextFinding = () => {
    if (findings.length === 0) return;
    const nextIdx = selectedIndex >= 0 && selectedIndex < findings.length - 1 ? selectedIndex + 1 : 0;
    onSelectFinding(findings[nextIdx].rule_id);
  };

  return (
    <div className="doc-review-shell">
      <div className="doc-review-bar">
        <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onBackToResults}>
            ← Back to results
          </button>

          <select
            className="archive-select-compact"
            value={activeDocument?.id || ""}
            onChange={(e) => {
              const found = documents.find((d) => d.id === e.target.value);
              if (found) onSelectDocument(found);
            }}
            aria-label="Choose document to view"
          >
            {documents.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          {findings.length > 0 && (
            <>
              <button type="button" className="btn btn-quiet btn-sm" onClick={goPrevFinding}>
                ← Previous finding
              </button>
              <span className="support-copy">
                {selectedIndex >= 0 ? selectedIndex + 1 : 1} of {findings.length}
              </span>
              <button type="button" className="btn btn-quiet btn-sm" onClick={goNextFinding}>
                Next finding →
              </button>
            </>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setDrawerOpen((o) => !o)}
          >
            {drawerOpen ? "Hide explanation" : "Show explanation"}
          </button>
        </div>
      </div>

      <div className="doc-review-body">
        <div className="doc-review-canvas-area">
          <EvidenceViewer
            document={activeDocument}
            documentBytes={activeDocumentBytes}
            evidenceItems={evidenceItems}
            selectedEvidenceId={selectedEvidenceId}
            onSelectEvidence={onSelectEvidence}
            onSelectFinding={onSelectFinding}
            targetPage={targetPage}
          />
        </div>

        {drawerOpen && plain && currentFinding && (
          <aside className="doc-review-drawer" aria-label="Selected finding explanation">
            <span className="classification-label">{plain.classification}</span>
            <h2 className="h2-editorial" style={{ fontSize: "1.4rem", margin: 0 }}>
              {plain.title}
            </h2>

            <div>
              <div className="finding-block-label">What we noticed</div>
              <p className="body-copy" style={{ margin: 0 }}>{plain.whatWeNoticed}</p>
            </div>

            <div>
              <div className="finding-block-label">Where we found it</div>
              <p className="support-copy" style={{ margin: 0 }}>{plain.whereFound}</p>
            </div>

            <div>
              <div className="finding-block-label">Why this matters</div>
              <p className="support-copy" style={{ margin: 0 }}>{plain.whyItMatters}</p>
            </div>

            {plain.whatYouCanDo.length > 0 && (
              <div>
                <div className="finding-block-label">What you can do</div>
                <ul style={{ margin: "4px 0 0", paddingLeft: "18px" }} className="support-copy">
                  {plain.whatYouCanDo.map((s, idx) => (
                    <li key={idx}>{s}</li>
                  ))}
                </ul>
              </div>
            )}

            {activeDocument && (
              <div style={{ marginTop: "auto", paddingTop: "16px", borderTop: "1px solid var(--rule-subtle)" }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  style={{ width: "100%" }}
                  onClick={() => onReplaceDocument(activeDocument)}
                >
                  Replace {activeDocument.name}
                </button>
              </div>
            )}
          </aside>
        )}
      </div>
    </div>
  );
};
