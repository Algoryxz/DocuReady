import React from "react";
import {
  IconCheckCircle,
  IconArrowRight,
  IconAlertTriangle,
  IconInfo
} from "./Icons.tsx";

export type WorkflowStageId = 1 | 2 | 3 | 4 | 5 | 6 | 7;
export type WorkflowStageState =
  | "not_started"
  | "active"
  | "completed"
  | "blocked"
  | "attention"
  | "skipped";

export interface WorkflowStageDef {
  id: WorkflowStageId;
  num: string;
  name: string;
  description: string;
}

export const WORKFLOW_STAGES: WorkflowStageDef[] = [
  { id: 1, num: "01", name: "Select Scheme", description: "Choose program rules" },
  { id: 2, num: "02", name: "Add Documents", description: "Attach your files" },
  { id: 3, num: "03", name: "Preflight Check", description: "Verify required files" },
  { id: 4, num: "04", name: "Extract & Verify", description: "Read & check details" },
  { id: 5, num: "05", name: "Review Evidence", description: "Inspect findings" },
  { id: 6, num: "06", name: "Resolve Issues", description: "Replace & re-check" },
  { id: 7, num: "07", name: "Export Report", description: "Save summary" }
];

export interface WorkflowStepperProps {
  currentStage: WorkflowStageId;
  documentsCount: number;
  isPreflightReady: boolean;
  auditStatus: string;
  hasIssues: boolean;
  hasReplacedDocs: boolean;
  hasExported: boolean;
  blockedReason?: string;
  onSelectStage: (stage: WorkflowStageId) => void;
}

export const WorkflowStepper: React.FC<WorkflowStepperProps> = ({
  currentStage,
  documentsCount,
  isPreflightReady,
  auditStatus,
  hasIssues,
  hasReplacedDocs,
  hasExported,
  blockedReason,
  onSelectStage
}) => {
  const [compactExpanded, setCompactExpanded] = React.useState(false);
  const isCompletedAudit = auditStatus === "completed";
  const activeStageDef = WORKFLOW_STAGES.find((s) => s.id === currentStage) || WORKFLOW_STAGES[0];

  const getStageStatus = (stageId: WorkflowStageId): WorkflowStageState => {
    if (stageId === 1) {
      return currentStage > 1 || documentsCount > 0 ? "completed" : "active";
    }
    if (stageId === 2) {
      if (documentsCount > 0) return currentStage === 2 ? "active" : "completed";
      return currentStage === 2 ? "active" : "not_started";
    }
    if (stageId === 3) {
      if (documentsCount === 0) return "not_started";
      if (!isPreflightReady) return "blocked";
      if (isCompletedAudit || auditStatus === "running" || currentStage > 3) return "completed";
      return "active";
    }
    if (stageId === 4) {
      if (auditStatus === "running") return "active";
      if (isCompletedAudit) return "completed";
      if (documentsCount > 0 && !isPreflightReady) return "blocked";
      return "not_started";
    }
    if (stageId === 5) {
      if (!isCompletedAudit) return "not_started";
      if (currentStage === 5) return hasIssues ? "attention" : "active";
      return hasIssues ? "attention" : "completed";
    }
    if (stageId === 6) {
      if (!isCompletedAudit) return "not_started";
      if (!hasIssues && !hasReplacedDocs) return "skipped";
      if (hasReplacedDocs) return "completed";
      return currentStage === 6 ? "active" : "attention";
    }
    if (stageId === 7) {
      if (hasExported) return "completed";
      if (currentStage === 7 && isCompletedAudit) return "active";
      return "not_started";
    }
    return "not_started";
  };

  return (
    <nav className="workflow-stepper-bar" role="navigation" aria-label="Verification Workflow Stages">
      <div className="stepper-compact-bar">
        <div className="stepper-compact-summary">
          <span className="stepper-compact-badge">
            Step {activeStageDef.num} / 07
          </span>
          <strong>{activeStageDef.name}</strong>
          <span className="support-copy">{activeStageDef.description}</span>
        </div>
        <button
          type="button"
          className="btn btn-outline btn-xs"
          aria-expanded={compactExpanded}
          onClick={() => setCompactExpanded((v) => !v)}
        >
          {compactExpanded ? "Hide steps" : "All 7 steps"}
        </button>
      </div>
      <div className={`stepper-track ${compactExpanded ? "expanded-mobile" : ""}`}>
        {WORKFLOW_STAGES.map((stage, idx) => {
          const status = getStageStatus(stage.id);
          const isCurrent = currentStage === stage.id;
          const isClickable =
            stage.id <= 3 ||
            (stage.id >= 4 && (isCompletedAudit || auditStatus === "running"));

          const titleText =
            status === "blocked" && blockedReason
              ? `${stage.num} ${stage.name} (Blocked): ${blockedReason}`
              : `${stage.num} ${stage.name}: ${stage.description}`;

          return (
            <React.Fragment key={stage.id}>
              <button
                type="button"
                className={`stepper-node state-${status} ${isCurrent ? "current" : ""}`}
                onClick={() => isClickable && onSelectStage(stage.id)}
                disabled={!isClickable}
                title={titleText}
                aria-current={isCurrent ? "step" : undefined}
              >
                <div className="node-num-badge">
                  {status === "completed" ? (
                    <IconCheckCircle size={12} />
                  ) : status === "blocked" || status === "attention" ? (
                    <IconAlertTriangle size={12} />
                  ) : status === "skipped" ? (
                    <IconInfo size={12} />
                  ) : (
                    <span>{stage.num}</span>
                  )}
                </div>
                <div className="node-text">
                  <span className="node-title">{stage.name}</span>
                  <span className="node-desc">
                    {status === "blocked"
                      ? "Blocked"
                      : status === "attention"
                      ? "Needs attention"
                      : status === "skipped"
                      ? "Skipped (clean)"
                      : stage.description}
                  </span>
                </div>
              </button>

              {idx < WORKFLOW_STAGES.length - 1 && (
                <div
                  className={`stepper-connector ${
                    getStageStatus(WORKFLOW_STAGES[idx + 1].id) !== "not_started" ? "filled" : ""
                  }`}
                  aria-hidden="true"
                >
                  <IconArrowRight size={12} />
                </div>
              )}
            </React.Fragment>
          );
        })}
      </div>
    </nav>
  );
};
