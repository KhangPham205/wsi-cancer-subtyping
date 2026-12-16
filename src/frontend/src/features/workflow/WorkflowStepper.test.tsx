import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { WorkflowStepper } from "./WorkflowStepper";
import type { WorkflowTabId } from "./WorkflowStepper";
import type { AnalysisSelection, ScreeningStateName } from "../screening/screeningState";

function selection(overrides: Partial<AnalysisSelection> = {}): AnalysisSelection {
  return {
    slideId: "slide_a",
    status: {
      slide_id: "slide_a",
      patch_extractions: [],
      feature_caches: [],
      encoders: [],
      models: [],
      active_jobs: [],
      recent_jobs: [],
      inference_results: [],
      model_unavailable_message: "Model unavailable — training/checkpoint required.",
    },
    loadError: null,
    extraction: null,
    model: null,
    result: null,
    activeInferenceJob: null,
    featureCacheReady: false,
    ...overrides,
  };
}

function readyExtraction() {
  return {
    extraction_id: "ext_0123456789abcdef",
    status: "ready" as const,
    patch_count: 40,
    extraction_config: {},
    native_level: 0,
    native_level_downsample: 1,
  };
}

describe("WorkflowStepper", () => {
  it("derives done, running and to-do from already-fetched state", () => {
    const props = selection({
      status: {
        ...selection().status!,
        patch_extractions: [readyExtraction()],
        active_jobs: [
          {
            job_id: "job_0000000000000001",
            job_type: "feature_extraction",
            slide_id: "slide_a",
            status: "running",
            progress_done: 5,
            progress_total: 40,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:01Z",
          },
        ],
      },
    });
    render(<WorkflowStepper selection={props} tissueDone={true} reviewState={"loading"} onGo={() => undefined} />);
    const nav = screen.getByTestId("workflow-stepper");
    expect(nav.tagName).toBe("NAV");
    const list = within(nav).getByRole("list");
    expect(list.tagName).toBe("OL");
    const tissue = screen.getByTestId("workflow-step-tissue");
    const patches = screen.getByTestId("workflow-step-patches");
    const features = screen.getByTestId("workflow-step-features");
    const prediction = screen.getByTestId("workflow-step-prediction");
    const review = screen.getByTestId("workflow-step-review");
    expect(tissue).toHaveAttribute("data-status", "done");
    expect(patches).toHaveAttribute("data-status", "done");
    expect(features).toHaveAttribute("data-status", "running");
    expect(prediction).toHaveAttribute("data-status", "todo");
    expect(review).toHaveAttribute("data-status", "running");
    // The current step is the first one not done; the state is text, never colour alone.
    expect(features).toHaveAttribute("aria-current", "step");
    expect(features).toHaveTextContent("running");
    expect(prediction).not.toHaveAttribute("aria-current");
  });

  it("clicking a step requests the relevant tab", () => {
    const onGo = vi.fn();
    render(
      <WorkflowStepper
        selection={selection({ status: { ...selection().status!, patch_extractions: [readyExtraction()] } })}
        tissueDone={false}
        reviewState={"no_inference" as ScreeningStateName}
        onGo={onGo}
      />,
    );
    const calls: WorkflowTabId[] = [];
    onGo.mockImplementation((tab: WorkflowTabId) => calls.push(tab));
    fireEvent.click(within(screen.getByTestId("workflow-step-tissue")).getByRole("button"));
    fireEvent.click(within(screen.getByTestId("workflow-step-features")).getByRole("button"));
    fireEvent.click(within(screen.getByTestId("workflow-step-review")).getByRole("button"));
    expect(calls).toEqual(["processing", "analysis", "screening"]);
  });

  it("marks the review step current when everything is done", () => {
    const base = selection();
    const done = selection({
      status: { ...base.status!, patch_extractions: [readyExtraction()] },
      featureCacheReady: true,
      result: { inference_id: "inf_1" } as unknown as import("../../services/api").InferenceResult,
      activeInferenceJob: null,
    });
    render(<WorkflowStepper selection={done} tissueDone={true} reviewState={"ready"} onGo={() => undefined} />);
    for (const id of ["tissue", "patches", "features", "prediction", "review"]) {
      expect(screen.getByTestId(`workflow-step-${id}`)).toHaveAttribute("data-status", "done");
    }
    expect(screen.getByTestId("workflow-step-review")).toHaveAttribute("aria-current", "step");
  });
});
