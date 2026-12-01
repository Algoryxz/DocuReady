import React from "react";
import type {
  ApplicantSessionState,
  DocumentDescriptor,
  DocumentVersionRecord
} from "../../shared/types.ts";

export interface DocumentReplacementPanelProps {
  session: ApplicantSessionState | null;
  selectedTargetDocId: string;
  onSelectTargetDocId: (docId: string) => void;
  candidateFile: DocumentDescriptor | null;
  onChooseReplacementFile: () => void;
  reaudit: boolean;
  onToggleReaudit: (reaudit: boolean) => void;
  onConfirmReplacement: () => void;
  isReplacing: boolean;
  isAuditing: boolean;
  replacementStatus: "idle" | "running" | "succeeded" | "failed";
  statusMessage?: string | null;
}

export const DocumentReplacementPanel: React.FC<DocumentReplacementPanelProps> = ({
  session,
  selectedTargetDocId,
  onSelectTargetDocId,
  candidateFile,
  onChooseReplacementFile,
  reaudit,
  onToggleReaudit,
  onConfirmReplacement,
  isReplacing,
  isAuditing,
  replacementStatus,
  statusMessage
}) => {
  const allDocs: DocumentVersionRecord[] = session?.documents || [];
  const activeDocs = allDocs.filter((d) => d.state === "ACTIVE");
  const supersededDocs = allDocs.filter((d) => d.state === "SUPERSEDED");
  const history = session?.replacement_history || [];
  const selectedTarget = activeDocs.find((d) => d.doc_id === selectedTargetDocId) || null;
  const busy = isReplacing || isAuditing;
  const canConfirm = Boolean(
    session &&
      selectedTarget &&
      selectedTarget.state === "ACTIVE" &&
      candidateFile &&
      !busy
  );

  return (
    <section
      className="replacement-panel"
      aria-label="Document Replacement and Version History"
    >
      <div className="replacement-panel-header">
        <div>
          <h4 className="replacement-title">Document Replacement &amp; Re-audit</h4>
          <p className="replacement-subtitle">
            Replace an active document version cleanly. Replacement checks local clerical readiness only and does not establish authenticity, eligibility, legal correctness, or government approval.
          </p>
        </div>
        {session?.audit_stale && (
          <span className="badge badge-stale" role="status">
            STALE AUDIT — RE-AUDIT REQUIRED
          </span>
        )}
      </div>

      {!session ? (
        <div className="replacement-empty" role="status">
          No active application session (expired or uninitialized). Refresh or start an application to replace documents.
        </div>
      ) : (
        <>
          {session.audit_stale && (
            <div className="alert alert-warn replacement-stale-banner" role="status">
              <strong>Stale Results Cleared:</strong> Documents changed since the last audit. Run or complete re-audit before relying on results.
            </div>
          )}

          {replacementStatus === "running" && (
            <div className="replacement-status-banner status-running" role="status" aria-live="polite">
              Replacing document{reaudit ? " and running re-audit..." : "..."}
            </div>
          )}
          {replacementStatus === "succeeded" && statusMessage && (
            <div className="replacement-status-banner status-succeeded" role="status" aria-live="polite">
              {statusMessage}
            </div>
          )}
          {replacementStatus === "failed" && statusMessage && (
            <div className="replacement-status-banner status-failed" role="alert">
              {statusMessage}
            </div>
          )}

          <div className="replacement-controls-grid">
            <div className="replacement-field">
              <label htmlFor="replace-target-select" className="section-title">
                1. ACTIVE DOCUMENT TO REPLACE
              </label>
              <select
                id="replace-target-select"
                className="scheme-dropdown"
                value={selectedTarget?.doc_id || ""}
                onChange={(e) => onSelectTargetDocId(e.target.value)}
                disabled={busy || activeDocs.length === 0}
              >
                {activeDocs.length === 0 ? (
                  <option value="">No active documents staged</option>
                ) : (
                  activeDocs.map((doc) => {
                    const slotLabel = doc.assigned_slot_id || doc.slot_id || "Unassigned";
                    return (
                      <option key={doc.doc_id} value={doc.doc_id}>
                        {doc.file_name} (v{doc.version} · ACTIVE · Slot: {slotLabel})
                      </option>
                    );
                  })
                )}
              </select>
            </div>

            <div className="replacement-field">
              <span className="section-title">2. REPLACEMENT FILE</span>
              <div className="replacement-file-row">
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={onChooseReplacementFile}
                  disabled={busy || activeDocs.length === 0}
                >
                  Choose Replacement File...
                </button>
                <span className="replacement-candidate-name" title={candidateFile?.name || ""}>
                  {candidateFile ? `${candidateFile.name} (${candidateFile.fileType.toUpperCase()})` : "No file selected"}
                </span>
              </div>
            </div>

            <div className="replacement-field replacement-confirm-col">
              <label className="replacement-checkbox-label">
                <input
                  type="checkbox"
                  checked={reaudit}
                  onChange={(e) => onToggleReaudit(e.target.checked)}
                  disabled={busy}
                />
                <span>Re-audit immediately after replacement</span>
              </label>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={onConfirmReplacement}
                disabled={!canConfirm}
              >
                {isReplacing ? "Replacing..." : "Confirm Replacement"}
              </button>
            </div>
          </div>

          {selectedTarget && candidateFile && (
            <div className="replacement-review-box" aria-label="Replacement review summary">
              <strong>Review Selection:</strong> Replacing{" "}
              <code>{selectedTarget.file_name}</code> (v{selectedTarget.version}, {selectedTarget.state}) with{" "}
              <code>{candidateFile.name}</code>
              {selectedTarget.slot_id ? ` for slot ${selectedTarget.slot_id}` : ""}.
            </div>
          )}

          {allDocs.length > 0 && (
            <div className="replacement-versions-section">
              <h5 className="replacement-subhead">
                Document Versions ({activeDocs.length} Active, {supersededDocs.length} Superseded)
              </h5>
              <ul className="replacement-version-list">
                {allDocs.map((doc) => (
                  <li
                    key={doc.doc_id}
                    className={`replacement-version-item state-${doc.state.toLowerCase()}`}
                  >
                    <span className={`badge lifecycle-badge lifecycle-${doc.state.toLowerCase()}`}>
                      {doc.state}
                    </span>
                    <span className="version-badge">v{doc.version}</span>
                    <span className="version-filename">{doc.file_name}</span>
                    {(doc.assigned_slot_id || doc.slot_id) && (
                      <span className="version-slot">
                        Slot: {doc.assigned_slot_id || doc.slot_id}
                      </span>
                    )}
                    {doc.slot_assignment_status === "DISAGREES" && (
                      <span className="badge badge-warn">
                        Slot Disagrees (requested {doc.requested_slot_id})
                      </span>
                    )}
                    {doc.slot_assignment_status === "UNRESOLVED" && (
                      <span className="badge badge-warn">Unresolved Slot</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {history.length > 0 && (
            <div className="replacement-history-section">
              <h5 className="replacement-subhead">Replacement History ({history.length})</h5>
              <ul className="replacement-history-list">
                {history.map((ev) => (
                  <li key={ev.event_id} className="replacement-history-item">
                    <span>
                      <code>{ev.replaced_file_name}</code> → <code>{ev.replacement_file_name}</code>
                    </span>
                    <span className="history-meta">
                      {ev.slot_id ? `Slot: ${ev.slot_id} · ` : ""}
                      {ev.reaudited ? "Re-audited" : "Pending re-audit"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
};
