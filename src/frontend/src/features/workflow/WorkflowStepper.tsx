import { useT } from "../../i18n";
import type { MessageKey } from "../../i18n";
import type { AnalysisSelection, ScreeningStateName } from "../screening/screeningState";

/** Right-panel tab ids the stepper can switch to. */
export type WorkflowTabId = "processing" | "analysis" | "screening";

export type WorkflowStatus = "done" | "running" | "todo";

export interface WorkflowStep {
  id: "tissue" | "patches" | "features" | "prediction" | "review";
  tab: WorkflowTabId;
  name: string;
  status: WorkflowStatus;
}

const STATUS_KEY: Record<WorkflowStatus, MessageKey> = {
  done: "workflow.status.done",
  running: "workflow.status.running",
  todo: "workflow.status.todo",
};

/**
 * Workflow stepper at the top of the right panel (20E-01 U3): Tissue → Patches → Features →
 * Prediction → Review (Screening/assistant). Every state is derived from already-fetched data —
 * the lifted AnalysisPanel selection, the tissue mask the viewer already holds, and the screening
 * view — so there is no new polling loop. Clicking a step switches to the relevant tab.
 * Accessible as a list with `aria-current="step"` on the current step; the state is text, never
 * colour alone. Text nodes only.
 */
export function WorkflowStepper({
  selection,
  tissueDone,
  reviewState,
  onGo,
}: {
  selection: AnalysisSelection;
  /** True when a tissue mask exists for this slide, or patches were extracted from one. */
  tissueDone: boolean;
  /** The screening view state of the lifted selection. */
  reviewState: ScreeningStateName;
  onGo: (tab: WorkflowTabId) => void;
}) {
  const t = useT();
  const status = selection.status;
  const hasReadyExtraction = (status?.patch_extractions ?? []).some((e) => e.status === "ready");
  const hasFeatureJob = (status?.active_jobs ?? []).some((j) => j.job_type === "feature_extraction");

  const steps: WorkflowStep[] = [
    {
      id: "tissue",
      tab: "processing",
      name: t("workflow.step.tissue"),
      status: tissueDone ? "done" : "todo",
    },
    {
      id: "patches",
      tab: "processing",
      name: t("workflow.step.patches"),
      status: hasReadyExtraction ? "done" : "todo",
    },
    {
      id: "features",
      tab: "analysis",
      name: t("workflow.step.features"),
      status: selection.featureCacheReady ? "done" : hasFeatureJob ? "running" : "todo",
    },
    {
      id: "prediction",
      tab: "analysis",
      name: t("workflow.step.prediction"),
      status: selection.result ? "done" : selection.activeInferenceJob ? "running" : "todo",
    },
    {
      id: "review",
      tab: "screening",
      name: t("workflow.step.review"),
      status:
        reviewState === "ready" ? "done" : reviewState === "inference_running" || reviewState === "loading"
          ? "running"
          : "todo",
    },
  ];
  const current = steps.find((step) => step.status !== "done") ?? steps[steps.length - 1];

  return (
    <nav aria-label={t("workflow.aria")} data-testid="workflow-stepper">
      <ol className="workflow-steps">
        {steps.map((step) => (
          <li
            key={step.id}
            data-testid={`workflow-step-${step.id}`}
            data-status={step.status}
            aria-current={step.id === current.id ? "step" : undefined}
            className="workflow-step"
          >
            <button
              type="button"
              className="workflow-step__button"
              onClick={() => onGo(step.tab)}
              aria-label={t("workflow.goto", { step: step.name })}
            >
              <span className="workflow-step__name">{step.name}</span>
              <span className={`workflow-step__badge workflow-step__badge--${step.status}`}>
                {t(STATUS_KEY[step.status])}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}
