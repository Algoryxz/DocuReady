import React, { useState } from "react";
import type { DocumentDescriptor } from "../../shared/types.ts";
import {
  type DocumentSlotRequirement,
  type SchemeDefinition
} from "../utils/schemeRequirements.ts";
import type { PreflightReport } from "../utils/preflightValidator.ts";
import {
  IconCheckCircle,
  IconAlertTriangle,
  IconUpload,
  IconDocument,
  IconShield,
  IconInfo,
  IconArrowRight,
  IconRefresh
} from "./Icons.tsx";

export interface DocumentIntakeProps {
  scheme: SchemeDefinition;
  documents: DocumentDescriptor[];
  preflight: PreflightReport;
  onAddDocuments: () => void;
  onLoadSyntheticPacket?: (packetName: string) => void;
  onRunAudit?: () => void;
  isAuditing?: boolean;
}

export const DocumentIntake: React.FC<DocumentIntakeProps> = ({
  scheme,
  documents,
  preflight,
  onAddDocuments,
  onLoadSyntheticPacket,
  onRunAudit,
  isAuditing = false
}) => {
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (!isAuditing) setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    if (isAuditing) return;

    // Check for dropped files with electron file paths
    const files = Array.from(e.dataTransfer.files);
    const paths = files
      .map((f: any) => f.path)
      .filter((p): p is string => typeof p === "string" && p.length > 0);

    if (paths.length > 0 && window.docureadyDesktop) {
      window.docureadyDesktop.selectDocuments(paths).then((loaded) => {
        if (loaded.length > 0) {
          onAddDocuments();
        }
      });
    } else {
      onAddDocuments();
    }
  };

  return (
    <div className="document-intake-hero" role="region" aria-label="Application Intake & Checklist">
      {/* Product Mission & Value Proposition Header */}
      <div className="intake-header">
        <div className="intake-header-main">
          <div className="intake-badge">
            <IconShield size={13} className="intake-badge-icon" />
            <span>Document Intake & Preflight</span>
          </div>
          <h2 className="intake-title">{scheme.name}</h2>
          <p className="intake-desc">
            Check your documents before submission. DocuReady helps you identify missing files, inspect extracted evidence, and resolve discrepancies before official submission.
          </p>
        </div>
        <div className="intake-authority">
          <span className="authority-label">ISSUING / VERIFYING DEPARTMENT</span>
          <span className="authority-name">{scheme.authority}</span>
        </div>
      </div>

      {/* Interactive Dropzone & Quick Action Bar */}
      <div
        className={`intake-action-card ${isDragging ? "dragging" : ""}`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <div className="intake-drop-prompt">
          <div className="drop-icon-circle">
            <IconUpload size={22} className="text-teal" />
          </div>
          <div className="drop-text-col">
            <span className="drop-main-text">
              {documents.length === 0
                ? "Drag & drop applicant documents here, or select files to begin"
                : `${documents.length} document(s) staged in local workspace`}
            </span>
            <span className="drop-sub-text">
              Accepts PDF, PNG, JPG (up to 25 MB each) &bull; Processed locally on your device &bull; Zero network transmission
            </span>
          </div>
        </div>

        <div className="intake-buttons-row">
          <button
            type="button"
            className="btn btn-primary"
            onClick={onAddDocuments}
            disabled={isAuditing}
          >
            <IconUpload size={14} />
            {documents.length === 0 ? "Browse Files" : "Add More Files"}
          </button>

          {onLoadSyntheticPacket && (
            <>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => onLoadSyntheticPacket("pkt_01_clean")}
                disabled={isAuditing}
                title="Load 6 clean sample documents to test a complete, passing scholarship packet"
              >
                Sample: Clean Packet (pkt_01)
              </button>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => onLoadSyntheticPacket("pkt_02_name_conflict")}
                disabled={isAuditing}
                title="Load sample documents containing a name discrepancy to test conflict detection"
              >
                Sample: Conflict Packet (pkt_02)
              </button>
            </>
          )}
        </div>
      </div>

      {/* Preflight Verification Status Card (Stage 03) */}
      <div className="preflight-status-card">
        <div className="preflight-status-header">
          <div className="preflight-title-group">
            <IconInfo size={16} className="text-teal" />
            <h3 className="preflight-heading">Preflight Intake Check</h3>
            <span className="preflight-subtext">
              Automatic validation of file integrity, format signatures, and required scheme documents.
            </span>
          </div>

          <div className="preflight-action-group">
            {preflight.isReadyForAudit && onRunAudit && (
              <button
                type="button"
                className="btn btn-accent btn-sm"
                onClick={onRunAudit}
                disabled={isAuditing}
              >
                <IconRefresh size={13} />
                <span>Start Verification Audit</span>
                <IconArrowRight size={13} />
              </button>
            )}
          </div>
        </div>

        <div className="preflight-checks-grid">
          <div className="preflight-check-pill">
            <IconCheckCircle size={14} className="text-emerald" />
            <span>Format & Magic Bytes: PDF / Image headers validated</span>
          </div>
          <div className="preflight-check-pill">
            <IconCheckCircle size={14} className="text-emerald" />
            <span>File Size Constraints: Within safe memory threshold (&lt;25 MB)</span>
          </div>
          <div className="preflight-check-pill">
            {preflight.issues.some((i) => i.id === "duplicate_files") ? (
              <IconAlertTriangle size={14} className="text-amber" />
            ) : (
              <IconCheckCircle size={14} className="text-emerald" />
            )}
            <span>Duplicate Detection: {preflight.issues.some((i) => i.id === "duplicate_files") ? "Duplicate file detected" : "Unique file signatures confirmed"}</span>
          </div>
          <div className="preflight-check-pill">
            {preflight.missingMandatorySlots.length === 0 && documents.length > 0 ? (
              <IconCheckCircle size={14} className="text-emerald" />
            ) : (
              <IconAlertTriangle size={14} className="text-amber" />
            )}
            <span>
              Mandatory Slots: {preflight.missingMandatorySlots.length === 0 && documents.length > 0
                ? "All mandatory documents present"
                : `${preflight.missingMandatorySlots.length} required document(s) missing`}
            </span>
          </div>
        </div>

        {preflight.issues.length > 0 && (
          <div className="preflight-issues-list">
            {preflight.issues.map((issue) => (
              <div key={issue.id} className={`preflight-issue-item ${issue.type}`}>
                <span className="issue-bullet">•</span>
                <span className="issue-text">
                  <strong>{issue.title}:</strong> {issue.message}{" "}
                  {issue.remediation && <em className="issue-remed">({issue.remediation})</em>}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Required Document Checklist Grid */}
      <div className="slot-checklist-container">
        <div className="slot-checklist-header">
          <div>
            <h3 className="checklist-heading">Required Scheme Documents</h3>
            <span className="checklist-subtext">
              {preflight.matchedSlots.length} of {scheme.slots.length} document slots staged in current session
            </span>
          </div>
          <div className="checklist-progress-pill">
            <span
              className={`pill-indicator ${
                preflight.missingMandatorySlots.length === 0 && documents.length > 0
                  ? "complete"
                  : "incomplete"
              }`}
            >
              {preflight.missingMandatorySlots.length === 0 && documents.length > 0
                ? "All Required Documents Staged"
                : `${preflight.missingMandatorySlots.length} Required Document(s) Needed`}
            </span>
          </div>
        </div>

        <div className="slot-grid">
          {scheme.slots.map((slotReq) => {
            const matched = preflight.matchedSlots.find(
              (m) => m.slot.slot === slotReq.slot
            );
            const isFulfilled = Boolean(matched);

            return (
              <div
                key={slotReq.slot}
                className={`slot-card ${isFulfilled ? "slot-fulfilled" : "slot-pending"}`}
              >
                <div className="slot-card-top">
                  <div className="slot-status-icon-group">
                    {isFulfilled ? (
                      <span className="slot-icon-badge fulfilled">
                        <IconCheckCircle size={14} />
                      </span>
                    ) : (
                      <span className="slot-icon-badge pending">
                        <IconAlertTriangle size={14} />
                      </span>
                    )}
                    <span className="slot-tag">
                      {slotReq.mandatory ? "Mandatory" : "Optional"}
                    </span>
                  </div>
                </div>

                <h4 className="slot-label">{slotReq.label}</h4>
                <p className="slot-desc">{slotReq.description}</p>

                <div className="slot-matched-info">
                  {matched ? (
                    <div className="matched-doc-badge" title={matched.document.name}>
                      <IconDocument size={13} className="text-teal" />
                      <span className="matched-filename">{matched.document.name}</span>
                      <span className="matched-filesize">
                        ({(matched.document.size / 1024).toFixed(1)} KB)
                      </span>
                    </div>
                  ) : (
                    <span className="slot-unfulfilled-msg">
                      {slotReq.mandatory ? "Not uploaded yet" : "Optional · Not uploaded"}
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
