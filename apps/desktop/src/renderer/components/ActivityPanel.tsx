import React from "react";
import type { AuditProgress, RedactedAuditResult } from "../../shared/types.ts";
import { IconCheckCircle, IconAlertTriangle, IconXCircle, IconInfo, IconActivity } from "./Icons.tsx";

export type TaskStageState = "queued" | "working" | "completed" | "attention" | "failed" | "cancelled";

export interface ActivityTaskItem {
  id: string;
  label: string;
  detail: string;
  state: TaskStageState;
}

export interface ActivityPanelProps {
  documentsCount: number;
  isPreflightReady: boolean;
  auditStatus: string;
  progress: AuditProgress | null;
  auditResult: RedactedAuditResult | null;
  hasExported: boolean;
}

export const ActivityPanel: React.FC<ActivityPanelProps> = ({
  documentsCount,
  isPreflightReady,
  auditStatus,
  progress,
  auditResult,
  hasExported
}) => {
  const stage = progress?.stage || "";

  const getTasks = (): ActivityTaskItem[] => {
    const isRunning = auditStatus === "running";
    const isDone = auditStatus === "completed" && Boolean(auditResult);
    const isFailed = auditStatus === "failed";
    const isCancelled = auditStatus === "cancelled";

    const hasAttention = Boolean(
      auditResult?.findings.some((f) => f.status === "FAIL" || f.status === "MISSING" || f.status === "REVIEW" || f.status === "MANUAL_REVIEW")
    );

    const prepState: TaskStageState =
      documentsCount === 0 ? "queued" : isRunning && stage === "staging" ? "working" : "completed";

    const qualityState: TaskStageState =
      documentsCount === 0
        ? "queued"
        : !isPreflightReady
        ? "attention"
        : isRunning && stage === "intake"
        ? "working"
        : "completed";

    const extractState: TaskStageState =
      isDone
        ? "completed"
        : isFailed
        ? "failed"
        : isCancelled
        ? "cancelled"
        : isRunning && (stage === "extraction" || stage === "intake")
        ? "working"
        : isRunning && (stage === "validation" || stage === "completed")
        ? "completed"
        : "queued";

    const compareState: TaskStageState =
      isDone
        ? hasAttention
          ? "attention"
          : "completed"
        : isFailed
        ? "failed"
        : isCancelled
        ? "cancelled"
        : isRunning && stage === "validation"
        ? "working"
        : isRunning && stage === "completed"
        ? "completed"
        : "queued";

    const reviewState: TaskStageState =
      isDone ? (hasAttention ? "attention" : "completed") : "queued";

    const reportState: TaskStageState =
      hasExported ? "completed" : isDone ? "queued" : "queued";

    return [
      {
        id: "prep",
        label: "Preparing documents",
        detail: documentsCount > 0 ? `${documentsCount} file(s) registered in isolated local workspace.` : "Waiting for applicant files to be added.",
        state: prepState
      },
      {
        id: "quality",
        label: "Checking file quality",
        detail: documentsCount === 0 ? "Pending file intake." : isPreflightReady ? "Format headers, file sizes, and mandatory slots passed preflight." : "Missing required slots or preflight warnings detected.",
        state: qualityState
      },
      {
        id: "extract",
        label: "Extracting information",
        detail: extractState === "working" ? "Reading native PDF text and running local OCR where needed." : extractState === "completed" ? "Document text and provenance coordinates extracted." : "Pending verification run.",
        state: extractState
      },
      {
        id: "compare",
        label: "Comparing document details",
        detail: compareState === "working" ? "Evaluating cross-document consistency and scheme rules." : isDone ? `Evaluated ${auditResult?.findings.length || 0} rule checks across staged records.` : "Pending extraction.",
        state: compareState
      },
      {
        id: "review",
        label: "Reviewing evidence",
        detail: isDone ? (hasAttention ? "Discrepancies or manual review items require clerical attention." : "All evaluated checks passed on supplied evidence.") : "Evidence anchors will appear after verification.",
        state: reviewState
      },
      {
        id: "report",
        label: "Preparing the report",
        detail: hasExported ? "Redacted report exported to disk." : "Ready for JSON or Markdown export once review is complete.",
        state: reportState
      }
    ];
  };

  const tasks = getTasks();

  const renderStateBadge = (state: TaskStageState) => {
    switch (state) {
      case "completed":
        return <span className="activity-state-badge completed"><IconCheckCircle size={12} /> Completed</span>;
      case "working":
        return <span className="activity-state-badge working"><IconActivity size={12} /> Working</span>;
      case "attention":
        return <span className="activity-state-badge attention"><IconAlertTriangle size={12} /> Needs attention</span>;
      case "failed":
        return <span className="activity-state-badge failed"><IconXCircle size={12} /> Failed</span>;
      case "cancelled":
        return <span className="activity-state-badge cancelled"><IconXCircle size={12} /> Cancelled</span>;
      default:
        return <span className="activity-state-badge queued"><IconInfo size={12} /> Queued</span>;
    }
  };

  return (
    <section className="archive-panel" aria-label="Verification Activity and Status">
      <div className="archive-panel-header">
        <div>
          <span className="archive-kicker">Records Room Activity</span>
          <h2 className="archive-page-title">Verification &amp; Processing Status</h2>
          <p className="archive-subtitle">
            Live status of each stage in the local document verification pipeline. States reflect actual engine progress.
          </p>
        </div>
        {progress && auditStatus === "running" && (
          <div className="archive-progress-pill" role="status">
            <span>Stage: {progress.stage}</span>
            <strong>{progress.percent}%</strong>
          </div>
        )}
      </div>

      <div className="activity-timeline">
        {tasks.map((task, idx) => (
          <div key={task.id} className={`activity-row state-${task.state}`}>
            <div className="activity-index">{String(idx + 1).padStart(2, "0")}</div>
            <div className="activity-body">
              <div className="activity-row-top">
                <strong className="activity-title">{task.label}</strong>
                {renderStateBadge(task.state)}
              </div>
              <p className="activity-detail">{task.detail}</p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
};
