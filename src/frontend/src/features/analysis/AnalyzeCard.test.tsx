import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import type { JobInfo } from "../../services/api";
import { selectionFor } from "../screening/fixtures";
import type { AnalysisSelection } from "../screening/screeningState";
import { AnalyzeCard } from "./AnalyzeCard";

const JOB = "job_0000000000000001";

function job(over: Partial<JobInfo> = {}): JobInfo {
  return {
    job_id: JOB, job_type: "inference", slide_id: "slide_a", status: "running", stage: "feature_extraction",
    progress_done: 1200, progress_total: 3605, created_at: "2026-01-01T00:00:00Z",
    started_at: new Date(Date.now() - 10_000).toISOString(), updated_at: "2026-01-01T00:00:01Z", ...over,
  };
}

/** An analyzed slide's selection with the result removed and the given jobs. */
function selection(jobs: { active?: JobInfo[]; recent?: JobInfo[] } = {}, over: Partial<AnalysisSelection> = {}): AnalysisSelection {
  const base = selectionFor("no_inference");
  return { ...base, status: { ...base.status!, active_jobs: jobs.active ?? [], recent_jobs: jobs.recent ?? [] }, ...over };
}

function show(sel: AnalysisSelection) {
  const props = { onModelChange: vi.fn(), onJobsChanged: vi.fn(), onViewResult: vi.fn() };
  const view = render(
    <I18nProvider>
      <AnalyzeCard slideId="slide_a" selection={sel} {...props} />
    </I18nProvider>,
  );
  return { ...props, ...view };
}

const requests: { url: string; body: unknown }[] = [];
function backend(status = 202, body: unknown = { status: "queued" }) {
  requests.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    requests.push({ url, body: JSON.parse(String(init?.body ?? "null")) });
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }));
}

afterEach(() => vi.unstubAllGlobals());

describe("AnalyzeCard", () => {
  it("one click asks for the whole analysis with the shown model", async () => {
    backend();
    const sel = selection();
    const { onJobsChanged } = show(sel);
    fireEvent.click(screen.getByTestId("analyze-start"));
    expect(screen.getByTestId("analyze-progress")).toHaveTextContent("Find tissue and patchesrunning");
    expect(screen.queryByTestId("analyze-start")).toBeNull(); // no second click
    await waitFor(() => expect(onJobsChanged).toHaveBeenCalledTimes(1));
    expect(requests).toEqual([{ url: "/api/slides/slide_a/analyze", body: { model_id: sel.model!.model_id } }]);
  });

  it("shows real patch counts and cancels the running job", async () => {
    backend(200, job({ status: "failed", error_code: "cancelled" }));
    const { onJobsChanged } = show(selection({ active: [job()] }));
    expect(screen.getByTestId("analyze-progress")).toHaveTextContent("1,200 / 3,605 patches");
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "1200");
    fireEvent.click(screen.getByTestId("analyze-cancel"));
    await waitFor(() => expect(onJobsChanged).toHaveBeenCalled());
    expect(requests[0].url).toBe(`/api/jobs/${JOB}/cancel`);
  });

  it("says what a waiting job waits for, without a bar", () => {
    const first = show(selection({ active: [job({ status: "queued", stage: "queued", progress_total: null })] }));
    expect(screen.getByTestId("analyze-progress")).toHaveTextContent("waiting for its turn");
    expect(screen.queryByRole("progressbar")).toBeNull();
    first.unmount();
    show(selection({ active: [job({ stage: "waiting_gpu", progress_total: null })] }));
    expect(screen.getByTestId("analyze-progress")).toHaveTextContent("waiting for the GPU");
  });

  it("a cancelled job is not an error; a failed one is; both can be tried again", () => {
    const first = show(selection({ recent: [job({ status: "failed", error_code: "cancelled" })] }));
    expect(screen.getByRole("heading")).toHaveTextContent("Analysis cancelled");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByTestId("analyze-start")).toHaveTextContent("Try again");
    first.unmount();
    show(selection({ recent: [job({ status: "failed", error_code: "cuda_out_of_memory" })] }));
    expect(screen.getByRole("alert")).toHaveTextContent("The GPU ran out of memory.");
    expect(screen.getByTestId("analyze-start")).toHaveTextContent("Try again");
  });

  it("a finished analysis links to the result and never shows the predicted class here", () => {
    const ready = selectionFor("ready");
    const { onViewResult, container } = show(ready);
    fireEvent.click(screen.getByTestId("analyze-view-result"));
    expect(onViewResult).toHaveBeenCalled();
    expect(screen.queryByTestId("analyze-start")).toBeNull();
    expect(container.textContent).not.toMatch(/\d %|\d%|confidence|predicted class/i);
  });

  it("a refused request is shown and can be repeated", async () => {
    backend(409, { error: { code: "encoder_unavailable", detail: "Encoder weights are not installed." } });
    const { onJobsChanged } = show(selection());
    fireEvent.click(screen.getByTestId("analyze-start"));
    expect(await screen.findByTestId("analyze-error")).toHaveTextContent("not installed");
    expect(onJobsChanged).not.toHaveBeenCalled();
    expect(screen.getByTestId("analyze-start")).toBeEnabled();
  });

  it("without a model it says so and offers no button", () => {
    show(selection({}, { model: null }));
    expect(screen.getByTestId("analyze-no-model")).toHaveTextContent("Model unavailable");
    expect(screen.queryByTestId("analyze-start")).toBeNull();
  });
});
